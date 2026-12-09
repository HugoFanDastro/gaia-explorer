"""Quality masks computed from a loaded catalogue.

The mask is a boolean array aligned with the loaded frame, so it cannot drift
from the sources it describes: both come from the same read. Nothing is written
back to the catalogue and nothing is removed from disk.

Two exclusion causes are counted apart, because they mean different things:

- **quality** : an indicator is published and fails a threshold;
- **missing** : an indicator is not published at all, so the criterion cannot
  be evaluated. Calling that "bad quality" would be wrong, and calling it
  "kept" would be worse.

DR3 publishes none of the DR4 indicators. Only ``raw`` can be evaluated there,
and every other profile reports ``available: false`` with the missing columns
instead of silently returning the whole catalogue.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from config.profiles import (
    COVARIANCE_COLUMNS,
    CUSTOM_BOUNDS,
    CUSTOM_DEFAULTS,
    MEASURED,
    get_profile
)


def covariance_known(frame: pd.DataFrame) -> np.ndarray:
    """True where all ten correlations are published."""

    missing = [column for column in COVARIANCE_COLUMNS if column not in frame.columns]

    if missing:
        return None

    values = frame[list(COVARIANCE_COLUMNS)].to_numpy(dtype=float)

    return np.isfinite(values).all(axis=1)


def _evaluate_criterion(frame, criterion):
    """Return (failing, undecidable) masks for one criterion."""

    if criterion.requires:

        known = covariance_known(frame)

        if known is None:
            return None, None

        # Une covariance inconnue est une donnee non publiee, pas un echec
        # numerique : elle ne doit jamais etre comptee comme mauvaise qualite.
        return np.zeros(len(frame), dtype=bool), ~known

    if criterion.column not in frame.columns:
        return None, None

    # Critere categoriel : une valeur exigee, pas un seuil. Une source dont
    # la valeur n'est pas publiee est indecidable, jamais "en echec".
    if criterion.value is not None:

        column = frame[criterion.column]
        published = column.notna()
        failing = published & (
            column.astype(str) != str(criterion.value)
        )

        return failing.to_numpy(dtype=bool), (~published).to_numpy(dtype=bool)

    values = frame[criterion.column].to_numpy(dtype=float)

    published = np.isfinite(values)
    failing = np.zeros(len(frame), dtype=bool)

    if criterion.minimum is not None:
        failing |= published & (values < criterion.minimum)

    if criterion.maximum is not None:
        failing |= published & (values > criterion.maximum)

    return failing, ~published


def normalise_custom(rules=None) -> dict:
    """Validate and complete a custom configuration.

    Unknown keys are refused rather than ignored: a mistyped threshold would
    otherwise look applied while doing nothing.
    """

    resolved = dict(CUSTOM_DEFAULTS)

    if not rules:
        return resolved

    unknown = set(rules) - set(CUSTOM_DEFAULTS)

    if unknown:
        raise ValueError(
            "Parametre de profil personnalise inconnu : "
            + ", ".join(sorted(unknown))
        )

    for key, value in rules.items():

        if value is None:
            resolved[key] = None
            continue

        if key == "require_covariance":
            if not isinstance(value, bool):
                raise ValueError("require_covariance doit etre un booleen.")
            resolved[key] = value
            continue

        low, high = CUSTOM_BOUNDS[key]

        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} doit etre un nombre.") from None

        if not np.isfinite(number) or not low <= number <= high:
            raise ValueError(
                f"{key} doit etre compris entre {low} et {high}."
            )

        resolved[key] = number

    return resolved


def _custom_criteria(rules):
    from config.profiles import Criterion

    criteria = [
        Criterion(
            key="visibility_periods",
            column="visibility_periods_used",
            minimum=rules["visibility_periods_min"],
            origin="configuration"
        ),
        Criterion(
            key="parallax_over_error",
            column="parallax_over_error",
            minimum=rules["parallax_over_error_min"],
            origin="configuration"
        )
    ]

    if rules["ruwe_max"] is not None:
        criteria.append(
            Criterion(
                key="ruwe",
                column="ruwe",
                maximum=rules["ruwe_max"],
                origin="configuration"
            )
        )

    if rules["excess_noise_max"] is not None:
        criteria.append(
            Criterion(
                key="astrometric_excess_noise",
                column="astrometric_excess_noise",
                maximum=rules["excess_noise_max"],
                origin="configuration"
            )
        )

    if rules["ipd_multi_peak_max"] is not None:
        criteria.append(
            Criterion(
                key="ipd_frac_multi_peak",
                column="ipd_frac_multi_peak",
                maximum=rules["ipd_multi_peak_max"],
                origin="configuration"
            )
        )

    if rules["require_covariance"]:
        criteria.append(
            Criterion(
                key="covariance",
                column="covariance",
                requires=COVARIANCE_COLUMNS,
                origin="configuration"
            )
        )

    return tuple(criteria)


def criterion_breakdown(frame: pd.DataFrame, profile_name, custom=None) -> dict:
    """Per-criterion exclusions, their cumulative effect and their overlaps.

    ``evaluate`` answers "how many sources does this profile keep". This
    answers "which criterion removes them, in which order, and how much the
    criteria overlap", which is what an audit needs: a criterion that removes
    100 000 sources already removed by another one explains nothing.

    The order is the order of the profile definition, so ``kept_after`` is the
    count after applying the criteria up to and including this one.
    """

    definition = get_profile(profile_name)
    total = int(len(frame))

    if definition.name == "raw":

        return {
            "profile": "raw",
            "total": total,
            "kept": total,
            "criteria": [],
            "overlaps": []
        }

    missing_columns = [
        column for column in definition.required_columns
        if column not in frame.columns
    ]

    if missing_columns:
        raise ValueError(
            "Colonnes absentes du catalogue : " + ", ".join(missing_columns)
        )

    if definition.configurable:
        criteria = _custom_criteria(normalise_custom(custom))
    else:
        criteria = definition.criteria

    mask = np.ones(total, dtype=bool)
    excluded_masks = []
    rows = []

    for criterion in criteria:

        failing, undecidable = _evaluate_criterion(frame, criterion)

        if failing is None:
            raise ValueError(
                "Colonne absente du catalogue : " + criterion.column
            )

        excluded = failing | undecidable
        mask &= ~excluded
        excluded_masks.append(excluded)

        rows.append(
            {
                "key": criterion.key,
                "column": criterion.column,
                "minimum": criterion.minimum,
                "maximum": criterion.maximum,
                "origin": criterion.origin,
                "failing": int(failing.sum()),
                "undecidable": int(undecidable.sum()),
                "excluded": int(excluded.sum()),
                "kept_after": int(mask.sum()),
                "cumulative_excluded": int(total - mask.sum())
            }
        )

    overlaps = []

    for first in range(len(criteria)):

        for second in range(first + 1, len(criteria)):

            both = int(
                (excluded_masks[first] & excluded_masks[second]).sum()
            )

            if both:

                overlaps.append(
                    {
                        "a": criteria[first].key,
                        "b": criteria[second].key,
                        "both": both
                    }
                )

    return {
        "profile": definition.name,
        "total": total,
        "kept": int(mask.sum()),
        "criteria": rows,
        "overlaps": overlaps
    }


def evaluate(frame: pd.DataFrame, profile_name, custom=None) -> dict:
    """Compute the mask and everything the interface must display.

    Returns ``mask`` (boolean array or None when the profile cannot be
    evaluated), the counts, the active criteria, the availability of every
    indicator and the warnings implied by the profile itself.
    """

    definition = get_profile(profile_name)
    rules = None

    # Compteurs toujours definis : le profil brut n'exclut rien, mais le
    # rapport doit renvoyer les memes cles pour tous les profils.
    failing_any = np.zeros(len(frame), dtype=bool)
    missing_any = np.zeros(len(frame), dtype=bool)
    details = []

    if definition.name == "raw":

        mask = np.ones(len(frame), dtype=bool)
        criteria = ()

    else:

        missing_columns = [
            column for column in definition.required_columns
            if column not in frame.columns
        ]

        if missing_columns:

            return {
                "profile": definition.name,
                "label": definition.label,
                "available": False,
                "reason": (
                    "Cette release ne publie pas : "
                    + ", ".join(missing_columns)
                ),
                "total": int(len(frame)),
                "kept": None,
                "excluded": None,
                "mask": None,
                "criteria": [],
                "warnings": [],
                "indicator_availability": {}
            }

        if definition.configurable:

            rules = normalise_custom(custom)
            criteria = _custom_criteria(rules)

        else:

            criteria = definition.criteria

        mask = np.ones(len(frame), dtype=bool)

        for criterion in criteria:

            failing, undecidable = _evaluate_criterion(frame, criterion)

            if failing is None:

                return {
                    "profile": definition.name,
                    "label": definition.label,
                    "available": False,
                    "reason": (
                        "Colonne absente du catalogue : " + criterion.column
                    ),
                    "total": int(len(frame)),
                    "kept": None,
                    "excluded": None,
                    "mask": None,
                    "criteria": [],
                    "warnings": [],
                    "indicator_availability": {}
                }

            mask &= ~failing & ~undecidable
            failing_any |= failing
            missing_any |= undecidable

            details.append(
                {
                                    "key": criterion.key,
                "column": criterion.column,
                "minimum": criterion.minimum,
                "maximum": criterion.maximum,
                "value": criterion.value,
                "origin": criterion.origin,
                "explanation": criterion.explanation,
                "failing": int(failing.sum()),
                "undecidable": int(undecidable.sum())
                }
            )

    excluded = int(len(frame) - mask.sum())

    availability = {}

    for column in (
        "ruwe",
        "astrometric_excess_noise",
        "visibility_periods_used",
        "ipd_frac_multi_peak",
        "parallax_over_error"
    ):

        if column in frame.columns:

            availability[column] = {
                "published": int(frame[column].notna().sum()),
                "fraction": round(float(frame[column].notna().mean()), 6)
            }

    warnings = []

    if definition.name != "raw":

        measured = [
            detail for detail in details
            if detail["origin"] == MEASURED
        ]

        if measured:
            warnings.append(
                "Certains seuils sont des centiles mesures sur le champ de "
                "reference de ce catalogue (DR4-02), pas une recommandation "
                "officielle : ils sont experimentaux."
            )

        if availability.get("ruwe", {}).get("fraction", 1.0) < 1.0:

            warnings.append(
                "RUWE n'est publie que pour "
                f"{100 * availability['ruwe']['fraction']:.2f} % des sources : "
                "une exclusion pour donnee manquante n'est pas une mauvaise "
                "qualite."
            )

    if definition.experimental:
        warnings.append(definition.warning)

    return {
        "profile": definition.name,
        "label": definition.label,
        "description": definition.description,
        "experimental": bool(definition.experimental),
        "warning": definition.warning,
        "available": True,
        "total": int(len(frame)),
        "kept": int(mask.sum()),
        "excluded": excluded,
        "kept_fraction": round(float(mask.mean()), 6),
        # Deux causes distinctes : un indicateur publie qui echoue, et un
        # critere indecidable faute d'indicateur publie. Une source exclue
        # pour une valeur numerique n'est jamais comptee comme manquante.
        "excluded_quality": int((~mask & failing_any).sum()),
        "excluded_missing": int((~mask & missing_any & ~failing_any).sum()),
        "excluded_both": int((~mask & missing_any & failing_any).sum()),
        "criteria": details if definition.name != "raw" else [],
        "custom_rules": rules,
        "indicator_availability": availability,
        "warnings": warnings,
        "mask": mask
    }
