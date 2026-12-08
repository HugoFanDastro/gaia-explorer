"""Matrices de covariance astrometrique 5x5 (DR4-02, section 7).

Les dix coefficients de correlation publies ne suffisent pas a decrire une
covariance : il faut aussi les cinq incertitudes. La matrice est reconstruite
par ``Cov[i, j] = rho[i, j] * sigma[i] * sigma[j]``, ordre (ra, dec, parallax,
pmra, pmdec) - l'ordre de Gaia.

Deux regles non negociables :

- une correlation manquante laisse la covariance **inconnue**, elle n'est pas
  remplacee par zero : une ligne ou une colonne manquante est comptee comme
  inconnue et jamais utilisee comme si elle valait 0 ;
- une matrice non semi-definie positive est signalee, jamais corrigee.

Les unites sont celles du catalogue : mas pour (ra, dec, parallax), mas/an
pour (pmra, pmdec) ; les produits croises sont donc en mas^2, mas^2/an ou
mas^2/an^2 selon la paire. Le calcul ne suppose pas d'unite commune.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.validation import RESULTS_ROOT, WORK_ROOT

SIGMA_COLUMNS = (
    "ra_error",
    "dec_error",
    "parallax_error",
    "pmra_error",
    "pmdec_error"
)

CORR_COLUMNS = (
    "ra_dec_corr",
    "ra_parallax_corr",
    "ra_pmra_corr",
    "ra_pmdec_corr",
    "dec_parallax_corr",
    "dec_pmra_corr",
    "dec_pmdec_corr",
    "parallax_pmra_corr",
    "parallax_pmdec_corr",
    "pmra_pmdec_corr"
)

# Position des dix correlations dans la matrice 5x5.
CORR_PAIRS = (
    (0, 1),
    (0, 2),
    (0, 3),
    (0, 4),
    (1, 2),
    (1, 3),
    (1, 4),
    (2, 3),
    (2, 4),
    (3, 4)
)

EIGEN_SAMPLE = 200_000
STORED_SAMPLE = 20_000
SEED = 20261208


def build_matrices(frame: pd.DataFrame, corr_pairs=CORR_PAIRS):
    """Construit les matrices (N, 5, 5) et le masque de completude."""

    sigma = np.vstack(
        [frame[column].to_numpy(dtype=float) for column in SIGMA_COLUMNS]
    ).T

    rho = np.vstack(
        [frame[column].to_numpy(dtype=float) for column in CORR_COLUMNS]
    ).T

    count = len(frame)
    matrices = np.zeros((count, 5, 5), dtype=float)

    for index, (first, second) in enumerate(corr_pairs):

        product = rho[:, index] * sigma[:, first] * sigma[:, second]

        matrices[:, first, second] = product
        matrices[:, second, first] = product

    for index in range(5):

        matrices[:, index, index] = sigma[:, index] ** 2

    complete = np.isfinite(rho).all(axis=1) & np.isfinite(sigma).all(axis=1)

    return matrices, complete


def check(frame: pd.DataFrame, eigen_sample=EIGEN_SAMPLE, seed=SEED) -> dict:
    """Controles numeriques : symetrie, admissibilite, PSD, degenerescences."""

    sigma = np.vstack(
        [frame[column].to_numpy(dtype=float) for column in SIGMA_COLUMNS]
    ).T

    rho = np.vstack(
        [frame[column].to_numpy(dtype=float) for column in CORR_COLUMNS]
    ).T

    finite_rho = np.isfinite(rho)
    finite_sigma = np.isfinite(sigma)

    rho_defined = rho[finite_rho]
    sigma_defined = sigma[finite_sigma]

    out_of_range = np.abs(rho_defined) > 1.0
    non_positive_sigma = sigma_defined <= 0

    complete = finite_rho.all(axis=1) & finite_sigma.all(axis=1)

    matrices, complete_again = build_matrices(frame)
    assert np.array_equal(complete, complete_again)

    usable = matrices[complete]

    # Symetrie verifiee sur la matrice effectivement utilisee.
    asymmetry = np.abs(usable - np.transpose(usable, (0, 2, 1))).max() if len(usable) else 0.0

    generator = np.random.default_rng(seed)
    size = min(eigen_sample, len(usable))

    if size:

        selection = generator.choice(len(usable), size=size, replace=False)
        sample = usable[selection]
        eigenvalues = np.linalg.eigvalsh(sample)

        minimum = eigenvalues[:, 0]
        maximum = eigenvalues[:, -1]

        with np.errstate(divide="ignore", invalid="ignore"):

            condition = np.where(minimum > 0, maximum / minimum, np.inf)

        negative = minimum < 0

        # Deux seuils : strict (toute valeur negative) et numerique (defaut
        # inferieur a la precision relative de la matrice, ~1e-12 de lambda_max).
        numerical = minimum < -1e-12 * np.abs(maximum).clip(min=1e-30)

    else:

        minimum = maximum = condition = np.array([])
        negative = numerical = np.array([], dtype=bool)

    return {
        "rows": int(len(frame)),
        "complete_rows": int(complete.sum()),
        "incomplete_rows": int((~complete).sum()),
        "incomplete_fraction": round(float((~complete).mean()), 6),
        "defined_correlations": int(finite_rho.sum()),
        "defined_sigmas": int(finite_sigma.sum()),
        "correlation_out_of_range": int(out_of_range.sum()),
        "non_positive_sigma": int(non_positive_sigma.sum()),
        "max_asymmetry": float(asymmetry),
        "eigen_sample": int(size),
        "eigen_min": {
            "min": float(minimum.min()) if size else None,
            "median": float(np.median(minimum)) if size else None,
            "max": float(minimum.max()) if size else None
        },
        "not_psd": int(negative.sum()),
        "not_psd_numerical": int(numerical.sum()),
        "not_psd_fraction": round(float(negative.mean()), 8) if size else None,
        "condition_number": {
            "median": float(np.median(condition)) if size else None,
            "p99": float(np.percentile(condition, 99)) if size else None,
            "max": float(condition[np.isfinite(condition)].max())
            if size and np.isfinite(condition).any() else None
        },
        "degenerate_rows": int((sigma == 0).any(axis=1).sum()),
        "correlation_present_with_missing_sigma": int(
            (finite_rho.any(axis=1) & ~finite_sigma.all(axis=1)).sum()
        ),
        "interpretation": (
            "Une correlation manquante laisse la covariance inconnue ; elle "
            "n'est ni nulle ni estimee. Les controles portent sur les lignes "
            "completement renseignees."
        )
    }


def store_sample(frame: pd.DataFrame, stored=STORED_SAMPLE, seed=SEED):
    """Conserve un echantillon de matrices pour les futures simulations."""

    matrices, complete = build_matrices(frame)
    indices = np.flatnonzero(complete)

    generator = np.random.default_rng(seed)
    size = min(stored, len(indices))

    if not size:
        return None

    choice = generator.choice(indices, size=size, replace=False)

    rows = []

    for index in choice:

        rows.append(
            {
                "source_id": int(frame["source_id"].iloc[index]),
                "covariance": matrices[index].reshape(-1).tolist(),
                "sigma": [
                    float(frame[column].iloc[index]) for column in SIGMA_COLUMNS
                ]
            }
        )

    payload = pd.DataFrame(rows)
    path = WORK_ROOT / "covariance_sample.parquet"
    payload.to_parquet(path, index=False)

    return path


def run(limit=None):
    """Execute l'etape 7 sur le catalogue complet ou un sous-ensemble."""

    from src.validation import ensure_directories
    from src.validation.catalogue import load_catalogue
    from src.validation.tap_query import utc_now

    ensure_directories()

    frame = load_catalogue(
        columns=tuple(SIGMA_COLUMNS) + tuple(CORR_COLUMNS) + ("source_id",)
    )

    if limit:
        frame = frame.head(limit)

    report = check(frame)
    report["generated_utc"] = utc_now()

    sample_path = store_sample(frame)
    report["sample_path"] = str(sample_path) if sample_path else None

    output = RESULTS_ROOT / "covariance.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"preuves: {output}")

    return report
