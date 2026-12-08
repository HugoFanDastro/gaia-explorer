"""Comparaison a une reference independante de Gaia (DR4-02, section 8).

La seule reference reellement independante accessible depuis ce poste est le
catalogue Hipparcos (ESA 1997), servi par le TAP de l'archive Gaia de l'ESA
sous ``public.hipparcos`` (118 218 lignes). Il n'est pas derive de Gaia : une
coincidence ou un desaccord avec lui est une information externe. La table
du meme nom annoncee par le TAP de Heidelberg n'est pas interrogeable
("Unknown table" malgre sa presence dans TAP_SCHEMA).

Les colonnes de cette table sont celles du catalogue original : ``ra`` et
``de`` (ICRS, epoque J1991.25), ``plx``, ``pmra``, ``pmde``. Le decodage
utilise donc ``de``/``pmde`` et non ``dec``/``pmdec``.

Ce qui n'a pas pu etre consulte est declare, pas contourne : le TAP VizieR
(amas ouverts, recensements du voisinage, ICRF) est injoignable depuis ce
poste (404 sur asu-tsv, delai de connexion depasse sur tapvizier), et aucun
catalogue derive de Gaia n'est utilise comme reference independante.

Appariement : par position, jamais par identifiant - un ``source_id`` Gaia
n'existe pas dans Hipparcos et les identifiants ne sont pas stables entre
releases. Les positions Hipparcos (epoque J1991.25) sont propagees a l'epoque
de reference DR4 avec les mouvements propres Hipparcos avant l'appariement,
sinon un desaccord de position de 0,2" a 2" serait attribue a tort au
catalogue.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from astropy.coordinates import SkyCoord
import astropy.units as u

from src.validation import RESULTS_ROOT, WORK_ROOT
from src.validation.tap_query import fetch_table

HIPPARCOS_ENDPOINT = "https://gea.esac.esa.int/tap-server/tap"

HIPPARCOS_ADQL = (
    "SELECT hip, ra, de, plx, e_plx, pmra, pmde, e_pmra, e_pmde, "
    "hpmag, b_v, ncomp FROM public.hipparcos"
)

MATCH_RADIUS_ARCSEC = 2.0
MIN_HIPPARCOS_SNR = 5.0
MIN_DR4_SNR = 10.0


HIP_RANGES = ((1, 30000), (30000, 60000), (60000, 90000), (90000, 200000))
SYNC_ROW_LIMIT = 50000


def fetch_hipparcos(log):
    """Recupere Hipparcos par tranches d'identifiants et renomme ses colonnes.

    Le service synchrone plafonne la reponse a 50 000 lignes : une requete
    unique sur 118 218 etoiles serait tronquee en silence. Les tranches
    d'identifiants garantissent un recensement complet, et une tranche qui
    atteindrait encore le plafond est signalee plutot que gardee telle quelle.
    """

    chunks = []

    for low, high in HIP_RANGES:

        query = (
            HIPPARCOS_ADQL
            + f" WHERE hip >= {low} AND hip < {high}"
        )

        chunk = fetch_table(
            query, log, label=f"hipparcos-{low}", endpoint=HIPPARCOS_ENDPOINT
        )

        if len(chunk) >= SYNC_ROW_LIMIT:

            raise RuntimeError(
                f"tranche {low}-{high} tronquee au plafond de {SYNC_ROW_LIMIT} "
                "lignes : reduire l'intervalle avant de conclure"
            )

        chunks.append(chunk)

    frame = pd.concat(chunks, ignore_index=True)

    frame = frame.rename(
        columns={"de": "dec", "pmde": "pmdec", "e_pmde": "e_pmdec"}
    )

    for column in ("ra", "dec", "plx", "e_plx", "pmra", "pmdec",
                   "e_pmra", "e_pmdec", "hpmag"):

        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    # Une position non finie interdit tout appariement : la ligne est retiree
    # et le nombre de lignes retirees est conserve avec le resultat.
    usable = np.isfinite(
        frame[["ra", "dec", "plx", "pmra", "pmdec"]].to_numpy(dtype=float)
    ).all(axis=1)

    frame.attrs["rows_served"] = int(len(frame))
    frame.attrs["rows_dropped"] = int((~usable).sum())

    return frame[usable].reset_index(drop=True)


def propagate(hipparcos, epoch=2016.0):
    """Propage les positions Hipparcos a l'epoque de reference DR4."""

    years = epoch - 1991.25

    ra_deg = np.asarray(hipparcos["ra"], dtype=float)
    dec_deg = np.asarray(hipparcos["dec"], dtype=float)
    pmra = np.asarray(hipparcos["pmra"], dtype=float)
    pmdec = np.asarray(hipparcos["pmdec"], dtype=float)

    cos_dec = np.cos(np.deg2rad(dec_deg))

    ra = ra_deg + pmra * years / 3.6e6 / cos_dec
    dec = dec_deg + pmdec * years / 3.6e6

    return np.asarray(ra % 360.0, dtype=float), np.asarray(dec, dtype=float)


