/**
 * Mode densite (DR4-07, corrige et documente en DR4-08).
 *
 * Deux mesures differentes, jamais confondues :
 *
 * - **densite angulaire** : nombre de sources par degre carre, compte dans une
 *   grille de cellules en ascension droite et declinaison. La surface d'une
 *   cellule n'est **pas** de 1 deg² : une cellule de `cellDeg` degres couvre
 *
 *       A = (180/pi) · cellDeg · (sin dec2 − sin dec1)   [deg²]
 *
 *   qui vaut 1 deg² a l'equateur et tend vers 0 aux poles. La densite divise
 *   donc le compte par cette surface reelle. Consequence assumee : une cellule
 *   polaire est petite, donc bruyante ; la legende le dit et la surface est
 *   publiee.
 * - **densite volumique estimee** : nombre de sources par parsec cube, compte
 *   dans une grille cartesienne de `voxelPc` de cote, centree sur le Soleil et
 *   bornee a `radiusPc`. Les distances viennent de l'inversion de la parallaxe,
 *   sans correction du biais de Lutz-Kelker ; un voxel qui chevauche la limite
 *   du rayon est sous-estime.
 *
 * Dans les deux cas la population de reference est celle qui est servie (le
 * profil actif), **avant** les filtres de l'interface : changer un filtre ne
 * recalcule pas la carte. Les classes sont logarithmiques, de 0 a 255, et
 * servent uniquement a colorer les points : aucune position, aucune taille et
 * aucune opacite ne change.
 *
 * Une concentration ne demontre pas a elle seule l'existence d'une structure
 * astrophysique : le mode densite montre ou les sources sont nombreuses, il
 * ne dit pas pourquoi.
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

export const DENSITY_DEFAULT_CELL_DEG = 1.0;

export const DENSITY_DEFAULT_VOXEL_PC = 5.0;

/** Rampe de couleur du shader, du plus faible au plus dense. */
export const DENSITY_RAMP = Object.freeze([
    [0.16, 0.22, 0.42],
    [0.43, 0.83, 0.91],
    [0.95, 0.70, 0.37],
    [1.00, 0.95, 0.86]
]);

/**
 * Classe 0..255, echelle logarithmique, depuis un tableau de valeurs.
 *
 * `bounds` (DR4-09) verrouille l'echelle : `{ min, max }` dans l'unite du
 * mode. Sans bornes, le maximum des donnees fixe le sommet, comme avant. Avec
 * bornes, deux profils ou deux releases se comparent sur la meme echelle.
 * Traitement hors echelle : une valeur sous `min` est ramenee a la classe 1
 * (visible, en bas d'echelle), une valeur au-dessus de `max` a la classe 255.
 * Aucune valeur n'est supprimee par le verrouillage.
 */
/** Bornes valides, ou `null` : une borne illisible ne verrouille rien. */
function boundedOrNull(bounds) {

    if (!bounds) {
        return null;
    }

    const min = Number(bounds.min);

    const max = Number(bounds.max);

    if (!Number.isFinite(max) || max <= 0) {
        return null;
    }

    return {
        min: Number.isFinite(min) && min > 0 ? min : 0,
        max
    };

}

export function densityClasses(counts, bounds = null) {

    const classes = new Uint8Array(counts.length);

    let maximum = 0;

    for (let i = 0; i < counts.length; i++) {
        if (counts[i] > maximum) {
            maximum = counts[i];
        }
    }

    const lockedTop = bounds && Number.isFinite(Number(bounds.max))
        ? Number(bounds.max)
        : 0;

    // Une borne haute inutilisable annule le verrouillage : la borne basse
    // seule ne doit jamais decaler une echelle automatique.
    const lockedFloor = lockedTop > 0 && bounds && Number.isFinite(Number(bounds.min))
        ? Math.max(0, Number(bounds.min))
        : 0;

    const top = lockedTop > 0 ? lockedTop : maximum;

    if (!(top > 0)) {
        return classes;
    }

    const logTop = Math.log1p(top);

    const logFloor = Math.log1p(lockedFloor);

    const span = logTop - logFloor;

    for (let i = 0; i < counts.length; i++) {

        if (counts[i] <= 0) {
            classes[i] = 0;
            continue;
        }

        const level = span > 0
            ? (Math.log1p(counts[i]) - logFloor) / span
            : 1;

        classes[i] = Math.max(
            1,
            Math.min(255, Math.round(255 * level))
        );

    }

    return classes;
}

