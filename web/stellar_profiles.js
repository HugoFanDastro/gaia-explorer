/**
 * Variantes de rendu stellaire (DA-R06, DA-R16).
 *
 * Un seul nuage de points, un seul shader : les quatre variantes sont des
 * jeux de parametres numeriques. Changer de variante ecrit des uniformes,
 * donc ne reconstruit aucun buffer, ne deplace pas la camera et ne touche ni
 * la selection, ni l'epoque, ni les filtres.
 *
 * Les variantes ne different pas par un ou trois coefficients de halo : elles
 * changent la courbe de reponse lumineuse, la loi taille/intensite, la forme
 * du profil radial, le traitement des sources brillantes et la teinte du halo.
 *
 * | variante | coeur | halo | reponse | taille | pointes |
 * |----------|-------|------|---------|--------|---------|
 * | 0 reference | gaussien serre | gaussien court | historique | lineaire | non |
 * | 1 observatoire | gaussien tres serre | loi de puissance raide | douce | sous-lineaire | discretes |
 * | 2 espace naturel | gaussien large | loi de puissance longue | marquee | sous-lineaire | non |
 * | 3 cinematographique | gaussien tres serre | loi de puissance tres longue + voile | tres marquee | sous-lineaire | marquees |
 *
 * Photometrie illustrative (jamais une mesure) : la magnitude apparente est
 * deduite de la magnitude absolue Gaia et de la distance a la camera par la
 * loi de Pogson, puis compressee pour l'affichage :
 *
 *     m_app = M_G + 5 * log10(d / 10)
 *     b     = 10 ^ clamp(pente * (reference - (m_app - exposition)), min, max)
 *     taille  = clamp(gainTaille * b ^ gammaTaille, tailleMin, tailleMax)
 *     opacite = clamp(gainOpacite * b ^ gammaOpacite, alphaMin, alphaMax)
 *
 * Les magnitudes Gaia d'origine ne sont pas modifiees : `b` ne sert qu'a
 * dimensionner un point a l'ecran.
 */

export const STELLAR_PROFILE_LABELS = [
    "Référence",
    "Observatoire",
    "Espace naturel",
    "Cinématographique"
];

export const STELLAR_PROFILE_NOTES = [
    "Référence · rendu historique conservé tel quel, pour comparer.",
    "Observatoire · étoiles fines, cœurs précis, halos très courts, fond profond.",
    "Espace naturel · cœurs larges et lumineux, halo long, champ doux et profond.",
    "Cinématographique · cœurs brillants, voile large, pointes discrètes sur les plus vives."
];

export const DEFAULT_STELLAR_PROFILE = 0;

export const STELLAR_PROFILE_COUNT = 4;

/**
 * Parametres par variante.
 *
 * `haloShape` : 0 = gaussien (reference), 1 = loi de puissance
 * `1 / (1 + k r^2) ^ p`, dont la queue longue donne la lumière diffuse.
 */
