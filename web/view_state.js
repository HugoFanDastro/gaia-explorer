/**
 * Conservation de l'etat de vue entre deux chargements de page (DR4-09-B).
 *
 * Le changement de release et de profil recharge la page : c'est ce qui rend
 * la bascule atomique cote client (voir `release_selector.js`). Le prix etait
 * une remise a zero : la camera repartait de (150, 100, 150) et l'epoque
 * repartait de l'epoque de reference du nouveau catalogue. Deux populations ne
 * pouvaient donc pas etre comparees depuis le meme point de vue, a la meme
 * date.
 *
 * Ce module fige l'etat de vue juste avant le rechargement, le relit au
 * demarrage, et calcule ce qu'il faut appliquer. Il ne touche ni au DOM ni a
 * Three.js : il accepte l'etat sous forme de tableaux et rend un plan, donc il
 * se teste seul.
 *
 * Deux regles importantes y sont portees :
 *
 * - la position est exprimee dans le repere catalogue (parsecs, origine au
 *   Soleil). DR3 et DR4 partagent ce repere, donc la position traverse la
 *   bascule sans conversion ;
 * - l'epoque memorisee est une epoque ABSOLUE (annee julienne), pas le
 *   decalage du curseur. DR3 et DR4 n'ont pas la meme epoque de reference :
 *   un decalage de 1,5 annee ne designe pas la meme date d'une release a
 *   l'autre. Le decalage propre au catalogue cible est recalcule a la
 *   relecture, et signale s'il a fallu le borner.
 *
 * Precision : `JSON.stringify` ecrit un double avec sa representation la plus
 * courte qui revient exactement a la meme valeur, donc un aller-retour par le
 * stockage ne perd aucun bit. Les tolerances ci-dessous ne servent qu'a
 * absorber l'arithmetique de la scene (renormalisation du quaternion par
 * OrbitControls, arrondi du champ), pas la serialisation.
 */

export const VIEW_STATE_KEY = "gaia.view-state";

export const VIEW_STATE_VERSION = 2;

/** Tolerance de position apres restauration, en parsecs. */
export const POSITION_TOLERANCE_PC = 1e-9;

/** Tolerance de composante de quaternion (unite renormalisee). */
export const QUATERNION_TOLERANCE = 1e-6;

/** Tolerance de champ de vision, en degres. */
export const FOV_TOLERANCE_DEG = 1e-6;

/** Tolerance d'epoque absolue, en annees juliennes (environ 30 s). */
export const EPOCH_TOLERANCE_YEARS = 1e-6;

export const NAVIGATION_MODES = Object.freeze([
    "orbit",
    "orbit_free",
    "flight"
]);

export const DEFAULT_FOV = 60;

export const MIN_FOV = 10;

export const MAX_FOV = 120;

function finiteNumber(value) {

    const numeric = Number(value);

    return Number.isFinite(numeric) ? numeric : null;

}

function finiteTriple(value) {

    if (!Array.isArray(value) || value.length !== 3) {
        return null;
    }

    const out = [];

    for (const item of value) {

        const numeric = finiteNumber(item);

        if (numeric === null) {
            return null;
        }

        out.push(numeric);

    }

    return out;

}

function finiteQuad(value) {

    if (!Array.isArray(value) || value.length !== 4) {
        return null;
    }

    const out = [];

    for (const item of value) {

        const numeric = finiteNumber(item);

        if (numeric === null) {
            return null;
        }

        out.push(numeric);

    }

    const norm = Math.hypot(...out);

    // Un quaternion de norme nulle ne represente aucune orientation : il est
    // refuse plutot que remplace silencieusement.
    if (!(norm > 0.5) || !(norm < 1.5)) {
        return null;
    }

    return out;

}

function clamp(value, min, max) {

    return Math.min(max, Math.max(min, value));

}

/**
 * Etat de vue a memoriser, ou `null` si un champ manque ou n'est pas fini.
 *
 * `epochYear` est une annee julienne absolue. `playing`, `direction`,
 * `includePartial` et `speed` sont memorises pour que la frise temporelle
 * reprenne dans l'etat ou l'utilisateur l'a laissee.
 */
export function captureViewState(input = {}) {

    const position = finiteTriple(input.position);
    const quaternion = finiteQuad(input.quaternion);
    const target = finiteTriple(input.target);

    if (!position || !quaternion || !target) {
        return null;
    }

    const fov = finiteNumber(input.fov);

    if (fov === null || fov < MIN_FOV || fov > MAX_FOV) {
        return null;
    }

    const epochYear = finiteNumber(input.epochYear);

    if (epochYear === null || epochYear <= 0) {
        return null;
    }

    const mode = NAVIGATION_MODES.includes(input.mode)
        ? input.mode
        : "orbit";

    // Vitesse temporelle (annees par seconde) et vitesse de vol (pc/s) sont
    // deux reglages distincts : les confondre remettait l'un a sa valeur par
    // defaut au retour.
    const speed = finiteNumber(input.speed);

    const flightSpeed = finiteNumber(input.flightSpeed);

    const direction = Number(input.direction) === -1 ? -1 : 1;

    return {
        version: VIEW_STATE_VERSION,
        position,
        quaternion,
        target,
        fov,
        mode,
        speed: speed === null ? null : Math.abs(speed),
        flightSpeed: flightSpeed === null ? null : Math.abs(flightSpeed),
        epochYear,
        playing: Boolean(input.playing),
        direction,
        includePartial: Boolean(input.includePartial),
        release: typeof input.release === "string" ? input.release : null,
        profile: typeof input.profile === "string" ? input.profile : null
    };

}