/**
 * Valeur de densite d'une classe, sur une echelle bornee.
 * Inverse exact de `densityClasses(counts, { min, max })`.
 */
export function densityValueForBounds(min, max, level) {

    const floor = Math.log1p(Math.max(0, Number(min) || 0));

    const top = Math.log1p(Math.max(0, Number(max) || 0));

    const share = Math.min(255, Math.max(0, Number(level) || 0)) / 255;

    return Math.expm1(floor + (top - floor) * share);

}

/** Valeur d'une classe, pour les bornes de la legende. */
export function densityValueOfClass(classes, maximum, level) {

    if (!(maximum > 0)) {
        return 0;
    }

    return Math.expm1(
        Math.log1p(maximum) * Math.min(255, Math.max(0, level)) / 255
    );

}

function summarise(classes, cells, values, extra) {

    let maximum = 0;
    let minimum = 0;

    for (let i = 0; i < values.length; i++) {

        const value = values[i];

        if (!(value > 0)) {
            continue;
        }

        if (value > maximum) {
            maximum = value;
        }

        if (minimum === 0 || value < minimum) {
            minimum = value;
        }

    }

    return {
        classes,
        values,
        cells,
        minimum,
        maximum,
        scale: "log",
        ...extra
    };

}

/**
 * Surface reelle, en degres carres, d'une cellule de `cellDeg` degres comprise
 * entre les declinaisons `decLow` et `decHigh` (en degres).
 */
export function cellAreaDeg2(cellDeg, decLow, decHigh) {

    const toRad = Math.PI / 180;

    const low = Math.max(-90, Math.min(90, decLow));
    const high = Math.max(-90, Math.min(90, decHigh));

    const solidAngle = cellDeg * toRad *
        (Math.sin(high * toRad) - Math.sin(low * toRad));

    // 1 sr = (180/pi)² deg²
    return Math.max(0, solidAngle) * Math.pow(180 / Math.PI, 2);

}

/** Densite angulaire complete : classes, densites par source, bornes. */
export function angularDensity(
    positions,
    count,
    cellDeg = DENSITY_DEFAULT_CELL_DEG,
    options = {}
) {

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

    // Surface reelle de chaque cellule, depuis sa bande de declinaison.
    const areas = new Float64Array(counts.length);

    for (let row = 0; row < cellsY; row++) {

        const decLow = -90 + row * cellDeg;
        const area = cellAreaDeg2(cellDeg, decLow, decLow + cellDeg);

        for (let column = 0; column < cellsX; column++) {
            areas[row * cellsX + column] = area;
        }

    }

    // Densites par cellule, puis par source.
    const cellDensity = new Float64Array(counts.length);

    for (let key = 0; key < counts.length; key++) {

        cellDensity[key] = areas[key] > 0
            ? counts[key] / areas[key]
            : 0;

    }

    const classes = densityClasses(cellDensity, boundedOrNull(options.bounds));

    const values = new Float32Array(count);

    for (let i = 0; i < count; i++) {
        values[i] = keys[i] < 0 ? 0 : cellDensity[keys[i]];
    }

    const result = new Uint8Array(count);

    for (let i = 0; i < count; i++) {
        result[i] = keys[i] < 0 ? 0 : classes[keys[i]];
    }

    let populated = 0;

    for (let key = 0; key < counts.length; key++) {
        if (counts[key] > 0) {
            populated += 1;
        }
    }

    return summarise(result, populated, values, {
        mode: "angular",
        cellDeg,
        cellsX,
        cellsY,
        bounds: boundedOrNull(options.bounds),
        unit: DENSITY_UNITS.angular,
        area:
            "cellule de " + cellDeg + "° × " + cellDeg +
            "° en RA/Dec, surface réelle (180/π)·Δ · (sin δ₂ − sin δ₁)",
        caveat:
            "Une cellule polaire est petite, donc bruyante : sa densité est " +
            "exacte pour sa surface, mais instable au moindre comptage."
    });

}

