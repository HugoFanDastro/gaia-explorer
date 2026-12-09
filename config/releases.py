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
from hashlib import sha256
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
#
# Les dix correlations hors diagonale de la matrice de covariance
# astrometrique 5x5 (ra, dec, parallax, pmra, pmdec) sont toutes publiees dans
# gaiadr4.gaia_source : les cinq variances viennent de ra_error, dec_error,
# parallax_error, pmra_error et pmdec_error, les dix covariances de ces
# correlations. La matrice est donc reconstructible sans table annexe, et
# aucune correlation ne manque a l'appel.
DR4_COLUMNS = CORE_COLUMNS + (
    "parallax_over_error",
    "ra_error",
    "dec_error",
    "pmra_error",
    "pmdec_error",
    "radial_velocity_error",
    "ra_dec_corr",
    "ra_parallax_corr",
    "ra_pmra_corr",
    "ra_pmdec_corr",
    "dec_parallax_corr",
    "dec_pmra_corr",
    "dec_pmdec_corr",
    "parallax_pmra_corr",
    "parallax_pmdec_corr",
    "pmra_pmdec_corr",
    "astrometric_excess_noise",
    "ruwe",
    "visibility_periods_used",
    "astrometric_n_good_obs_al",
    "astrometric_chi2_al",
    "ipd_frac_multi_peak",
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
    # Empreinte du schema, ecrite dans le chemin du cache quand la release la
    # declare : deux jeux de colonnes differents ne peuvent alors pas partager
    # le meme repertoire, et un cache ancien n'est jamais relu avec un schema
    # plus recent. DR3 garde l'empreinte a None pour conserver exactement ses
    # chemins historiques.
    schema_tag: str | None = None
    # Enrichissement optionnel, joint par identifiant exact au chargement. Il
    # est lu s'il existe et ignore sinon : une release sans enrichissement
    # garde exactement son comportement.
    enrichment: Path | None = None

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

    def selection_directory(self, level, radius_token, limit) -> Path:
        """Repertoire de cache d'une selection, schema compris s'il est declare.

        ``radius_token`` vient de ``cache_keys.radius_key`` : la configuration
        reste ainsi independante du module de stockage.
        """

        name = f"radius_{radius_token}_snr10_limit_{limit}"

        if self.schema_tag:
            name += f"_schema_{self.schema_tag}"

        return (
            self.cache_dir
            / self.catalogue_prefix
            / f"level_{level}"
            / name
        )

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

def schema_fingerprint(columns) -> str:
    """Empreinte courte et stable d'une liste ordonnee de colonnes."""

    payload = "\n".join(columns).encode("utf-8")

    return sha256(payload).hexdigest()[:8]


#: Enrichissement ACQ02 : origine astrometrique, type de solution et deux
#: indicateurs d'ajustement, pour les 1 864 797 sources du catalogue local.
DR4_ENRICHMENT = (
    DATA_DIR / "DR4" / "enrichment" / "acq02"
    / "gaia_dr4_astrometry_origin.parquet"
)

DR4 = Release(
    name="DR4",
    source_table="gaiadr4.gaia_source",
    tap_url=GAIA_TAP_URL,
    catalogue_prefix="gaia_dr4",
    data_dir=DATA_DIR / "DR4",
    columns=DR4_COLUMNS,
    schema_tag=schema_fingerprint(DR4_COLUMNS),
    enrichment=DR4_ENRICHMENT,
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
