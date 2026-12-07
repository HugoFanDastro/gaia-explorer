"""Definition des releases Gaia disponibles.

Le catalogue DR3 reste la reference de production et vit a la racine de
``DATA_DIR`` : ses fichiers, ses caches et ses manifestes ne changent pas de
place. Une release supplementaire recoit son propre sous-repertoire
(``DATA_DIR / "DR4"``), avec ses propres ``raw``, ``processed``, ``cache`` et
son propre verrou d'acquisition, afin qu'aucun identifiant, aucune epoque et
aucune generation de catalogue ne puissent etre melanges.

Les colonnes sont declarees par release et lues telles quelles depuis le
service TAP : la table DR4 n'a pas le meme schema que DR3, et aucune
equivalence n'est supposee entre deux colonnes de meme nom.
"""

from dataclasses import dataclass
from pathlib import Path

from config.settings import DATA_DIR, GAIA_TAP_URL

# Colonnes historiques du moteur, commune a DR3 et DR4 (verifiees sur les
# deux schemas, avec les unites documentees par l'archive ESA).
CORE_COLUMNS = (
    "source_id",
    "ra",
    "dec",
    "parallax",
    "parallax_error",
    "pmra",
    "pmdec",
    "radial_velocity",
    "phot_g_mean_mag",
    "bp_rp",
)

# DR4 : les dix colonnes du moteur, plus les incertitudes astrometriques et
# cinematiques, les correlations, les indicateurs de qualite et les
# incertitudes photometriques. Chaque nom a ete verifie dans le schema VOSI
# de gaiadr4.gaia_source le 7 decembre 2026.
DR4_COLUMNS = CORE_COLUMNS + (
    "parallax_over_error",
    "ra_error",
    "dec_error",
    "pmra_error",
    "pmdec_error",
    "radial_velocity_error",
    "parallax_pmra_corr",
    "parallax_pmdec_corr",
    "pmra_pmdec_corr",
    "astrometric_excess_noise",
    "ruwe",
    "visibility_periods_used",
    "astrometric_n_good_obs_al",
    "astrometric_chi2_al",
    "phot_bp_mean_mag",
    "phot_rp_mean_mag",
    "phot_bp_mean_flux_error",
    "phot_rp_mean_flux_error",
    "ref_epoch",
)


@dataclass(frozen=True)
class Release:
    """Une release Gaia et son espace de stockage isole."""

    name: str
    source_table: str
    tap_url: str
    catalogue_prefix: str
    data_dir: Path
    columns: tuple
    reference_epoch: float | None

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def lock_path(self) -> Path:
        return self.data_dir / "acquisition.lock"

    def ensure_directories(self) -> None:
        for directory in (self.raw_dir, self.processed_dir, self.cache_dir):
            directory.mkdir(parents=True, exist_ok=True)


DR3 = Release(
    name="DR3",
    source_table="gaiadr3.gaia_source",
    tap_url=GAIA_TAP_URL,
    catalogue_prefix="gaia_dr3",
    data_dir=DATA_DIR,
    columns=CORE_COLUMNS,
    reference_epoch=2016.0,
)

DR4 = Release(
    name="DR4",
    source_table="gaiadr4.gaia_source",
    tap_url=GAIA_TAP_URL,
    catalogue_prefix="gaia_dr4",
    data_dir=DATA_DIR / "DR4",
    columns=DR4_COLUMNS,
    # L'epoque de reference est lue par ligne (colonne ref_epoch) : elle n'est
    # pas supposee identique a celle de DR3.
    reference_epoch=None,
)

RELEASES = {"DR3": DR3, "DR4": DR4}


def get_release(name: str) -> Release:
    try:
        return RELEASES[str(name).upper()]
    except KeyError:
        raise ValueError(
            f"Release Gaia non supportee : {name}"
        ) from None
