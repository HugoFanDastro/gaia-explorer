"""Profils de qualite non destructifs (DR4-02, section 9).

Quatre profils, construits comme des masques :

- ``raw`` : toutes les sources acquises, aucun tri ;
- ``standard`` : criteres documentes + seuils calibres sur des champs de
  reference peu denses, et signales comme experimentaux ;
- ``strict`` : exigences renforcees ;
- ``custom`` : seuils configurables, valeurs par defaut explicites.

Justification des seuils - ce qui est documente et ce qui ne l'est pas :

- ``visibility_periods_used >= 10`` est **documente** : la documentation DR4
  evalue la qualite d'une solution avec ce plancher (un drapeau officiel
  utilise ``visibility_periods_used < max(10, min(25, 5 + 40 R))``), et un
  nombre de periodes de visibilite trop faible rend la parallaxe fragile ;
- ``ruwe`` et ``astrometric_excess_noise`` sont **rescales en DR4** : la
  documentation precise que ``astrometric_gof_al`` est desormais la mesure
  d'ajustement recommandee, et que l'exces de bruit est une version rescalee.
  Les seuils DR3 (RUWE < 1.4, exces < 2 mas) ne sont donc **pas** transposes :
  ils sont seulement calcules a titre de comparaison, marques experimentaux ;
- les seuils numeriques des profils standard et strict sont **calibres** sur
  les champs de reference (|b| eleve, faible densite) du meme catalogue, aux
  percentiles 99 et 95, et marques ``experimental`` : ils decrivent ce
  catalogue-ci, ils ne sont pas une recommandation de la collaboration Gaia ;
- la completude de la covariance (dix correlations finies) est **factuelle** :
  une matrice inconnue n'est jamais traitee comme nulle.

Aucun seuil n'est applique au catalogue : les masques sont des donnees
derivees, conservees hors du depot.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.validation import PROFILE_ROOT, RESULTS_ROOT

DOCUMENTED = "documented"
EXPERIMENTAL = "experimental"

# Champs de reference : |b| >= 25 deg, hors disque, hors regions prioritaires.
CONTROL_B_MIN = 25.0

STANDARD_PERCENTILES = {"ruwe": 99.0, "excess": 99.0}
STRICT_PERCENTILES = {"ruwe": 95.0, "excess": 90.0, "ipd": 90.0}

STRICT_VPU = 15
STRICT_SNR = 20.0


def control_mask(frame: pd.DataFrame, excluded_regions=()) -> np.ndarray:
    """Champ de reference : hors plan, hors regions prioritaires."""

    mask = frame["b_deg"].abs().to_numpy() >= CONTROL_B_MIN

    if excluded_regions:

        mask &= ~frame["region"].isin(excluded_regions).to_numpy()

    return mask


def calibrate(frame: pd.DataFrame, excluded_regions=()) -> dict:
    """Seuils derives du champ de reference, avec effectif de calibration."""

    reference = frame[
        control_mask(frame, excluded_regions)
        & frame["ruwe"].notna()
        & (frame["visibility_periods_used"] >= 10)
    ]

    if reference.empty:

        return {"rows": 0, "thresholds": {}, "percentiles": {}}

    thresholds = {}

    for name, column in (("ruwe", "ruwe"),
                         ("excess", "astrometric_excess_noise"),
                         ("ipd", "ipd_frac_multi_peak")):

        values = reference[column].to_numpy(dtype=float)
        values = values[np.isfinite(values)]

        if not values.size:
            continue

        thresholds[name] = {}

        for profile, percentiles in (("standard", STANDARD_PERCENTILES),
                                     ("strict", STRICT_PERCENTILES)):

            if name in percentiles:

                thresholds[name][profile] = float(
                    np.percentile(values, percentiles[name])
                )

    return {
        "rows": int(len(reference)),
        "b_min_deg": CONTROL_B_MIN,
        "thresholds": thresholds,
        "percentiles": {
            "standard": STANDARD_PERCENTILES,
            "strict": STRICT_PERCENTILES
        }
    }


def covariance_complete(frame: pd.DataFrame) -> np.ndarray:
    """Dix correlations finies : la covariance est connue, pas nulle."""

    from src.validation.covariance import CORR_COLUMNS

    values = np.column_stack(
        [frame[column].to_numpy(dtype=float) for column in CORR_COLUMNS]
    )

    return np.isfinite(values).all(axis=1)


def masks(frame: pd.DataFrame, thresholds: dict, custom=None) -> dict:
    """Construit les quatre masques ; aucun n'ecrit dans le catalogue."""

    ruwe = frame["ruwe"].to_numpy(dtype=float)
    excess = frame["astrometric_excess_noise"].to_numpy(dtype=float)
    ipd = frame["ipd_frac_multi_peak"].to_numpy(dtype=float)
    vpu = frame["visibility_periods_used"].to_numpy(dtype=float)
    snr = frame["parallax_over_error"].to_numpy(dtype=float)

    complete = covariance_complete(frame)

    # Profil standard : uniquement des criteres independants de la
    # disponibilite des indicateurs optionnels. ``ruwe`` n'est publie que pour
    # une partie du catalogue : exiger sa presence exclurait pour indisponibilite
    # et non pour qualite, ce qui melangerait deux causes distinctes.
    standard = (
        np.isfinite(vpu)
        & (vpu >= 10)
        & np.isfinite(snr)
        & (snr >= 10)
        & complete
    )

    # Un seuil absent (indicateur jamais publie) rend le profil strict
    # insatisfiable : il n'est jamais remplace par une valeur permissive.
    ruwe_strict = thresholds.get("ruwe", {}).get("strict", -np.inf)
    excess_strict = thresholds.get("excess", {}).get("strict", -np.inf)
    ipd_strict = thresholds.get("ipd", {}).get("strict", -np.inf)

    strict = (
        standard
        & (vpu >= STRICT_VPU)
        & (snr >= STRICT_SNR)
        & np.isfinite(ruwe)
        & (ruwe <= ruwe_strict)
        & np.isfinite(excess)
        & (excess <= excess_strict)
        & np.isfinite(ipd)
        & (ipd <= ipd_strict)
    )

    custom_rules = {
        "min_visibility_periods": 10,
        "min_parallax_over_error": 10.0,
        "max_ruwe": thresholds.get("ruwe", {}).get("standard", np.inf),
        "max_excess_noise": thresholds.get("excess", {}).get("standard", np.inf),
        "require_covariance": True
    }

    if custom:
        custom_rules.update(custom)

    custom_mask = np.isfinite(vpu) & (vpu >= custom_rules["min_visibility_periods"])
    custom_mask &= np.isfinite(snr) & (snr >= custom_rules["min_parallax_over_error"])
    custom_mask &= np.isfinite(ruwe) & (ruwe <= custom_rules["max_ruwe"])
    custom_mask &= np.isfinite(excess) & (excess <= custom_rules["max_excess_noise"])

    if custom_rules["require_covariance"]:
        custom_mask &= complete

    return {
        "raw": np.ones(len(frame), dtype=bool),
        "standard": standard,
        "strict": strict,
        "custom": custom_mask,
        "rules": custom_rules
    }


