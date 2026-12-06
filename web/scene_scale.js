/**
 * Echelle ecran des elements graphiques (DA-R08, DA-R14, DA-R15).
 *
 * Trois defauts du rendu venaient d'une taille exprimee en unités monde alors
 * que l'oeil juge une taille en pixels :
 *
 * - la pointe du vecteur vitesse etait dimensionnee depuis la longueur du
 *   vecteur et la distance camera : pres de la camera, elle grandissait
 *   jusqu'a remplir l'ecran (polygone orange) ;
 * - la sphere de selection grandissait avec la distance, donc changeait de
 *   taille apparente au zoom et masquait le reticule de pres ;
 * - le Soleil devait disparaitre proprement quand la camera l'approche.
 *
 * Ce module ne depend ni du DOM ni de Three.js : il convertit une taille en
 * pixels CSS vers des unites monde pour une camera perspective, et borne les
 * tailles qui doivent rester stables a l'ecran. Il est testable seul.
 *
 * Conversion : une camera perspective de champ vertical `fov` couvre, a la
 * distance `d`, une hauteur monde de `2 * tan(fov / 2) * d`. Cette hauteur
 * occupe `hauteurCSS` pixels, donc un pixel CSS vaut
 * `2 * tan(fov / 2) * d / hauteurCSS` unites monde.
 *
 * `d` est la distance euclidienne camera -> objet : c'est une approximation
 * (la vraie profondeur est la projection sur l'axe de visee) qui surestime
 * legerement la taille en bord d'ecran, jamais de plus d'un facteur
 * `1 / cos(angle)`. Aucune grandeur scientifique n'est utilisee ici.
 */

const MIN_DISTANCE = 1e-9;

/**
 * Longueur visee de la pointe du vecteur vitesse, en pixels CSS.
 *
 * 10 px et non 7 depuis DA09 : a 7 px la pointe restait lisible mais passait
 * pour trop petite sur les vecteurs longs.
 */
export const ARROW_HEAD_PIXELS = 10;

export const ARROW_HEAD_MIN_PIXELS = 4;

/**
 * Demi-largeur de la pointe, en fraction de sa longueur.
 *
 * `ArrowHelper.setLength(longueur, tete, largeur)` applique cette valeur au
 * RAYON du cone : la base visible vaut donc deux fois ce produit. A 0,5 la
 * base egale la longueur (demi-angle 27 degres), proportion d'une fleche
 * lisible plutot que du coin large de DA07 (base 1,7 fois la longueur).
 */
export const ARROW_HEAD_WIDTH_RATIO = 0.5;

/** Part maximale de la longueur projetee que peut occuper la pointe. */
export const ARROW_HEAD_MAX_SHARE = 0.42;

/**
 * Diametre du marqueur d'extremite, en pixels CSS (DA10).
 *
 * Quand le cone est vu dans l'axe du vecteur, sa surface laterale est de
 * profil : il ne reste presque rien a l'ecran. Ce point ambre marque alors
 * l'extremite reelle du vecteur, sans remplacer la fleche ni changer sa
 * geometrie.
 */
export const ARROW_TIP_MARKER_PIXELS = 7;

/** Longueur projetee au-dela de laquelle le marqueur est absent. */
export const ARROW_TIP_FADE_START_PX = 16;

/** Longueur projetee en deca de laquelle le marqueur est plein. */
export const ARROW_TIP_FADE_END_PX = 8;

/** Rayon monde du disque solaire illustratif, en parsecs. */
export const SUN_CORE_RADIUS_PC = 0.35;

/** Rayon monde du halo solaire illustratif, en parsecs. */
export const SUN_HALO_RADIUS_PC = 3.1;

export function clamp(value, min, max) {

    const numeric = Number(value);

    if (!Number.isFinite(numeric)) {
        return min;
    }

    return Math.min(max, Math.max(min, numeric));

}

/**
 * Unites monde par pixel CSS a une distance donnee.
 *
 * Renvoie 0 si la conversion n'a pas de sens (champ, distance ou hauteur
 * invalides) : les appelants retombent alors sur un dimensionnement monde.
 *
 * @param {{ fov?: number } | null} camera camera perspective
 * @param {number} distance distance camera -> objet, en unites monde
 * @param {number} cssHeight hauteur CSS du canvas, en pixels
 */
export function worldUnitsPerCssPixel(camera, distance, cssHeight) {

    const fov = Number(camera?.fov);
    const depth = Number(distance);
    const height = Number(cssHeight);

    if (!Number.isFinite(fov) || fov <= 0 || fov >= 180) {
        return 0;
    }

    if (!Number.isFinite(depth) || depth < 0) {
        return 0;
    }

    if (!Number.isFinite(height) || height < 1) {
        return 0;
    }

    const halfFov = fov * Math.PI / 360;

    return 2 * Math.tan(halfFov) * Math.max(depth, MIN_DISTANCE) / height;

}

/**
 * Taille de la pointe du vecteur vitesse, en unites monde.
 *
 * La pointe vise `headPx` pixels CSS, plafonnee a une fraction de la longueur
 * projetee du vecteur : elle reste donc proportionnee au vecteur, sans jamais
 * devenir un polygone geant quand la camera s'approche.
 *
 * @param {object} options
 * @param {number} options.screenLength longueur projetee du vecteur, en pixels
 * @param {number} options.arrowLength longueur monde du vecteur
 * @param {number} options.worldPerPixel conversion courante
 * @param {number} [options.headPx] taille visee de la pointe, en pixels
 * @returns {{ headLength: number, headWidth: number, headPx: number }}
 */
