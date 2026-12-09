/**
 * Mode densite (DR4-07, experimental).
 *
 * Deux mesures differentes, jamais confondues :
 *
 * - **densite angulaire** : nombre de sources par degre carre, compte dans une
 *   grille de cellules sur la sphere (1 degre par defaut). C'est une
 *   projection : une cellule dense peut contenir une seule couche de sources
 *   proches ou plusieurs nuages alignes.
 * - **densite volumique estimee** : nombre de sources par parsec cube, compte
 *   dans une grille cartesienne (5 pc par defaut) construite sur les positions
 *   derivees de la parallaxe (1000 / parallaxe, sans correction). C'est une
 *   estimation : le biais d'inversion de la parallaxe n'est pas corrige.
 *
 * Les deux fonctions renvoient une classe 0..255 par source, echelle
 * logarithmique, pour colorer les points. Aucune position n'est modifiee :
 * seule la couleur d'affichage change.
 *
 * Une concentration n'est pas une structure astrophysique : le mode densite
 * montre ou les sources sont nombreuses, il ne dit pas pourquoi.
 */

export const DENSITY_MODES = Object.freeze(["off", "angular", "volumetric"]);

export const DENSITY_LABELS = Object.freeze({
    off: "Désactivé",
    angular: "Densité angulaire",
    volumetric: "Densité volumique estimée"
});

export const DENSITY_UNITS = Object.freeze({
    angular: "sources par degré carré",
    volumetric: "sources par parsec cube (estimation)"
});

/** Classe 0..255, echelle logarithmique, depuis un tableau de comptes. */
export function densityClasses(counts) {

    const classes = new Uint8Array(counts.length);

    let maximum = 0;

    for (let i = 0; i < counts.length; i++) {
        if (counts[i] > maximum) {
            maximum = counts[i];
        }
    }

    if (maximum <= 0) {
        return classes;
    }

    const scale = Math.log1p(maximum);

    for (let i = 0; i < counts.length; i++) {

        if (counts[i] <= 0) {
            classes[i] = 0;
            continue;
        }

        classes[i] = Math.max(
            1,
            Math.min(255, Math.round(255 * Math.log1p(counts[i]) / scale))
        );

    }

    return classes;
}

/**
 * Densite angulaire : cellules de `cellDeg` degres en ascension droite et en
 * declinaison, lues depuis les positions cartesiennes (donc sans reecrire les
 * coordonnees du catalogue).
 */
export function angularDensityClasses(positions, count, cellDeg = 1.0) {

    if (!(positions instanceof Float32Array) || positions.length < count * 3) {
        throw new Error("Positions invalides pour la densite angulaire.");
    }

    if (!(cellDeg > 0)) {
        throw new Error("Taille de cellule invalide.");
    }

    const cellsX = Math.max(1, Math.round(360 / cellDeg));
    const cellsY = Math.max(1, Math.round(180 / cellDeg));

    const keys = new Int32Array(count);
    const counts = new Int32Array(cellsX * cellsY);

    for (let i = 0; i < count; i++) {

        const x = positions[i * 3];
        const y = positions[i * 3 + 1];
        const z = positions[i * 3 + 2];

        const radius = Math.sqrt(x * x + y * y + z * z);

        if (!(radius > 0) || !Number.isFinite(radius)) {
            keys[i] = -1;
            continue;
        }

        const ra = Math.atan2(y, x) * 180 / Math.PI;
        const dec = Math.asin(Math.max(-1, Math.min(1, z / radius))) * 180 / Math.PI;

        const column = Math.min(
            cellsX - 1,
            Math.max(0, Math.floor((ra + 180) / cellDeg))
        );

        const row = Math.min(
            cellsY - 1,
            Math.max(0, Math.floor((dec + 90) / cellDeg))
        );

        const key = row * cellsX + column;

        keys[i] = key;
        counts[key] += 1;

    }

    const classes = densityClasses(counts);
    const result = new Uint8Array(count);

    for (let i = 0; i < count; i++) {
        result[i] = keys[i] < 0 ? 0 : classes[keys[i]];
    }

    return result;
}

/**
 * Densite volumique estimee : grille cartesienne de `voxelPc` parsecs,
 * centree sur le Soleil, bornee a `radiusPc`.
 */
export function volumetricDensityClasses(
    positions,
    count,
    voxelPc = 5.0,
    radiusPc = 100.0
) {

    if (!(positions instanceof Float32Array) || positions.length < count * 3) {
        throw new Error("Positions invalides pour la densite volumique.");
    }

    if (!(voxelPc > 0) || !(radiusPc > 0)) {
        throw new Error("Parametres de grille invalides.");
    }

    const side = Math.max(1, Math.round((2 * radiusPc) / voxelPc));

    const keys = new Int32Array(count);
    const counts = new Int32Array(side * side * side);

    for (let i = 0; i < count; i++) {

        const x = positions[i * 3];
        const y = positions[i * 3 + 1];
        const z = positions[i * 3 + 2];

        if (
            !Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z) ||
            Math.abs(x) > radiusPc || Math.abs(y) > radiusPc || Math.abs(z) > radiusPc
        ) {
            keys[i] = -1;
            continue;
        }

        const column = Math.min(side - 1, Math.max(0, Math.floor((x + radiusPc) / voxelPc)));
        const row = Math.min(side - 1, Math.max(0, Math.floor((y + radiusPc) / voxelPc)));
        const depth = Math.min(side - 1, Math.max(0, Math.floor((z + radiusPc) / voxelPc)));

        const key = (depth * side + row) * side + column;

        keys[i] = key;
        counts[key] += 1;

    }

    const classes = densityClasses(counts);
    const result = new Uint8Array(count);

    for (let i = 0; i < count; i++) {
        result[i] = keys[i] < 0 ? 0 : classes[keys[i]];
    }

    return result;
}

/** Classes pour un mode, ou `null` quand le mode est desactive. */
export function densityClassesFor(mode, positions, count, options = {}) {

    if (mode === "angular") {
        return angularDensityClasses(
            positions,
            count,
            options.cellDeg ?? 1.0
        );
    }

    if (mode === "volumetric") {
        return volumetricDensityClasses(
            positions,
            count,
            options.voxelPc ?? 5.0,
            options.radiusPc ?? 100.0
        );
    }

    return null;
}