/** Densite volumique estimee : classes, densites par source, bornes. */
export function volumetricDensity(
    positions,
    count,
    voxelPc = DENSITY_DEFAULT_VOXEL_PC,
    radiusPc = 100.0,
    options = {}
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

    // Le voxel est un cube de cote `voxelPc` : son volume ne depend pas de sa
    // position, sauf pour la maille qui chevauche la limite du rayon.
    const volume = voxelPc * voxelPc * voxelPc;

    const cellDensity = new Float64Array(counts.length);

    for (let key = 0; key < counts.length; key++) {
        cellDensity[key] = counts[key] / volume;
    }

    const classes = densityClasses(cellDensity, boundedOrNull(options.bounds));

    const values = new Float32Array(count);

    for (let i = 0; i < count; i++) {
        values[i] = keys[i] < 0 ? 0 : cellDensity[keys[i]];
    }

    const result = new Uint8Array(count);

    for (let i = 0; i < count; i++) {
        result[i] = keys[i] < 0 ? 0 : classes[keys[i]];
    }

    let populated = 0;

    for (let key = 0; key < counts.length; key++) {
        if (counts[key] > 0) {
            populated += 1;
        }
    }

    return summarise(result, populated, values, {
        mode: "volumetric",
        voxelPc,
        radiusPc,
        side,
        bounds: boundedOrNull(options.bounds),
        unit: DENSITY_UNITS.volumetric,
        area:
            "voxel cubique de " + voxelPc + " pc de côté, grille de " +
            side + "³ mailles sur ±" + radiusPc + " pc",
        caveat:
            "Distance par inversion de parallaxe non corrigée ; un voxel qui " +
            "chevauche la limite du rayon est sous-estimé ; aucune correction " +
            "de sélection."
    });

}

/** Compatibilite : classes seules d'une densite angulaire. */
export function angularDensityClasses(positions, count, cellDeg = 1.0) {

    return angularDensity(positions, count, cellDeg).classes;

}

/** Compatibilite : classes seules d'une densite volumique. */
export function volumetricDensityClasses(
    positions,
    count,
    voxelPc = 5.0,
    radiusPc = 100.0
) {

    return volumetricDensity(positions, count, voxelPc, radiusPc).classes;

}

/** Densite complete pour un mode, ou `null` quand le mode est desactive. */
export function densityGridFor(mode, positions, count, options = {}) {

    if (mode === "angular") {

        return angularDensity(
            positions,
            count,
            options.cellDeg ?? DENSITY_DEFAULT_CELL_DEG,
            options
        );

    }

    if (mode === "volumetric") {

        return volumetricDensity(
            positions,
            count,
            options.voxelPc ?? DENSITY_DEFAULT_VOXEL_PC,
            options.radiusPc ?? 100.0,
            options
        );

    }

    return null;

}

/** Compatibilite : classes seules pour un mode. */
export function densityClassesFor(mode, positions, count, options = {}) {

    return densityGridFor(mode, positions, count, options)?.classes ?? null;

}

/* ===== Densite courante, partagee avec l'inspecteur ===== */

let current = null;

export function setCurrentDensity(density, population = null) {

    current = density === null
        ? null
        : { density, population };

}

/** Valeur et contexte de la densite locale d'une source, ou `null`. */
export function currentDensityAt(index) {

    if (current === null) {
        return null;
    }

    const { density, population } = current;

    if (!Number.isInteger(index) || index < 0 || index >= density.values.length) {
        return null;
    }

    return {
        mode: density.mode,
        value: density.values[index],
        unit: density.unit,
        area: density.area,
        caveat: density.caveat,
        minimum: density.minimum,
        maximum: density.maximum,
        population
    };

}
