/**
 * Preferences graphiques persistees (DA10).
 *
 * Une seule liste de cles, un seul validateur : chaque reglage relu depuis
 * `localStorage` est converti, borne puis ramene a sa valeur par defaut s'il
 * est illisible. Sans cela, une valeur ancienne ou corrompue pouvait laisser
 * un curseur hors de sa plage, voire bloquer le rendu au chargement.
 *
 * Ce module ne depend ni du DOM ni de Three.js, et accepte un stockage
 * injectable : il est testable seul, et un navigateur qui refuse le stockage
 * (mode prive, quota) se contente de garder les valeurs par defaut pour la
 * session sans lever d'exception.
 *
 * Les filtres scientifiques et la rotation automatique ne figurent pas ici :
 * les premiers sont des etats temporaires de selection, la seconde est un
 * mouvement de camera qui s'arrete de lui-meme (DA-R02), pas une preference
 * d'affichage.
 */

export const GRAPHICS_PREFERENCE_KEYS = Object.freeze({

    stellarProfile: "gaia.render-profile",
    typeProfile: "gaia.type-profile",
    selectionSphere: "gaia.selection-sphere",

    photometricMode: "gaia.photometric-mode",
    exposure: "gaia.exposure",
    magnitudeLimit: "gaia.magnitude-limit",
    faintVisibility: "gaia.faint-visibility",

    nightVision: "gaia.night-vision",
    distanceShells: "gaia.distance-shells",

    // DR4-08 : etat ouvert ou replie du panneau release et profil. Il etait
    // la cause principale des panneaux ecrases en hauteur.
    releasePanelOpen: "gaia.release-panel-open",

    // DR4-08 : rendu d'exploration ou rendu de reference photometrique.
    renderMode: "gaia.render-mode",

    // DR4-09 : tolerance et previsualisation de la selection d'etoile.
    precisePick: "gaia.precise-pick",
    hoverPreview: "gaia.hover-preview",

    // DR4-09 : compression de saturation du rendu d'exploration, en
    // pourcentage. Zero laisse le rendu inchange.
    saturationGuard: "gaia.saturation-guard",

    // DR4-09 : rendu analytique des densites et verrouillage de l'echelle.
    densityAnalytic: "gaia.density-analytic",
    densityScaleLock: "gaia.density-scale-lock",

    // DR4-09-B : mode densite (off, angular, volumetric). Il revenait a
    // « desactive » a chaque rechargement. Les bornes verrouillees sont
    // stockees a part, par mode (voir density_state.js).
    densityMode: "gaia.density-mode",

    // DR4-09-B : operateur de tone mapping applique apres l'accumulation
    // lumineuse.
    toneMapping: "gaia.tone-mapping"

});

const BOOLEAN_TRUE = new Set(["1", "true", "on", "yes"]);

const BOOLEAN_FALSE = new Set(["0", "false", "off", "no"]);

const DEFINITIONS = Object.freeze({

    stellarProfile: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.stellarProfile,
        kind: "index",
        max: 3,
        fallback: 0
    }),

    typeProfile: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.typeProfile,
        kind: "choice",
        values: Object.freeze(["a", "b", "c"]),
        fallback: "a"
    }),

    selectionSphere: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.selectionSphere,
        kind: "boolean",
        fallback: true
    }),

    photometricMode: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.photometricMode,
        kind: "boolean",
        fallback: true
    }),

    exposure: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.exposure,
        kind: "number",
        min: -5,
        max: 10,
        step: 0.1,
        fallback: 0
    }),

    // DR4-07 : la magnitude limite par defaut passe de 18 a 22. Le catalogue
    // DR4 a une magnitude mediane de 20,96 : a 18, 84,87 % des sources
    // etaient masquees par le shader, alors que DR3 (mediane 15,67) n'en
    // perdait que 28,27 %. A 22, 10,75 % restent masquees.
    magnitudeLimit: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.magnitudeLimit,
        kind: "number",
        min: 6,
        max: 30,
        step: 0.1,
        fallback: 22
    }),

    // Plancher de lisibilite des etoiles faibles, en pourcentage. Zero
    // conserve exactement le rendu historique.
    faintVisibility: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.faintVisibility,
        kind: "number",
        min: 0,
        max: 100,
        step: 1,
        fallback: 35
    }),

    nightVision: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.nightVision,
        kind: "boolean",
        fallback: false
    }),

    distanceShells: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.distanceShells,
        kind: "boolean",
        fallback: true
    }),

    releasePanelOpen: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.releasePanelOpen,
        kind: "boolean",
        fallback: true
    }),

    // « exploration » par defaut : lisibilite, avec amplification assumee et
    // nommee. « reference » conserve la photometrie telle quelle.
    renderMode: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.renderMode,
        kind: "choice",
        values: Object.freeze(["exploration", "reference"]),
        fallback: "exploration"
    }),

    // La selection precise elargit la tolerance et ouvre la liste de
    // candidats. Desactivee par defaut : le clic reste immediat.
    precisePick: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.precisePick,
        kind: "boolean",
        fallback: false
    }),

    // L'apercu au survol est actif par defaut : il n'agit qu'apres l'arret
    // du curseur, donc il ne coute rien pendant une rotation.
    hoverPreview: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.hoverPreview,
        kind: "boolean",
        fallback: true
    }),

    saturationGuard: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.saturationGuard,
        kind: "number",
        min: 0,
        max: 100,
        step: 1,
        fallback: 0
    }),

    densityAnalytic: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.densityAnalytic,
        kind: "boolean",
        fallback: false
    }),

    densityScaleLock: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.densityScaleLock,
        kind: "boolean",
        fallback: false
    }),

    densityMode: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.densityMode,
        kind: "choice",
        values: Object.freeze(["off", "angular", "volumetric"]),
        fallback: "off"
    }),

    // La courbe filmique est le choix par defaut : elle preserve les coeurs
    // brillants sans ecreter les regions denses.
    toneMapping: Object.freeze({
        key: GRAPHICS_PREFERENCE_KEYS.toneMapping,
        kind: "choice",
        values: Object.freeze([
            "linear",
            "reinhard",
            "reinhard-white",
            "log",
            "filmic",
            "shoulder"
        ]),
        fallback: "filmic"
    })

});