def match(frame, hipparcos, radius=MATCH_RADIUS_ARCSEC):
    """Appariement par position dans un rayon donne."""

    ra, dec = propagate(hipparcos)

    moved = SkyCoord(ra * u.deg, dec * u.deg)

    dr4 = SkyCoord(
        np.asarray(frame["ra"], dtype=float) * u.deg,
        np.asarray(frame["dec"], dtype=float) * u.deg
    )

    # search_around_sky(moved, ...) renvoie d'abord les indices de ``moved``
    # (Hipparcos), puis ceux du catalogue Gaia.
    index_hip, index_dr4, separation, _ = dr4.search_around_sky(
        moved, radius * u.arcsec
    )

    # Deplacement applique a la position de reference : il permet de verifier
    # que la propagation est bien celle utilisee, et non une correction cachee.
    shift = np.asarray(separation.arcsec, dtype=float)

    return pd.DataFrame(
        {
            "dr4_index": index_dr4,
            "hip_index": index_hip,
            "separation_arcsec": shift
        }
    )


def _statistics(delta, label):
    delta = np.asarray(delta, dtype=float)
    delta = delta[np.isfinite(delta)]

    if delta.size == 0:
        return {"label": label, "count": 0}

    return {
        "label": label,
        "count": int(delta.size),
        "median": round(float(np.median(delta)), 5),
        "mean": round(float(np.mean(delta)), 5),
        "scatter_mad": round(float(1.4826 * np.median(np.abs(delta - np.median(delta)))), 5),
        "rms": round(float(np.sqrt(np.mean(delta ** 2))), 5),
        "p16": round(float(np.percentile(delta, 16)), 5),
        "p84": round(float(np.percentile(delta, 84)), 5),
        "beyond_3sigma": int((np.abs(delta) > 3 * np.std(delta)).sum()) if delta.size > 3 else 0
    }