/**
 * Etat relu depuis une chaine (stockage) ou un objet. Toute forme inattendue
 * rend `null` : le chargement reprend alors la vue par defaut, sans erreur.
 */
export function parseViewState(raw) {

    if (raw === null || raw === undefined || raw === "") {
        return null;
    }

    let payload = raw;

    if (typeof raw === "string") {

        try {
            payload = JSON.parse(raw);
        } catch {
            return null;
        }

    }

    if (!payload || typeof payload !== "object") {
        return null;
    }

    if (payload.version !== VIEW_STATE_VERSION) {
        return null;
    }

    return captureViewState(payload);

}

export function readViewState(storage = null) {

    const target = storage ?? safeStorage();

    if (!target) {
        return null;
    }

    try {
        return parseViewState(target.getItem(VIEW_STATE_KEY));
    } catch {
        return null;
    }

}

export function writeViewState(state, storage = null) {

    const target = storage ?? safeStorage();

    if (!target || !state) {
        return false;
    }

    try {
        target.setItem(VIEW_STATE_KEY, JSON.stringify(state));
        return true;
    } catch {
        return false;
    }

}

export function clearViewState(storage = null) {

    const target = storage ?? safeStorage();

    if (!target) {
        return false;
    }

    try {
        target.removeItem(VIEW_STATE_KEY);
        return true;
    } catch {
        return false;
    }

}

/**
 * `sessionStorage` et non `localStorage` : l'etat de vue vaut pour cet onglet
 * et pour sa duree. Un nouvel onglet part de la vue par defaut, et un etat
 * oublie ne peut pas revenir des semaines plus tard.
 */
function safeStorage() {

    if (typeof window === "undefined") {
        return null;
    }

    try {
        return window.sessionStorage;
    } catch {
        return null;
    }

}

/** Epoque absolue, en annees juliennes. */
export function absoluteEpochYear(referenceEpoch, deltaYears) {

    const reference = finiteNumber(referenceEpoch);
    const delta = finiteNumber(deltaYears);

    if (reference === null || delta === null) {
        return null;
    }

    return reference + delta;

}

/**
 * Decalage a appliquer au catalogue courant pour atteindre une epoque
 * absolue.
 *
 * Si l'ecart depasse l'horizon du catalogue, le decalage est borne et
 * l'adaptation est decrite : l'appelant l'affiche, plutot que de laisser croire
 * que la date demandee a ete atteinte.
 */
export function epochDeltaFor(absoluteYear, referenceEpoch, maxYears) {

    const year = finiteNumber(absoluteYear);
    const reference = finiteNumber(referenceEpoch);
    const horizon = finiteNumber(maxYears);

    if (year === null || reference === null || horizon === null || horizon <= 0) {
        return null;
    }

    const requested = year - reference;

    if (Math.abs(requested) <= horizon) {

        return {
            deltaYears: requested,
            adapted: false,
            requestedYear: year,
            appliedYear: year,
            referenceYear: reference,
            horizonYears: horizon
        };

    }

    const bounded = Math.sign(requested) * horizon;

    return {
        deltaYears: bounded,
        adapted: true,
        requestedYear: year,
        appliedYear: reference + bounded,
        referenceYear: reference,
        horizonYears: horizon
    };

}

/**
 * Plan de restauration applique au demarrage.
 *
 * `options.referenceEpoch` et `options.maxYears` viennent des metadonnees du
 * catalogue charge ; `options.minDistance` / `options.maxDistance` viennent des
 * bornes d'OrbitControls. La distance camera-pivot n'est ramenee dans ces
 * bornes qu'en mode orbital : en vol libre, le pivot n'est qu'un repere de
 * retour et rien ne justifie de deplacer la camera.
 */
export function restoreViewState(state, options = {}) {

    if (!state) {
        return null;
    }

    const referenceEpoch = finiteNumber(options.referenceEpoch);
    const maxYears = finiteNumber(options.maxYears);

    let epoch = null;

    if (referenceEpoch !== null && maxYears !== null) {
        epoch = epochDeltaFor(state.epochYear, referenceEpoch, maxYears);
    }

    let position = state.position.slice();
    let target = state.target.slice();

    const minDistance = finiteNumber(options.minDistance);
    const maxDistance = finiteNumber(options.maxDistance);

    let distanceAdapted = false;

    if (
        state.mode !== "flight" &&
        minDistance !== null &&
        maxDistance !== null
    ) {

        const offset = [
            position[0] - target[0],
            position[1] - target[1],
            position[2] - target[2]
        ];

        const distance = Math.hypot(...offset);

        if (distance > 0) {

            const bounded = clamp(distance, minDistance, maxDistance);

            if (bounded !== distance) {

                const scale = bounded / distance;

                position = [
                    target[0] + offset[0] * scale,
                    target[1] + offset[1] * scale,
                    target[2] + offset[2] * scale
                ];

                distanceAdapted = true;

            }

        }

    }

    return {

        position,
        quaternion: state.quaternion.slice(),
        target,
        fov: clamp(state.fov, MIN_FOV, MAX_FOV),
        mode: state.mode,
        speed: state.speed,
        flightSpeed: state.flightSpeed ?? null,
        playing: state.playing,
        direction: state.direction,
        includePartial: state.includePartial,
        epochYear: epoch ? epoch.appliedYear : null,
        deltaYears: epoch ? epoch.deltaYears : null,
        epochAdaptation: epoch && epoch.adapted ? epoch : null,
        distanceAdapted,
        release: state.release,
        profile: state.profile

    };

}