export function arrowHead(options = {}) {

    const arrowLength = Number(options.arrowLength);

    if (!Number.isFinite(arrowLength) || arrowLength <= 0) {
        return { headLength: 0, headWidth: 0, headPx: 0 };
    }

    const targetPx = Number.isFinite(Number(options.headPx))
        ? clamp(options.headPx, 1, 24)
        : ARROW_HEAD_PIXELS;

    const screenLength = Number(options.screenLength);

    const wantedPx = Number.isFinite(screenLength) && screenLength > 0
        ? Math.min(targetPx, screenLength * ARROW_HEAD_MAX_SHARE)
        : ARROW_HEAD_MIN_PIXELS;

    const headPx = clamp(
        wantedPx,
        ARROW_HEAD_MIN_PIXELS,
        targetPx
    );

    const worldPerPixel = Number(options.worldPerPixel);

    // Repli sans conversion disponible : 2 % de la longueur du vecteur.
    const scale = Number.isFinite(worldPerPixel) && worldPerPixel > 0
        ? worldPerPixel
        : arrowLength * 0.02;

    const headLength = Math.min(
        headPx * scale,
        arrowLength * ARROW_HEAD_MAX_SHARE
    );

    return {
        headLength,
        // Rayon du cone : la base visible est deux fois cette valeur.
        headWidth: headLength * ARROW_HEAD_WIDTH_RATIO,
        headPx
    };

}

/**
 * Facteur de raccourcissement d'un vecteur vu sous un angle donne.
 *
 * `alignment` est la valeur absolue du cosinus entre la direction du vecteur
 * et l'axe de visee : 0 quand le vecteur est perpendiculaire a la vue, 1
 * quand la camera regarde exactement dans son axe. Le facteur vaut alors 0 :
 * la longueur projetee s'annule, meme si la longueur monde ne change pas.
 *
 * C'est ce raccourcissement geometrique normal que l'ancienne longueur
 * ecran ignorait, en divisant la longueur monde par la conversion de pixel.
 *
 * @param {number} alignment |cos| entre vecteur et axe de visee
 */
export function foreshorteningFactor(alignment) {

    const value = Number(alignment);

    if (!Number.isFinite(value)) {
        return 1;
    }

    const cosine = clamp(Math.abs(value), 0, 1);

    return Math.sqrt(Math.max(0, 1 - cosine * cosine));

}

/**
 * Marqueur d'extremite du vecteur vitesse, en pixels CSS.
 *
 * Il n'apparait que lorsque la fleche projetee devient trop courte pour
 * etre lue, et s'efface progressivement entre `ARROW_TIP_FADE_END_PX` et
 * `ARROW_TIP_FADE_START_PX` : aucune bascule brutale au seuil.
 *
 * @param {object} options
 * @param {number} options.screenLength longueur projetee, en pixels CSS
 * @returns {{ visible: boolean, opacity: number, pixels: number }}
 */
export function arrowTipMarker(options = {}) {

    const screenLength = Number(options.screenLength);

    if (!Number.isFinite(screenLength) ||
        screenLength >= ARROW_TIP_FADE_START_PX) {

        return { visible: false, opacity: 0, pixels: 0 };

    }

    const opacity = clamp(
        (ARROW_TIP_FADE_START_PX - clamp(screenLength, 0, Infinity)) /
            (ARROW_TIP_FADE_START_PX - ARROW_TIP_FADE_END_PX),
        0,
        1
    );

    return {
        visible: true,
        opacity,
        pixels: ARROW_TIP_MARKER_PIXELS
    };

}

/**
 * Rayon monde d'un marqueur dont la taille apparente est bornee en pixels.
 *
 * @param {object} options
 * @param {number} options.pixels rayon vise, en pixels CSS
 * @param {number} [options.minPx] rayon minimal
 * @param {number} [options.maxPx] rayon maximal
 * @param {number} options.worldPerPixel conversion courante
 */
export function screenedRadius(options = {}) {

    const minPx = Number.isFinite(Number(options.minPx))
        ? Math.max(0.5, Number(options.minPx))
        : 3;

    const maxPx = Number.isFinite(Number(options.maxPx))
        ? Math.max(minPx, Number(options.maxPx))
        : 12;

    const pixels = clamp(options.pixels, minPx, maxPx);

    const worldPerPixel = Number(options.worldPerPixel);

    if (!Number.isFinite(worldPerPixel) || worldPerPixel <= 0) {
        return 0;
    }

    return pixels * worldPerPixel;

}

/**
 * Opacites des deux couches du Soleil selon la distance de la camera.
 *
 * Le disque est illustratif (rayon `SUN_CORE_RADIUS_PC`) : en entrant dedans,
 * un disque opaque remplirait l'ecran d'aplat orange. Il s'efface donc
 * progressivement a l'approche, sans jamais clignoter ni disparaitre ailleurs.
 *
 * @param {number} distance distance camera -> Soleil, en parsecs
 */
export function sunLayers(distance) {

    const depth = Number(distance);

    if (!Number.isFinite(depth) || depth < 0) {
        return { coreOpacity: 0, haloOpacity: 0 };
    }

    return {
        coreOpacity: clamp((depth - 0.5) / 0.6, 0, 1),
        haloOpacity: clamp((depth - 0.35) / 0.9, 0, 1) * 0.85
    };

}
