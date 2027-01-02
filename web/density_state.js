/**
 * Etat persistant des controles de densite (DR4-09-B).
 *
 * Cause racine corrigee ici : seuls `densityAnalytic` et `densityScaleLock`
 * etaient memorises. Le mode (`#density-mode`) revenait a « desactive » a chaque
 * rechargement, et les bornes de l'echelle verrouillee n'etaient jamais
 * ecrites : apres un changement de release ou de profil, le verrou restait
 * coche mais `readBounds()` renvoyait `null`, donc l'echelle automatique etait
 * recalculee sur la population active.
 *
 * Trois regles portees par ce module, sans DOM ni Three.js :
 *
 * - le mode est une preference validee (`off`, `angular`, `volumetric`) ;
 * - les bornes verrouillees sont memorisees **par mode**, donc par unite :
 *   une borne en sources/deg² n'est jamais relue comme une borne en
 *   sources/pc³, et changer de mode ne transfere aucune borne ;
 * - deverrouiller efface les bornes memorisees : l'echelle redevient
 *   automatique et suit le maximum de la population active.
 *
 * Un verrou sans bornes memorisees (premiere utilisation, ou mode jamais
 * verrouille) capture les bornes du mode courant sur la population active,
 * arrondies a trois chiffres significatifs, telles qu'affichees. Ce sont ces
 * valeurs affichees qui sont ensuite appliquees et persistees, donc un
 * rechargement redonne exactement les memes classes.
 */

import {
    readPreference,
    readStoredValue,
    removeStoredValue,
    writePreference,
    writeStoredValue
} from "./graphics_preferences.js";

export const DENSITY_STATE_MODES = Object.freeze([
    "off",
    "angular",
    "volumetric"
]);

/** Cles de stockage des bornes, une par mode donc une par unite. */
export const DENSITY_BOUNDS_KEYS = Object.freeze({
    angular: "gaia.density-bounds-angular",
    volumetric: "gaia.density-bounds-volumetric"
});

export function isDensityMode(value) {

    return DENSITY_STATE_MODES.includes(value);

}

/** Bornes valides `{ min, max }`, ou `null` : une borne haute inutilisable ne verrouille rien. */
export function normalizeBounds(bounds) {

    if (!bounds) {
        return null;
    }

    const min = Number(bounds.min);

    const max = Number(bounds.max);

    if (!Number.isFinite(max) || max <= 0) {
        return null;
    }

    const floor = Number.isFinite(min) && min > 0 ? min : 0;

    return {
        min: Math.min(floor, max),
        max
    };

}

/** Bornes relues depuis le stockage (JSON), ou `null` si illisibles. */
export function parseBounds(raw) {

    if (raw === null || raw === undefined || raw === "") {
        return null;
    }

    try {
        return normalizeBounds(typeof raw === "string" ? JSON.parse(raw) : raw);
    } catch {
        return null;
    }

}

export function serializeBounds(bounds) {

    const normalized = normalizeBounds(bounds);

    return normalized ? JSON.stringify(normalized) : null;

}

/** Bornes saisies dans les deux champs, ou `null` si la borne haute est inutilisable. */
export function boundsFromInputs(minRaw, maxRaw) {

    const max = Number(maxRaw);

    if (!Number.isFinite(max) || max <= 0) {
        return null;
    }

    return normalizeBounds({ min: Number(minRaw), max });

}

/** Bornes affichees au premier verrouillage : maximum et minimum de la grille, 3 chiffres significatifs. */
export function captureBounds(minimum, maximum) {

    const top = Number(Number(maximum || 0).toPrecision(3));

    const low = Number(Number(minimum || 0).toPrecision(3));

    if (!Number.isFinite(top) || top <= 0) {
        return null;
    }

    return normalizeBounds({ min: low, max: top });

}

export function readBoundsForMode(mode, storage = null) {

    if (!Object.prototype.hasOwnProperty.call(DENSITY_BOUNDS_KEYS, mode)) {
        return null;
    }

    return parseBounds(readStoredValue(DENSITY_BOUNDS_KEYS[mode], storage));

}

/** Ecrit les bornes du mode, ou efface l'entree quand `bounds` est `null` ou invalide. */
export function persistDensityBounds(mode, bounds, storage = null) {

    if (!Object.prototype.hasOwnProperty.call(DENSITY_BOUNDS_KEYS, mode)) {
        return false;
    }

    const serialised = serializeBounds(bounds);

    // Effacer l'entree plutot que d'ecrire une chaine vide : la cle absente et
    // la chaine vide se relisent toutes deux comme « aucune borne », mais la
    // cle absente garde le stockage propre.
    if (serialised === null) {
        return removeStoredValue(DENSITY_BOUNDS_KEYS[mode], storage);
    }

    return writeStoredValue(DENSITY_BOUNDS_KEYS[mode], serialised, storage);

}

export function readDensityState(storage = null) {

    const mode = readPreference("densityMode", storage);

    return {
        mode: isDensityMode(mode) ? mode : "off",
        analytic: readPreference("densityAnalytic", storage) === true,
        locked: readPreference("densityScaleLock", storage) === true,
        bounds: {
            angular: readBoundsForMode("angular", storage),
            volumetric: readBoundsForMode("volumetric", storage)
        }
    };

}

export function persistDensityMode(mode, storage = null) {

    return writePreference(
        "densityMode",
        isDensityMode(mode) ? mode : "off",
        storage
    );

}

/**
 * Bornes a appliquer pour un mode verrouille.
 *
 * `saved` : bornes deja memorisees pour CE mode, ou `null`.
 * `auto` : `{ minimum, maximum }` de la population active dans CE mode.
 *
 * Une borne memorisee pour un autre mode n'est jamais consultee : l'appelant
 * passe `saved[mode]`, et ce module ne connait que la cle du mode demande.
 * `persist` dit si les bornes capturees doivent etre ecrites.
 */
export function boundsForLockedMode(mode, saved, auto) {

    if (!isDensityMode(mode) || mode === "off") {
        return { bounds: null, persist: false };
    }

    const existing = normalizeBounds(saved);

    if (existing) {
        return { bounds: existing, persist: false };
    }

    const captured = captureBounds(auto?.minimum, auto?.maximum);

    if (!captured) {
        return { bounds: null, persist: false };
    }

    return { bounds: captured, persist: true };

}