const PROFILES = [
    {
        // Reference : reproduit exactement le shader DA06 valide.
        responseSlope: 0.12,
        responseReference: 6.0,
        responseMin: -6.0,
        responseMax: 6.0,
        sizeGain: 1.62,
        sizeGamma: 1.0,
        sizeMin: 1.0,
        sizeMax: 27.0,
        opacityGain: 0.72,
        opacityGamma: 1.0,
        alphaMin: 0.04,
        alphaMax: 1.0,
        coreSharp: 16.0,
        haloShape: 0,
        haloSharp: 4.4,
        haloFalloff: 0.0,
        haloPower: 1.0,
        haloWeight: 0.26,
        bloomWeight: 0.05,
        spikeWeight: 0.0,
        spikeGate: 1.0,
        edgeSoft: 0.78,
        haloWarmth: 0.0
    },
    {
        // Observatoire : champ sobre, coeurs nets, halos presque absents.
        // La reference est calée sur le champ visible courant (m ≈ 8,5) :
        // au-dela, le champ s'éteint progressivement au lieu de former
        // une nappe uniforme de points.
        responseSlope: 0.155,
        responseReference: 10.2,
        responseMin: -4.0,
        responseMax: 2.4,
        sizeGain: 1.05,
        sizeGamma: 0.50,
        sizeMin: 1.35,
        sizeMax: 15.0,
        opacityGain: 0.62,
        opacityGamma: 0.62,
        alphaMin: 0.05,
        alphaMax: 0.82,
        coreSharp: 30.0,
        haloShape: 1,
        haloSharp: 0.0,
        haloFalloff: 30.0,
        haloPower: 2.4,
        haloWeight: 0.16,
        bloomWeight: 0.0,
        spikeWeight: 0.13,
        spikeGate: 0.55,
        edgeSoft: 0.66,
        haloWarmth: 0.0
    },
    {
        // Espace naturel : coeur large, halo long, transition douce.
        responseSlope: 0.19,
        responseReference: 8.4,
        responseMin: -4.2,
        responseMax: 3.0,
        sizeGain: 1.55,
        sizeGamma: 0.60,
        sizeMin: 1.5,
        sizeMax: 26.0,
        opacityGain: 0.72,
        opacityGamma: 0.64,
        alphaMin: 0.045,
        alphaMax: 1.0,
        coreSharp: 13.0,
        haloShape: 1,
        haloSharp: 0.0,
        haloFalloff: 3.2,
        haloPower: 1.25,
        haloWeight: 0.40,
        bloomWeight: 0.10,
        spikeWeight: 0.0,
        spikeGate: 1.0,
        edgeSoft: 0.30,
        haloWarmth: 0.06
    },
    {
        // Cinematographique : coeur tres net, voile large et chaud, pointes.
        responseSlope: 0.21,
        responseReference: 7.4,
        responseMin: -4.4,
        responseMax: 3.2,
        sizeGain: 1.70,
        sizeGamma: 0.62,
        sizeMin: 1.5,
        sizeMax: 32.0,
        opacityGain: 0.78,
        opacityGamma: 0.60,
        alphaMin: 0.04,
        alphaMax: 1.0,
        coreSharp: 46.0,
        haloShape: 1,
        haloSharp: 0.0,
        haloFalloff: 5.5,
        haloPower: 1.05,
        haloWeight: 0.32,
        bloomWeight: 0.24,
        spikeWeight: 0.20,
        spikeGate: 0.45,
        edgeSoft: 0.42,
        haloWarmth: 0.18
    }
];

/** Noms d'uniformes, dans l'ordre du tableau ci-dessus. */
const UNIFORM_NAMES = {
    responseSlope: "uResponseSlope",
    responseReference: "uResponseRef",
    responseMin: "uResponseMin",
    responseMax: "uResponseMax",
    sizeGain: "uSizeGain",
    sizeGamma: "uSizeGamma",
    sizeMin: "uSizeMin",
    sizeMax: "uSizeMax",
    opacityGain: "uOpacityGain",
    opacityGamma: "uOpacityGamma",
    alphaMin: "uAlphaMin",
    alphaMax: "uAlphaMax",
    coreSharp: "uCoreSharp",
    haloShape: "uHaloShape",
    haloSharp: "uHaloSharp",
    haloFalloff: "uHaloFalloff",
    haloPower: "uHaloPower",
    haloWeight: "uHaloWeight",
    bloomWeight: "uBloomWeight",
    spikeWeight: "uSpikeWeight",
    spikeGate: "uSpikeGate",
    edgeSoft: "uEdgeSoft",
    haloWarmth: "uHaloWarmth"
};

/**
 * Identifiant de variante valide.
 *
 * Toute valeur absente, non entiere, negative ou hors bornes revient a la
 * reference : un stockage corrompu ne peut jamais casser le rendu.
 */