def compare(frame, hipparcos, pairs, epoch=2016.0):
    """Comparaisons de position, parallaxe et mouvement propre."""

    merged = pd.DataFrame(
        {
            "source_id": frame["source_id"].to_numpy()[pairs["dr4_index"].to_numpy()],
            "hip": hipparcos["hip"].to_numpy()[pairs["hip_index"].to_numpy()],
            "separation_arcsec": pairs["separation_arcsec"].to_numpy(),
            "parallax_dr4": frame["parallax"].to_numpy()[pairs["dr4_index"].to_numpy()],
            "parallax_error_dr4": frame["parallax_error"].to_numpy()[
                pairs["dr4_index"].to_numpy()
            ],
            "parallax_hip": hipparcos["plx"].to_numpy()[pairs["hip_index"].to_numpy()],
            "parallax_error_hip": hipparcos["e_plx"].to_numpy()[
                pairs["hip_index"].to_numpy()
            ],
            "pmra_dr4": frame["pmra"].to_numpy()[pairs["dr4_index"].to_numpy()],
            "pmdec_dr4": frame["pmdec"].to_numpy()[pairs["dr4_index"].to_numpy()],
            "pmra_hip": hipparcos["pmra"].to_numpy()[pairs["hip_index"].to_numpy()],
            "pmdec_hip": hipparcos["pmdec"].to_numpy()[pairs["hip_index"].to_numpy()],
            "g_mag": frame["phot_g_mean_mag"].to_numpy()[pairs["dr4_index"].to_numpy()],
            "ruwe": frame["ruwe"].to_numpy()[pairs["dr4_index"].to_numpy()],
            "region": frame["region"].to_numpy()[pairs["dr4_index"].to_numpy()]
        }
    )

    # Un doublon de position (amas serre) garde le meilleur appariement.
    merged = merged.sort_values("separation_arcsec").drop_duplicates("hip", keep="first")

    good = merged[
        (merged["parallax_hip"] / merged["parallax_error_hip"] >= MIN_HIPPARCOS_SNR)
        & (merged["parallax_dr4"] / merged["parallax_error_dr4"] >= MIN_DR4_SNR)
    ].copy()

    good["delta_parallax"] = good["parallax_dr4"] - good["parallax_hip"]
    good["normalised_parallax_error"] = good["delta_parallax"] / np.hypot(
        good["parallax_error_dr4"], good["parallax_error_hip"]
    )
    good["delta_pmra"] = good["pmra_dr4"] - good["pmra_hip"]
    good["delta_pmdec"] = good["pmdec_dr4"] - good["pmdec_hip"]

    path = WORK_ROOT / "hipparcos_match.parquet"
    merged.to_parquet(path, index=False)

    return {
        "matches": int(len(merged)),
        "good_for_parallax": int(len(good)),
        "median_separation_arcsec": round(float(merged["separation_arcsec"].median()), 4),
        "p99_separation_arcsec": round(float(merged["separation_arcsec"].quantile(0.99)), 4),
        "parallax": _statistics(good["delta_parallax"], "dr4 - hipparcos (mas)"),
        "normalised_parallax": _statistics(
            good["normalised_parallax_error"], "(dr4 - hip) / sigma combine"
        ),
        "pmra": _statistics(good["delta_pmra"], "dr4 - hipparcos (mas/an)"),
        "pmdec": _statistics(good["delta_pmdec"], "dr4 - hipparcos (mas/an)"),
        "matched_path": str(path)
    }


def run():
    from src.validation import ensure_directories
    from src.validation.catalogue import add_derived, load_catalogue
    from src.validation.tap_query import QueryLog, utc_now

    ensure_directories()

    log = QueryLog()
    hipparcos = fetch_hipparcos(log)

    frame = load_catalogue()
    frame = add_derived(frame)

    pairs = match(frame, hipparcos)
    report = compare(frame, hipparcos, pairs)
    report["hipparcos_rows"] = {
        "served": hipparcos.attrs.get("rows_served"),
        "dropped_for_missing_astrometry": hipparcos.attrs.get("rows_dropped")
    }

    priority = frame[frame["region"].isin((112, 162, 113, 163, 114, 56, 165, 161, 168, 50))]
    priority_pairs = match(priority, hipparcos)

    report["priority_regions"] = {
        "rows": int(len(priority)),
        "matches": int(len(priority_pairs)),
        "note": (
            "Un appariement dans une region dense ne prouve pas l'identite : "
            "il indique une contrepartie positionnelle dans 2 secondes d'arc."
        )
    }
    report["independence"] = {
        "used": (
            "Hipparcos (ESA 1997), public.hipparcos sur le TAP de l'archive "
            "Gaia de l'ESA, non derive de Gaia"
        ),
        "unavailable": [
            "TAP VizieR (amas ouverts, recensements du voisinage, ICRF3) : "
            "injoignable depuis ce poste (404 sur asu-tsv, delai depasse sur tapvizier)",
            "parallaxes VLBI : aucune table accessible sans Vizier",
            "public.hipparcos du TAP de Heidelberg : annonce dans TAP_SCHEMA, "
            "non interrogeable (Unknown table)"
        ],
        "not_used": [
            "gaiadr3.* et tout catalogue derive de Gaia : dependants, donc non independants"
        ],
        "identifiers": (
            "appariement par position apres propagation a l'epoque DR4 ; aucun "
            "identifiant n'est suppose stable entre releases"
        )
    }
    report["queries"] = log.summary()
    report["generated_utc"] = utc_now()

    output = RESULTS_ROOT / "references.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({key: report[key] for key in
                      ("matches", "good_for_parallax", "median_separation_arcsec",
                       "parallax", "normalised_parallax")},
                     indent=2, ensure_ascii=False))
    print(f"preuves: {output}")

    return report