def _region_effect(frame, mask, regions, label) -> dict:
    total = frame["region"].isin(regions).to_numpy()
    kept = int((mask & total).sum())
    base = int(total.sum())

    return {
        "profile": label,
        "region": int(regions[0]) if len(regions) == 1 else list(regions),
        "raw": base,
        "kept": kept,
        "excluded": base - kept,
        "kept_fraction": round(kept / base, 6) if base else None
    }


def evaluate(frame: pd.DataFrame, thresholds: dict, priority_regions) -> dict:
    """Effectifs, exclusions, recouvrements et effets regionaux."""

    built = masks(frame, thresholds)
    priority = list(priority_regions)

    summary = {}
    totals = {}

    for name in ("raw", "standard", "strict", "custom"):

        mask = built[name]
        totals[name] = int(mask.sum())

    for name in ("standard", "strict", "custom"):

        mask = built[name]

        summary[name] = {
            "kept": int(mask.sum()),
            "excluded": int(len(frame) - mask.sum()),
            "kept_fraction": round(float(mask.mean()), 6),
            "excluded_fraction": round(float(1 - mask.mean()), 6),
            "excluded_without_indicators": int(
                ((frame["ruwe"].isna() | frame["astrometric_excess_noise"].isna())
                 & ~mask).sum()
            )
        }

    # Comparaison explicite avec l'usage DR3 : les seuils ne sont pas
    # transposes, ils sont seulement chiffres pour montrer ce qu'ils feraient.
    ruwe_values = frame["ruwe"].to_numpy(dtype=float)
    excess_values = frame["astrometric_excess_noise"].to_numpy(dtype=float)

    dr3_style = (
        np.isfinite(ruwe_values) & (ruwe_values < 1.4)
        & np.isfinite(excess_values) & (excess_values < 2.0)
        & built["standard"]
    )

    overlaps = {}

    for first, second in (("standard", "strict"), ("standard", "custom"),
                          ("strict", "custom")):

        intersection = int((built[first] & built[second]).sum())
        union = int((built[first] | built[second]).sum())

        overlaps[f"{first}_vs_{second}"] = {
            "both": intersection,
            "only_first": int(built[first].sum()) - intersection,
            "only_second": int(built[second].sum()) - intersection,
            "jaccard": round(intersection / union, 6) if union else None
        }

    regional = {
        "priority": [
            _region_effect(frame, built[name], (region,), name)
            for name in ("standard", "strict", "custom")
            for region in priority
        ],
        "rest_of_catalogue": [
            {
                "profile": name,
                "raw": int((~frame["region"].isin(priority)).sum()),
                "kept": int(
                    (
                        built[name] & ~frame["region"].isin(priority).to_numpy()
                    ).sum()
                )
            }
            for name in ("standard", "strict", "custom")
        ]
    }

    return {
        "totals": totals,
        "by_profile": summary,
        "overlaps": overlaps,
        "regional": regional,
        "custom_rules": built["rules"],
        "indicator_availability": {
            "ruwe_published": int(frame["ruwe"].notna().sum()),
            "ruwe_published_fraction": round(float(frame["ruwe"].notna().mean()), 6),
            "excess_published_fraction": round(
                float(frame["astrometric_excess_noise"].notna().mean()), 6
            )
        },
        "dr3_style_comparison": {
            "kept": int(dr3_style.sum()),
            "kept_fraction": round(float(dr3_style.mean()), 6),
            "status": EXPERIMENTAL,
            "note": (
                "RUWE < 1.4 et exces < 2 mas sont des seuils d'usage DR3. En "
                "DR4 les indicateurs sont rescales et la documentation renvoie "
                "a astrometric_gof_al : ces seuils ne sont ni appliques ni "
                "recommandes, seulement chiffres."
            )
        }
    }