function resolveStorage(storage) {

    if (storage) {
        return storage;
    }

    try {
        return typeof window === "undefined"
            ? null
            : window.localStorage;
    } catch {
        return null;
    }

}

export function readStoredValue(key, storage = null) {

    const target = resolveStorage(storage);

    if (!target) {
        return null;
    }

    try {
        return target.getItem(key);
    } catch {
        return null;
    }

}

export function writeStoredValue(key, value, storage = null) {

    const target = resolveStorage(storage);

    if (!target) {
        return false;
    }

    try {
        target.setItem(key, String(value));
        return true;
    } catch {
        return false;
    }

}

export function removeStoredValue(key, storage = null) {

    const target = resolveStorage(storage);

    if (!target) {
        return false;
    }

    try {
        target.removeItem(key);
        return true;
    } catch {
        return false;
    }

}

function snapToStep(value, min, step) {

    if (!Number.isFinite(step) || step <= 0 || !Number.isFinite(min)) {
        return value;
    }

    const steps = Math.round((value - min) / step);

    return Number((min + steps * step).toFixed(6));

}

/**
 * Nombre relu et borne : une valeur non finie retombe sur `fallback`, une
 * valeur hors plage est ramenee dans la plage puis alignee sur le pas.
 */
export function parseStoredNumber(raw, options = {}) {

    const fallback = Number.isFinite(Number(options.fallback))
        ? Number(options.fallback)
        : 0;

    if (raw === null || raw === undefined) {
        return fallback;
    }

    const text = String(raw).trim();

    if (text === "") {
        return fallback;
    }

    const value = Number(text);

    if (!Number.isFinite(value)) {
        return fallback;
    }

    const min = Number.isFinite(Number(options.min))
        ? Number(options.min)
        : -Infinity;

    const max = Number.isFinite(Number(options.max))
        ? Number(options.max)
        : Infinity;

    return snapToStep(
        Math.min(max, Math.max(min, value)),
        min,
        Number(options.step)
    );

}

export function parseStoredBoolean(raw, fallback = false) {

    if (raw === null || raw === undefined) {
        return Boolean(fallback);
    }

    const text = String(raw).trim().toLowerCase();

    if (BOOLEAN_TRUE.has(text)) {
        return true;
    }

    if (BOOLEAN_FALSE.has(text)) {
        return false;
    }

    return Boolean(fallback);

}

export function parseStoredIndex(raw, options = {}) {

    const fallback = Number.isInteger(options.fallback)
        ? options.fallback
        : 0;

    const max = Number.isInteger(options.max)
        ? options.max
        : 0;

    if (raw === null || raw === undefined) {
        return fallback;
    }

    const text = String(raw).trim();

    if (text === "") {
        return fallback;
    }

    const value = Number(text);

    if (!Number.isInteger(value) || value < 0 || value > max) {
        return fallback;
    }

    return value;

}

export function parseStoredChoice(raw, options = {}) {

    const values = Array.isArray(options.values)
        ? options.values
        : [];

    return values.includes(raw) ? raw : options.fallback ?? null;

}

function definitionOf(name) {

    return Object.prototype.hasOwnProperty.call(DEFINITIONS, name)
        ? DEFINITIONS[name]
        : null;

}

export function readPreference(name, storage = null) {

    const definition = definitionOf(name);

    if (!definition) {
        return null;
    }

    const raw = readStoredValue(definition.key, storage);

    switch (definition.kind) {

        case "boolean":
            return parseStoredBoolean(raw, definition.fallback);

        case "number":
            return parseStoredNumber(raw, definition);

        case "index":
            return parseStoredIndex(raw, definition);

        case "choice":
            return parseStoredChoice(raw, definition);

        default:
            return definition.fallback;

    }

}

export function writePreference(name, value, storage = null) {

    const definition = definitionOf(name);

    if (!definition) {
        return false;
    }

    let serialised;

    switch (definition.kind) {

        case "boolean":
            serialised = value ? "1" : "0";
            break;

        case "number":
            serialised = String(parseStoredNumber(value, definition));
            break;

        case "index":
            serialised = String(parseStoredIndex(value, definition));
            break;

        case "choice":
            serialised = String(parseStoredChoice(value, definition));
            break;

        default:
            return false;

    }

    return writeStoredValue(definition.key, serialised, storage);

}

/**
 * Toutes les preferences graphiques, validees independamment les unes des
 * autres : une cle corrompue ne contamine pas ses voisines.
 */
export function readGraphicsPreferences(storage = null) {

    const preferences = {};

    for (const name of Object.keys(DEFINITIONS)) {
        preferences[name] = readPreference(name, storage);
    }

    return preferences;

}