export function normalizeStellarProfile(value) {

    const numeric = Number(value);

    if (!Number.isInteger(numeric)) {
        return DEFAULT_STELLAR_PROFILE;
    }

    if (numeric < 0 || numeric >= STELLAR_PROFILE_COUNT) {
        return DEFAULT_STELLAR_PROFILE;
    }

    return numeric;
}

/**
 * Valeurs d'uniformes pour une variante, dans l'ordre attendu par le shader.
 *
 * @param {number|string} value identifiant de variante
 * @returns {Record<string, number>}
 */
export function stellarProfileUniforms(value) {

    const profile = PROFILES[normalizeStellarProfile(value)];

    const uniforms = { uProfile: normalizeStellarProfile(value) };

    for (const [key, name] of Object.entries(UNIFORM_NAMES)) {
        uniforms[name] = profile[key];
    }

    return uniforms;

}

/**
 * Ecrit la variante dans un materiau existant.
 *
 * Les uniformes absents du materiau sont ignores : la fonction ne cree jamais
 * d'uniforme et ne touche a rien d'autre qu'aux parametres de rendu.
 *
 * @returns {number} identifiant effectivement applique
 */
export function applyStellarProfileToMaterial(material, value) {

    const applied = normalizeStellarProfile(value);

    const uniforms = material?.uniforms;

    if (!uniforms) {
        return applied;
    }

    for (const [name, numeric] of Object.entries(stellarProfileUniforms(applied))) {

        if (uniforms[name]) {
            uniforms[name].value = numeric;
        }

    }

    return applied;

}

/**
 * Taille apparente d'un point stellaire, en pixels CSS.
 *
 * Reproduit la branche photometrique du vertex shader : utile pour dimensionner
 * un element HTML ou un marqueur qui doit s'accorder a l'etoile dessinee. Ce
 * n'est pas une mesure : c'est la taille illustrative du point.
 *
 * @param {object} options
 * @param {Record<string, number>} options.uniforms uniformes courants
 * @param {number} options.absoluteMagnitude magnitude absolue G Gaia
 * @param {number} options.distancePc distance a la camera, en parsecs
 * @param {boolean} [options.photometric] mode photometrique actif
 * @param {number} [options.pixelRatio]
 */
export function stellarPointPixels(options) {

    const uniforms = options.uniforms ?? {};

    const pixelRatio = Number.isFinite(Number(options.pixelRatio))
        ? Math.max(Number(options.pixelRatio), 0.1)
        : 1;

    if (options.photometric === false) {
        return 1 * pixelRatio;
    }

    const magnitude = Number(options.absoluteMagnitude);
    const distance = Number(options.distancePc);

    if (!Number.isFinite(magnitude) || !Number.isFinite(distance)) {
        return 1 * pixelRatio;
    }

    const distancePc = Math.max(distance, 0.001);

    const apparentMagnitude =
        magnitude + 5 * Math.log10(distancePc / 10);

    const displayedMagnitude =
        apparentMagnitude - (Number(uniforms.uExposure?.value) || 0);

    const exponent = Math.min(
        Number(uniforms.uResponseMax?.value ?? 6),
        Math.max(
            Number(uniforms.uResponseMin?.value ?? -6),
            Number(uniforms.uResponseSlope?.value ?? 0.12) *
                (Number(uniforms.uResponseRef?.value ?? 6) - displayedMagnitude)
        )
    );

    const brightness = Math.pow(10, exponent);

    const size = Number(uniforms.uSizeGain?.value ?? 1.62) *
        Math.pow(brightness, Number(uniforms.uSizeGamma?.value ?? 1));

    return Math.min(
        Number(uniforms.uSizeMax?.value ?? 27),
        Math.max(Number(uniforms.uSizeMin?.value ?? 1), size)
    ) * pixelRatio;

}

/** Fond de ciel associe a chaque variante (attribut `data-render`). */
export function stellarProfileBackground(value) {

    return String(normalizeStellarProfile(value));

}