def save_masks(frame: pd.DataFrame, thresholds: dict) -> dict:
    """Conserve les masques complets comme donnees derivees, hors depot."""

    built = masks(frame, thresholds)

    payload = pd.DataFrame({"source_id": frame["source_id"].to_numpy()})

    for name in ("standard", "strict", "custom"):

        payload[name] = built[name]

    path = PROFILE_ROOT / "dr4_profiles.parquet"
    payload.to_parquet(path, index=False)

    return {"path": str(path), "rows": len(payload),
            "kept": {name: int(payload[name].sum())
                     for name in ("standard", "strict", "custom")}}


def run(priority_regions=()):
    """Etape 9 : calibration, masques, effets, preuves."""

    from src.validation import ensure_directories
    from src.validation.catalogue import add_derived, load_catalogue
    from src.validation.tap_query import utc_now

    ensure_directories()

    frame = load_catalogue()
    frame = add_derived(frame)

    excluded = tuple(priority_regions)
    calibration = calibrate(frame, excluded)

    if not calibration["rows"]:

        raise RuntimeError("aucun champ de reference : calibration impossible")

    report = evaluate(frame, calibration["thresholds"], priority_regions)
    report["calibration"] = calibration
    report["masks"] = save_masks(frame, calibration["thresholds"])
    report["documented"] = [
        {
            "criterion": "visibility_periods_used >= 10",
            "status": DOCUMENTED,
            "source": "Gaia DR4 documentation, colonne visibility_periods_used"
        },
        {
            "criterion": "dix correlations finies (covariance connue)",
            "status": DOCUMENTED,
            "source": "definition de la covariance 5x5"
        },
        {
            "criterion": "seuils ruwe / exces de bruit / ipd",
            "status": EXPERIMENTAL,
            "source": "percentiles du champ de reference de ce catalogue"
        },
        {
            "criterion": "RUWE < 1.4 et exces < 2 mas (usage DR3)",
            "status": EXPERIMENTAL,
            "source": "non transpose : les indicateurs sont rescales en DR4"
        }
    ]
    report["generated_utc"] = utc_now()

    output = RESULTS_ROOT / "profiles.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({
        "calibration_rows": calibration["rows"],
        "thresholds": calibration["thresholds"],
        "totals": report["totals"],
        "masks": report["masks"]
    }, indent=2, ensure_ascii=False))
    print(f"preuves: {output}")

    return report
