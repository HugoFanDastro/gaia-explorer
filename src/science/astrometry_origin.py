"""Astrometric origin of a DR4 solution, as an independent metadata block.

The ACQ02 enrichment publishes, for every DR4 source, the module that produced
the astrometry (``astrometry_origin``), the parameter set of the solution
(``astrometric_params``), and two fit indicators (``astrometric_sigma5d_max``,
``astrometric_gof_al``). This module turns that into a reading the interface can
show, and nothing more.

Three rules, and they are the whole point of the module:

1. **An origin is not a quality.** ``all_source_astrometry`` says which pipeline
   ran, not that the solution is good; ``gaia_source_environment`` says the
   astrometry comes from the environment module, not that it is wrong. The
   quality of a distance stays the job of :mod:`src.science.distance_quality`.
2. **A missing indicator is not a zero.** A column that the origin does not
   produce is reported as unavailable, with the reason, and never as a value.
3. **Nothing is invented.** The capabilities below are the ones measured on the
   local catalogue by ACQ02 and stated by the DR4 data model. A capability that
   the measurement does not confirm is not claimed.

DR3 publishes no origin: :func:`attach` returns the frame unchanged and a report
that says so, which is what keeps the DR3 path byte-for-byte compatible.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

#: Columns the enrichment carries, in the order of the ACQ02 schema.
COLUMNS = (
    "source_id",
    "astrometry_origin",
    "astrometric_params",
    "astrometric_sigma5d_max",
    "astrometric_gof_al"
)

#: What each origin is, in the words of the DR4 data model, and what the local
#: measurement found it publishes. ``indicators`` lists the fields the origin
#: produces; a field absent from that list is reported as "not computed by this
#: pipeline", never as a zero.
ORIGINS = {
    "all_source_astrometry": {
        "label": "Astronomie nominale (AGIS)",
        "pipeline": "AGIS",
        "definition": (
            "Solution astrometrique nominale, produite par le module "
            "d'astrometrie global sur les sources simples."
        ),
        "indicators": ("ruwe", "visibility_periods", "sigma5d_max", "gof_al"),
        "distance_reading": (
            "Parallaxe d'une solution nominale : c'est la lecture a laquelle "
            "s'applique la qualification de distance."
        )
    },
    "gaia_source_environment": {
        "label": "Environnement de source",
        "pipeline": "Source Environment",
        "definition": (
            "Astrometrie produite par le module d'environnement de source, "
            "pour les sources dont le voisinage empeche une solution nominale."
        ),
        "indicators": (),
        "distance_reading": (
            "Parallaxe d'une solution d'environnement. Le modele de donnees "
            "DR4 indique que les incertitudes formelles y sont sous-estimees "
            "pour les sources secondaires ; aucune correction n'est appliquee."
        )
    },
    "nss_two_body_orbit": {
        "label": "Orbite a deux corps",
        "pipeline": "NSS",
        "definition": (
            "Solution non simple : le modele ajuste une orbite a deux corps "
            "avec les parametres astrometriques."
        ),
        "indicators": (),
        "distance_reading": (
            "Parallaxe d'une solution orbitale, non comparable a une "
            "parallaxe nominale sans analyse dediee."
        )
    },
    "nss_multiple_orbits": {
        "label": "Orbites multiples",
        "pipeline": "NSS",
        "definition": (
            "Solution non simple : plusieurs orbites sont ajustees pour la "
            "meme source."
        ),
        "indicators": (),
        "distance_reading": (
            "Parallaxe d'une solution a plusieurs orbites, non comparable a "
            "une parallaxe nominale sans analyse dediee."
        )
    },
    "nss_vim_fl": {
        "label": "Mouvement induit par la variabilite",
        "pipeline": "NSS",
        "definition": (
            "Solution non simple : le mouvement du photocentre est attribue a "
            "la variabilite de la source."
        ),
        "indicators": (),
        "distance_reading": (
            "Parallaxe d'une solution de photocentre variable, non comparable "
            "a une parallaxe nominale sans analyse dediee."
        )
    },
    "crowded_field_source": {
        "label": "Champ dense",
        "pipeline": "Crowded field",
        "definition": (
            "Astrometrie produite par le module de champ dense, pour les "
            "sources dont le voisinage est trop dense pour une solution "
            "nominale."
        ),
        "indicators": ("visibility_periods", "sigma5d_max", "gof_al"),
        "distance_reading": (
            "Parallaxe d'une solution de champ dense, non comparable a une "
            "parallaxe nominale sans analyse dediee."
        )
    }
}

#: Order used in the report, from the largest population to the smallest.
ORDER = (
    "all_source_astrometry",
    "gaia_source_environment",
    "nss_two_body_orbit",
    "nss_multiple_orbits",
    "crowded_field_source",
    "nss_vim_fl"
)


#: One byte per source, for the browser filter. The five codes are the
#: populations the interface can isolate; the three non-single-star origins
#: share one code because the interface offers one entry for them.
CODES = (
    {"code": 0, "key": "unknown", "label": "Origine inconnue"},
    {"code": 1, "key": "all_source_astrometry", "label": "AGIS"},
    {"code": 2, "key": "gaia_source_environment", "label": "Source Environment"},
    {"code": 3, "key": "non_single_star", "label": "Non-single star"},
    {"code": 4, "key": "crowded_field_source", "label": "Champ dense"}
)

CODE_BY_ORIGIN = {
    "all_source_astrometry": 1,
    "gaia_source_environment": 2,
    "nss_two_body_orbit": 3,
    "nss_multiple_orbits": 3,
    "nss_vim_fl": 3,
    "crowded_field_source": 4
}


def encode(frame) -> np.ndarray:
    """One uint8 code per source, aligned with the catalogue rows.

    A source whose origin is not published gets code 0, which the interface
    shows as "unknown": it is never merged into another population.
    """

    if "astrometry_origin" not in frame.columns:
        return np.zeros(len(frame), dtype=np.uint8)

    # Conversion par categorie : un `map` sur 1,86 million de chaines coute
    # plusieurs secondes au demarrage, cette table de correspondance non.
    categorical = frame["astrometry_origin"].astype("category")

    lookup = np.zeros(len(categorical.cat.categories) + 1, dtype=np.uint8)

    for index, name in enumerate(categorical.cat.categories):
        lookup[index] = CODE_BY_ORIGIN.get(str(name), 0)

    raw = categorical.cat.codes.to_numpy()

    codes = np.where(raw >= 0, lookup[np.maximum(raw, 0)], 0).astype(np.uint8)

    return np.ascontiguousarray(codes)


def describe(origin):
    """The documented reading of one origin, or ``None`` if it is unknown."""

    if origin is None or (isinstance(origin, float) and not np.isfinite(origin)):
        return None

    entry = ORIGINS.get(str(origin))

    if entry is None:
        return None

    return {
        "origin": str(origin),
        "label": entry["label"],
        "pipeline": entry["pipeline"],
        "definition": entry["definition"],
        "indicators": list(entry["indicators"]),
        "distance_reading": entry["distance_reading"]
    }


def _share(series) -> float:

    if series is None or not len(series):
        return 0.0

    return round(float(pd.notna(series).mean()), 6)


def summarise(frame) -> dict:
    """Counts and measured availability, per origin, on the served population."""

    if "astrometry_origin" not in frame.columns:
        return {
            "available": False,
            "reason": (
                "Cette release ne publie pas l'origine astrometrique : "
                "aucune metadonnee d'origine n'est affichee."
            )
        }

    column = frame["astrometry_origin"]

    counts = column.value_counts()

    total = int(len(frame))

    entries = []

    for origin in ORDER:

        count = int(counts.get(origin, 0))

        if not count:
            continue

        subset = frame.loc[column == origin]

        entries.append({
            **describe(origin),
            "count": count,
            "share": round(count / total, 6) if total else None,
            "published": {
                "ruwe": _share(subset.get("ruwe")),
                "visibility_periods": _share(
                    subset.get("visibility_periods_used")
                ),
                "sigma5d_max": _share(subset.get("astrometric_sigma5d_max")),
                "gof_al": _share(subset.get("astrometric_gof_al")),
                "radial_velocity": _share(subset.get("radial_velocity"))
            }
        })

    unknown = int(total - sum(entry["count"] for entry in entries))

    if not entries:

        return {
            "available": False,
            "reason": (
                "Aucune source servie ne porte d'origine astrometrique : "
                "l'enrichissement ne couvre pas cette population."
            ),
            "unknown_count": unknown
        }

    return {
        "available": True,
        "source": "ACQ02 enrichment (gaiadr4.gaia_source)",
        "counts": {entry["origin"]: entry["count"] for entry in entries},
        "shares": {entry["origin"]: entry["share"] for entry in entries},
        "origins": entries,
        "unknown_count": unknown,
        "note": (
            "L'origine dit quel module a produit la solution. Elle ne dit pas "
            "que la solution est bonne, et elle ne remplace aucune "
            "qualification de distance."
        )
    }


def attach(stars, path):
    """Add the ACQ02 columns to a catalogue, by exact identifier.

    Returns the frame and a report. When the file is absent, the frame is
    returned unchanged: a release without the enrichment keeps its behaviour.
    """

    path = Path(path) if path is not None else None

    if path is None or not path.is_file():

        return stars, {
            "available": False,
            "reason": (
                "Enrichissement ACQ02 absent : l'origine astrometrique n'est "
                "pas publiee pour cette release."
            )
        }

    table = pq.read_table(path, columns=list(COLUMNS)).to_pandas()

    if not np.issubdtype(table["source_id"].dtype, np.integer):
        raise ValueError("Identifiants d'enrichissement non entiers.")

    if table["source_id"].duplicated().any():
        raise ValueError("Identifiants d'enrichissement en double.")

    merged = stars.merge(
        table, on="source_id", how="left", validate="one_to_one"
    )

    if len(merged) != len(stars):
        raise ValueError("La jointure a change le nombre de lignes.")

    covered = int(merged["astrometry_origin"].notna().sum())

    return merged, {
        "available": True,
        "file": path.name,
        "rows": int(len(table)),
        "covered": covered,
        "coverage": round(covered / len(merged), 6) if len(merged) else None
    }
