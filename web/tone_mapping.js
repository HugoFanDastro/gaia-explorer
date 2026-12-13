/**
 * Operateurs de tone mapping pour l'accumulation lumineuse (DR4-09-B).
 *
 * Le rendu DR4-09 melangeait les sprites en additif directement dans le
 * framebuffer par defaut, code sur 8 bits : des que la somme depassait 1, la
 * valeur etait ecretee et l'information lumineuse etait perdue. Agir sur
 * l'opacite de chaque etoile, comme la compression de saturation de DR4-09, ne
 * rend pas cette information : elle reduit l'entree d'une somme deja ecretee.
 *
 * Le remede est une accumulation dans un tampon a precision suffisante, puis
 * une transformation globale de la luminance vers la plage d'affichage. Ce
 * module porte les operateurs, en JavaScript pur, pour qu'ils soient
 * comparables et testables sans carte graphique ; le shader de `hdr_pipeline.js`
 * utilise les memes formules.
 *
 * Toutes les fonctions prennent une luminance radiance `x >= 0`, en unites du
 * rendu (luminance relative, 1 = blanc d'affichage avant transformation), et
 * rendent une luminance affichable dans [0, 1].
 *
 * Aucun operateur n'est impose : le choix est expose a l'utilisateur et
 * documente. `linear` reproduit le rendu d'avant la mission, ecretage compris.
 */

export const TONE_OPERATORS = Object.freeze([
    "linear",
    "reinhard",
    "reinhard-white",
    "log",
    "filmic",
    "shoulder"
]);

export const TONE_LABELS = Object.freeze({
    linear: "Linéaire (écreté, avant DR4-09-B)",
    reinhard: "Reinhard",
    "reinhard-white": "Reinhard étendu (point blanc 4)",
    log: "Logarithmique",
    filmic: "Filmique (ACES approché)",
    shoulder: "Épaule exponentielle"
});

export const TONE_DEFAULT = "filmic";

/** Point blanc de Reinhard etendu, en luminance relative. */
export const REINHARD_WHITE = 4;

/** Raideur du logarithme. */
export const LOG_SCALE = 4;

/** Raideur de l'epaule exponentielle. */
export const SHOULDER_SCALE = 1.6;

export const TONE_NOTES = Object.freeze({

    linear:
        "Aucune transformation : la luminance est ecretee a 1, comme avant " +
        "DR4-09-B. Utile pour comparer.",

    reinhard:
        "L/(1+L) : les hautes luminances se compriment sans jamais atteindre " +
        "le blanc, mais le contraste des regions brillantes reste faible.",

    "reinhard-white":
        "Reinhard etendu : la luminance atteint le blanc pour le point blanc " +
        "choisi, donc les coeurs brillants restent blancs.",

    log:
        "logarithme puis borne douce : L' = log(1+kL), L'/(1+L'). Fort " +
        "relevement des faibles luminances, compression douce des hautes, " +
        "sans point de blanc dur. Le fond stellaire reste visible.",

    filmic:
        "Courbe filmique (approximation d'ACES) : epaule douce, coeurs " +
        "preserves, contraste des regions denses maintenu.",

    shoulder:
        "1-exp(-kL) : epaule douce et continue, sans decrochage ni point de " +
        "blanc dur."

});

function clamp01(value) {

    if (!Number.isFinite(value)) {
        return 0;
    }

    return Math.min(1, Math.max(0, value));

}

/**
 * Luminance affichable pour une luminance radiance.
 *
 * Une valeur negative ou non finie rend 0 : aucun operateur ne doit produire
 * de couleur aberrante depuis un tampon corrompu.
 */
export function toneMap(operator, luminance, options = {}) {

    const x = Number(luminance);

    if (!Number.isFinite(x) || x <= 0) {
        return 0;
    }

    switch (operator) {

        case "linear":
            return clamp01(x);

        case "reinhard":
            return x / (1 + x);

        case "reinhard-white": {

            const white = Number.isFinite(Number(options.white))
                ? Math.max(1e-3, Number(options.white))
                : REINHARD_WHITE;

            const mapped = x * (1 + x / (white * white)) / (1 + x);

            return clamp01(mapped);

        }

        case "log": {

            const scale = Number.isFinite(Number(options.scale))
                ? Math.max(1e-3, Number(options.scale))
                : LOG_SCALE;

            // Logarithme, puis borne douce : la sortie reste sous 1 sans
            // point de blanc dur, donc deux hautes luminances restent
            // distinctes (contrairement a une normalisation qui ecrete).
            const compressed = Math.log1p(scale * x);

            return clamp01(compressed / (1 + compressed));

        }

        case "filmic": {

            // Approximation d'ACES (Narkowicz) : definie pour x >= 0.
            const numerator = x * (2.51 * x + 0.03);
            const denominator = x * (2.43 * x + 0.59) + 0.14;

            return clamp01(numerator / denominator);

        }

        case "shoulder": {

            const scale = Number.isFinite(Number(options.scale))
                ? Math.max(1e-3, Number(options.scale))
                : SHOULDER_SCALE;

            return clamp01(1 - Math.exp(-scale * x));

        }

        default:
            return clamp01(x);

    }

}

/**
 * Operateur de tone mapping en GLSL.
 *
 * Une seule source : les constantes viennent des exports ci-dessus, donc le
 * shader ne peut pas deriver des valeurs testees en JavaScript.
 */
export function toneMapGlsl() {

    return `

        float toneMapLuminance(float x) {

            if (x <= 0.0) {
                return 0.0;
            }

            if (uToneOperator < 0.5) {
                return clamp(x, 0.0, 1.0);
            }

            if (uToneOperator < 1.5) {
                return x / (1.0 + x);
            }

            if (uToneOperator < 2.5) {
                float w = ${REINHARD_WHITE.toFixed(4)};
                return clamp(x * (1.0 + x / (w * w)) / (1.0 + x), 0.0, 1.0);
            }

            if (uToneOperator < 3.5) {
                float k = ${LOG_SCALE.toFixed(4)};
                float compressed = log(1.0 + k * x);
                return clamp(compressed / (1.0 + compressed), 0.0, 1.0);
            }

            if (uToneOperator < 4.5) {
                return clamp(
                    (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14),
                    0.0,
                    1.0
                );
            }

            float s = ${SHOULDER_SCALE.toFixed(4)};

            return clamp(1.0 - exp(-s * x), 0.0, 1.0);

        }

    `;

}

/** Indice numerique de l'operateur, tel que le shader le compare. */
export function toneOperatorIndex(operator) {

    const index = TONE_OPERATORS.indexOf(operator);

    return index < 0 ? TONE_OPERATORS.indexOf(TONE_DEFAULT) : index;

}
