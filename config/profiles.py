"""Quality profiles shared by the catalogue pipeline and the interface.

Three profiles were fixed by DR4-02 and one is configurable. Every threshold is
declared here with its origin, so the interface can show why a source is kept
or excluded instead of a bare number.

Two kinds of evidence are kept apart:

- ``DR4 documentation`` : a limit or a definition stated by the Gaia DPAC;
- ``DR4-02 measurement`` : a percentile measured on the reference field of this
  catalogue (``|b| >= 25 deg``, 164 658 sources). Those thresholds describe
  this catalogue; they are not a DPAC recommendation, and the interface must
  say so.

The DR3 cut (``ruwe < 1.4``, ``astrometric_excess_noise < 2 mas``) is **not** a
profile: DR4 rescaled both indicators. It is only reported as a comparison.
"""

from dataclasses import dataclass, field

DOCUMENTED = "DR4 documentation"
MEASURED = "DR4-02 measurement"

#: Columns without which a criterion cannot be evaluated at all.
COVARIANCE_COLUMNS = (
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


@dataclass(frozen=True)
class Criterion:
    """One inclusive bound, a required value, or a known covariance."""

    key: str
    column: str
    minimum: float | None = None
    maximum: float | None = None
    #: Valeur categorielle exigee (origine astrometrique). Un critere
    #: categoriel n'est jamais un seuil de qualite : il selectionne une
    #: population, il ne la qualifie pas.
    value: str | None = None
    requires: tuple = ()
    origin: str = DOCUMENTED
    explanation: str = ""


@dataclass(frozen=True)
class ProfileDefinition:
    name: str
    label: str
    description: str
    criteria: tuple = ()
    required_columns: tuple = ()
    configurable: bool = False
    defaults: dict = field(default_factory=dict)
    #: Un profil experimental n'est jamais le profil par defaut et porte un
    #: avertissement que l'interface doit afficher.
    experimental: bool = False
    warning: str = ""


STANDARD_CRITERIA = (
    Criterion(
        key="visibility_periods",
        column="visibility_periods_used",
        minimum=10,
        origin=DOCUMENTED,
        explanation=(
            "Un nombre de periodes de visibilite inferieur a 10 rend la "
            "parallaxe fragile ; la documentation DR4 utilise ce plancher."
        )
    ),
    Criterion(
        key="parallax_over_error",
        column="parallax_over_error",
        minimum=10,
        origin=DOCUMENTED,
        explanation=(
            "Critere d'acquisition du catalogue : la parallaxe doit depasser "
            "dix fois son incertitude."
        )
    ),
    Criterion(
        key="covariance",
        column="covariance",
        requires=COVARIANCE_COLUMNS,
        origin=DOCUMENTED,
        explanation=(
            "Les dix correlations doivent etre publiees : une covariance "
            "inconnue n'est jamais traitee comme nulle."
        )
    )
)

STRICT_CRITERIA = STANDARD_CRITERIA + (
    Criterion(
        key="visibility_periods_strict",
        column="visibility_periods_used",
        minimum=15,
        origin=DOCUMENTED,
        explanation="Exigence renforcee sur la couverture des observations."
    ),
    Criterion(
        key="parallax_over_error_strict",
        column="parallax_over_error",
        minimum=20,
        origin=MEASURED,
        explanation="Seuil renforce du profil strict de DR4-02."
    ),
    Criterion(
        key="ruwe",
        column="ruwe",
        maximum=8.211439180374134,
        origin=MEASURED,
        explanation=(
            "95e percentile du RUWE mesure sur le champ de reference de ce "
            "catalogue (DR4-02). RUWE est rescale en DR4 : les seuils DR3 ne "
            "s'appliquent pas."
        )
    ),
    Criterion(
        key="astrometric_excess_noise",
        column="astrometric_excess_noise",
        maximum=0.9306409895420095,
        origin=MEASURED,
        explanation=(
            "95e percentile de l'exces de bruit astrometrique du champ de "
            "reference (DR4-02), en millisecondes d'arc."
        )
    ),
    Criterion(
        key="ipd_frac_multi_peak",
        column="ipd_frac_multi_peak",
        maximum=12,
        origin=MEASURED,
        explanation=(
            "90e percentile de la fraction de fenetres IPD a plusieurs pics "
            "dans le champ de reference : indicateur de melange de sources."
        )
    )
)

CUSTOM_DEFAULTS = {
    "visibility_periods_min": 10,
    "parallax_over_error_min": 10.0,
    "ruwe_max": 30.941323661804166,
    "excess_noise_max": 25.421445884704497,
    "ipd_multi_peak_max": None,
    "require_covariance": True
}

CUSTOM_BOUNDS = {
    "visibility_periods_min": (0, 60),
    "parallax_over_error_min": (0.0, 1e6),
    "ruwe_max": (0.0, 1e6),
    "excess_noise_max": (0.0, 1e6),
    "ipd_multi_peak_max": (0.0, 100.0)
}

PROFILES = {
    "raw": ProfileDefinition(
        name="raw",
        label="Brut",
        description=(
            "Toutes les sources acquises, sans restriction de qualite. "
            "Aucun tri n'est applique et aucun point n'est retire. Ce n'est "
            "pas un recensement exhaustif des etoiles a moins de 100 pc : "
            "c'est une selection par parallaxe mesuree (>= 10 mas et >= 10 "
            "fois son incertitude formelle), dont la fiabilite depend de "
            "chaque solution astrometrique."
        )
    ),
    "standard": ProfileDefinition(
        name="standard",
        label="Standard",
        description=(
            "Criteres documentes seulement : couverture des observations, "
            "signification de la parallaxe et covariance connue. Aucun "
            "indicateur optionnel n'est exige, sinon l'exclusion porterait "
            "sur la disponibilite et non sur la qualite."
        ),
        criteria=STANDARD_CRITERIA,
        required_columns=(
            "visibility_periods_used",
            "parallax_over_error"
        ) + COVARIANCE_COLUMNS
    ),
    "strict": ProfileDefinition(
        name="strict",
        label="Strict",
        description=(
            "Criteres du profil standard, plus des seuils renforces mesures "
            "sur le champ de reference de ce catalogue (DR4-02)."
        ),
        criteria=STRICT_CRITERIA,
        required_columns=(
            "visibility_periods_used",
            "parallax_over_error",
            "ruwe",
            "astrometric_excess_noise",
            "ipd_frac_multi_peak"
        ) + COVARIANCE_COLUMNS
    ),
    "custom": ProfileDefinition(
        name="custom",
        label="Personnalise",
        description=(
            "Seuils fournis par l'appelant. Les valeurs par defaut sont celles "
            "du profil personnalise mesure en DR4-02."
        ),
        configurable=True,
        defaults=CUSTOM_DEFAULTS,
        required_columns=(
            "visibility_periods_used",
            "parallax_over_error"
        ) + COVARIANCE_COLUMNS
    )
}

#: Profil experimental : il isole une population, il ne la qualifie pas.
#: Aucun indicateur diagnostique n'est exige, parce que le module Source
#: Environment n'en publie aucun (ni RUWE, ni exces de bruit, ni
#: astrometric_sigma5d_max, ni astrometric_gof_al, ni periodes de visibilite
#: utilisables). Les incertitudes formelles, elles, sont publiees.
ENVIRONMENT_CRITERIA = (
    Criterion(
        key="origin",
        column="astrometry_origin",
        value="gaia_source_environment",
        origin=DOCUMENTED,
        explanation=(
            "Selection par origine astrometrique : le module Source "
            "Environment a produit la solution. Ce n'est pas un critere de "
            "qualite et ce n'est pas une selection de distances fiables."
        )
    ),
)

PROFILES["environment"] = ProfileDefinition(
    name="environment",
    label="Source Environment (expérimental)",
    description=(
        "Population dont l'astrometrie vient du module Source Environment. "
        "Aucun critere diagnostique n'est applique, parce qu'aucun n'est "
        "publie pour ce module. Les incertitudes formelles existent ; les "
        "indicateurs de diagnostic (RUWE, exces de bruit, sigma5d, gof, "
        "periodes de visibilite) ne sont pas calcules par ce module."
    ),
    criteria=ENVIRONMENT_CRITERIA,
    required_columns=("astrometry_origin",),
    experimental=True,
    warning=(
        "Profil experimental : il montre une population, il ne garantit pas "
        "ses distances. Aucun indicateur de qualite n'est publie pour ce "
        "module, donc aucune source n'est qualifiee ici."
    )
)

DEFAULT_PROFILE = "raw"


def get_profile(name) -> ProfileDefinition:
    try:
        return PROFILES[str(name).lower()]
    except KeyError:
        raise ValueError(f"Profil de qualite inconnu : {name}") from None


def profile_names():
    return tuple(PROFILES)


def public_profile_names():
    """Profils proposes par defaut : les experimentaux restent a part."""

    return tuple(
        name for name, definition in PROFILES.items()
        if not definition.experimental
    )
