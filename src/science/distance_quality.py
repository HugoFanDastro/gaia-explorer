"""Per-source reliability of the distance derived from the parallax.

The catalogue stores one distance per source, ``1000 / parallax``. That number
is always computable and never carries its own reliability. This module adds a
four-level qualification, computed only from published indicators, so the
interface can say what the distance is worth instead of showing a bare value.

The levels are **not** a calibrated probability. They are a documented reading
of the published quality indicators, with the thresholds already declared in
``config/profiles.py``. No new threshold is invented here.

Levels, in decreasing order of confidence:

``qualified``
    A nominal astrometric solution with at least ten visibility periods, a
    published RUWE and excess noise, both within the 95th percentile measured
    on the reference field (DR4-02), an IPD multi-peak fraction within its
    90th percentile, and a known covariance. Every published indicator passes.

``caution``
    At least ten visibility periods, but at least one indicator is missing or
    above its measured percentile. The distance rests on a solution that the
    catalogue describes, but one check cannot be passed.

``insufficient``
    Between one and nine visibility periods. The DR4 data model states that a
    value below ten means the parallax "could be more vulnerable to errors,
    e.g. from the calibration model, not reflected in the formal uncertainties".

``undetermined``
    Zero visibility periods. The DR4 data model states that this field "is
    always zero for sources with astrometric parameters from Source Environment
    analysis and from non-single star solutions, as the corresponding
    processing pipelines do not compute this quantity". Zero is therefore a
    "not computed" marker, not a measurement, and no quality can be decided
    from this extract.

The ACQ02 enrichment now names the pipeline behind every zero (see
:mod:`src.science.astrometry_origin`), and the level stays ``undetermined``:
knowing that a solution comes from the Source Environment module explains the
zero, it does not qualify the distance. A named origin never promotes a level.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from config.profiles import COVARIANCE_COLUMNS, STRICT_CRITERIA

QUALIFIED = 0
CAUTION = 1
INSUFFICIENT = 2
UNDETERMINED = 3

#: Documented floor on the number of visibility periods. It is the value used
#: by the standard profile and stated by the DR4 data model.
VISIBILITY_FLOOR = 10

LEVELS = (
    {
        "level": QUALIFIED,
        "key": "qualified",
        "label": "Distance qualifiée",
        "short": "qualifiée",
        "definition": (
            "Solution astrométrique nominale, au moins dix périodes de "
            "visibilité, RUWE et excès de bruit publiés et sous le 95e "
            "centile mesuré, fraction IPD sous son 90e centile, covariance "
            "connue."
        )
    },
    {
        "level": CAUTION,
        "key": "caution",
        "label": "Distance à interpréter avec prudence",
        "short": "prudence",
        "definition": (
            "Au moins dix périodes de visibilité, mais au moins un indicateur "
            "est absent ou dépasse son centile mesuré."
        )
    },
    {
        "level": INSUFFICIENT,
        "key": "insufficient",
        "label": "Indicateurs de qualité insuffisants",
        "short": "insuffisante",
        "definition": (
            "Entre une et neuf périodes de visibilité : la documentation DR4 "
            "signale que la parallaxe peut alors être plus sensible à des "
            "erreurs non reflétées par les incertitudes formelles."
        )
    },
    {
        "level": UNDETERMINED,
        "key": "undetermined",
        "label": "Qualité non déterminable",
        "short": "non déterminable",
        "definition": (
            "Zéro période de visibilité : la documentation DR4 indique que ce "
            "champ n'est pas calculé pour l'analyse d'environnement de source "
            "ni pour les solutions non simples. L'origine astrométrique "
            "nomme le module qui a produit la solution, mais elle ne fournit "
            "aucun indicateur de diagnostic : la qualité de la distance reste "
            "indéterminée."
        )
    }
)

LEVEL_BY_KEY = {entry["key"]: entry for entry in LEVELS}


def _criterion(key):
    for criterion in STRICT_CRITERIA:
        if criterion.key == key:
            return criterion

    raise KeyError(key)


def _published(frame, column):
    """Values of a column, or None when the release does not publish it."""

    if column not in frame.columns:
        return None

    return frame[column].to_numpy(dtype=float)


def covariance_known(frame):
    """True where all ten correlations are published."""

    missing = [
        column for column in COVARIANCE_COLUMNS
        if column not in frame.columns
    ]

    if missing:
        return None

    values = frame[list(COVARIANCE_COLUMNS)].to_numpy(dtype=float)

    return np.isfinite(values).all(axis=1)


def classify(frame: pd.DataFrame):
    """Return the level of every source and the report that explains it.

    ``levels`` is a uint8 array aligned with ``frame``, or None when the
    release does not publish the indicators at all (DR3).
    """

    visibility = _published(frame, "visibility_periods_used")

    if visibility is None:

        return None, {
            "available": False,
            "reason": (
                "Cette release ne publie pas visibility_periods_used : la "
                "qualification de la distance n'est pas calculable."
            ),
            "calibrated": False,
            "levels": []
        }

    ruwe = _published(frame, "ruwe")
    excess = _published(frame, "astrometric_excess_noise")
    ipd = _published(frame, "ipd_frac_multi_peak")
    known = covariance_known(frame)

    ruwe_max = _criterion("ruwe").maximum
    excess_max = _criterion("astrometric_excess_noise").maximum
    ipd_max = _criterion("ipd_frac_multi_peak").maximum

    total = len(frame)

    finite_visibility = np.isfinite(visibility)

    zero = finite_visibility & (visibility == 0)
    low = finite_visibility & (visibility > 0) & (visibility < VISIBILITY_FLOOR)
    nominal = finite_visibility & (visibility >= VISIBILITY_FLOOR)

    # A criterion is satisfied only when the value is published and inside its
    # bound. A missing value never counts as a pass.
    def within(values, maximum):

        if values is None:
            return np.zeros(total, dtype=bool)

        return np.isfinite(values) & (values <= maximum)

    covariance_ok = (
        np.ones(total, dtype=bool) if known is None else known
    )

    qualified = (
        nominal
        & within(ruwe, ruwe_max)
        & within(excess, excess_max)
        & within(ipd, ipd_max)
        & covariance_ok
    )

    levels = np.full(total, UNDETERMINED, dtype=np.uint8)
    levels[low] = INSUFFICIENT
    levels[nominal] = CAUTION
    levels[qualified] = QUALIFIED

    counts = {
        entry["key"]: int((levels == entry["level"]).sum())
        for entry in LEVELS
    }

    report = {
        "available": True,
        "calibrated": False,
        "visibility_floor": VISIBILITY_FLOOR,
        "thresholds": {
            "ruwe_max": ruwe_max,
            "excess_noise_max_mas": excess_max,
            "ipd_frac_multi_peak_max": ipd_max
        },
        "threshold_origin": (
            "95e et 90e centiles mesures sur le champ de reference de ce "
            "catalogue (DR4-02), pas une recommandation officielle."
        ),
        "counts": counts,
        "fractions": {
            key: round(value / total, 6) if total else 0.0
            for key, value in counts.items()
        },
        "levels": [
            {
                **entry,
                "count": counts[entry["key"]],
                "fraction": round(counts[entry["key"]] / total, 6)
                if total else 0.0
            }
            for entry in LEVELS
        ],
        "caveat": (
            "Cette qualification n'est pas une probabilite calibree : elle "
            "lit des indicateurs publies avec des seuils mesures sur ce "
            "catalogue. Elle ne remplace ni une inference bayesienne de la "
            "distance ni une validation externe."
        )
    }

    return levels, report


def describe(level):
    """Label and definition of one level, or None."""

    if level is None:
        return None

    for entry in LEVELS:

        if entry["level"] == int(level):
            return dict(entry)

    return None
