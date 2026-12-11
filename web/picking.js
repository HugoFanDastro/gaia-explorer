/**
 * Selection d'une etoile a l'ecran : index spatial, classement des candidats.
 *
 * Le defaut corrige (DR4-09) : l'ancien code gardait l'etoile dont le **centre**
 * projetait au pixel le plus proche du curseur, a egalite de distance seulement
 * la profondeur departageait. Deux etoiles alignees donnaient donc souvent
 * l'etoile de fond, alors que l'etoile de premier plan couvrait le curseur de
 * son sprite. Le proprietaire visait une etoile visible et en obtenait une
 * autre, situee derriere.
 *
 * Trois regles remplacent cette distance brute :
 *
 * 1. **Couverture.** Un sprite couvre le curseur quand la distance en pixels
 *    au centre est inferieure ou egale a son rayon a l'ecran. Parmi les
 *    sprites qui couvrent, le plus proche de la camera gagne : c'est celui qui
 *    est peint devant. Un astre de fond ne peut donc plus voler la selection.
 * 2. **Ecart.** Si aucun sprite ne couvre le curseur, on classe par ecart au
 *    bord du sprite (`distance - rayon`), puis par profondeur a egalite.
 *    Une etoile faible et fine n'est pas ecartee au profit d'une etoile
 *    brillante : seule la geometrie decide.
 * 3. **Candidats.** Toutes les etoiles retenues sont rendues dans l'ordre de
 *    decision, pour que l'utilisateur puisse choisir quand deux astres sont
 *    indiscernables a l'ecran.
 *
 * Ce module ne depend ni du DOM ni de Three.js : il recoit des nombres et
 * rend des nombres, donc il est testable seul. La projection, la propagation
 * temporelle et le calcul de taille restent dans `selection.js`.
 */

export const PICK_DEFAULTS = Object.freeze({

    /** Ecart maximal au curseur, en pixels CSS, hors couverture. */
    tolerancePx: 9,

    /** Ecart maximal en mode selection precise. */
    preciseTolerancePx: 14,

    /** Rayon minimal d'un sprite, en pixels CSS (un point fait 1 px). */
    minRadiusPx: 1.5,

    /** Nombre de candidats gardes pour la liste. */
    maxCandidates: 6,

    /** Cote d'une maille de l'index spatial, en pixels CSS. */
    cellSizePx: 16

});

/**
 * Rayon d'un sprite a l'ecran, en pixels CSS.
 *
 * `gl_PointSize` est exprime en pixels du tampon de dessin : il faut diviser
 * par le rapport de pixels pour obtenir une taille CSS. Un point d'un pixel
 * n'a pas de rayon nul : il couvre le pixel ou son centre tombe, donc le
 * rayon plancher vaut au moins un demi-pixel.
 */
export function spritePickRadius(
    sizeDevicePixels,
    pixelRatio = 1,
    minRadiusPx = PICK_DEFAULTS.minRadiusPx
) {

    const ratio = Number(pixelRatio) > 0 ? Number(pixelRatio) : 1;

    const size = Number(sizeDevicePixels);

    const floor = Number(minRadiusPx) > 0
        ? Number(minRadiusPx)
        : PICK_DEFAULTS.minRadiusPx;

    if (!Number.isFinite(size) || size <= 0) {
        return floor;
    }

    return Math.max(floor, size / ratio * 0.5);

}

/**
 * Classe des candidats et choisit la cible.
 *
 * Chaque candidat : `{ index, pixelDistance, radiusPx, depth, visible }`.
 * `depth` est la distance a la camera (petit = proche). `pixelDistance` est
 * la distance en pixels CSS entre le curseur et le centre projete.
 *
 * Retourne `{ target, candidates, covering }` :
 * - `candidates` : tous les candidats retenus, dans l'ordre de decision ;
 * - `target` : le premier de cette liste, ou `null` ;
 * - `covering` : nombre de sprites qui couvrent le curseur.
 */
export function rankCandidates(candidates, options = {}) {

    const tolerance = Number(options.tolerancePx) > 0
        ? Number(options.tolerancePx)
        : PICK_DEFAULTS.tolerancePx;

    const minRadius = Number(options.minRadiusPx) > 0
        ? Number(options.minRadiusPx)
        : PICK_DEFAULTS.minRadiusPx;

    const limit = Number.isInteger(options.maxCandidates)
        ? options.maxCandidates
        : PICK_DEFAULTS.maxCandidates;

    const covered = [];

    const around = [];

    for (const candidate of candidates ?? []) {

        if (!candidate || candidate.visible === false) {
            continue;
        }

        const pixelDistance = Number(candidate.pixelDistance);

        if (!Number.isFinite(pixelDistance) || pixelDistance < 0) {
            continue;
        }

        const radius = Math.max(
            minRadius,
            Number.isFinite(Number(candidate.radiusPx))
                ? Number(candidate.radiusPx)
                : minRadius
        );

        const item = {
            index: candidate.index,
            pixelDistance,
            radiusPx: radius,
            depth: Number.isFinite(Number(candidate.depth))
                ? Number(candidate.depth)
                : Infinity,
            gap: Math.max(0, pixelDistance - radius)
        };

        if (pixelDistance <= radius) {
            covered.push(item);
        } else if (pixelDistance <= tolerance) {
            around.push(item);
        }

    }

    covered.sort(
        (a, b) =>
            a.depth - b.depth ||
            a.pixelDistance - b.pixelDistance ||
            a.index - b.index
    );

    around.sort(
        (a, b) =>
            a.gap - b.gap ||
            a.depth - b.depth ||
            a.index - b.index
    );

    const ordered = covered.concat(around).slice(0, Math.max(1, limit));

    return {
        target: ordered.length > 0 ? ordered[0].index : null,
        candidates: ordered,
        covering: covered.length
    };

}

/**
 * Index spatial a l'ecran : une maille par `cellSizePx`, remplie par tri de
 * comptage sur des tableaux types.
 *
 * Construire l'index coute deux parcours lineaires ; une requete coute le
 * nombre d'etoiles des mailles voisines seulement. Sans lui, chaque mouvement
 * du curseur parcourait tout le catalogue (1,86 million de sources pour DR4).
 */
export function buildScreenIndex(samples, options = {}) {

    const count = Number.isInteger(options.count)
        ? options.count
        : 0;

    const width = Number(options.width);

    const height = Number(options.height);

    const cellSizePx = Number(options.cellSizePx) > 0
        ? Number(options.cellSizePx)
        : PICK_DEFAULTS.cellSizePx;

    const radiusPx = Number(options.radiusPx) > 0
        ? Number(options.radiusPx)
        : cellSizePx;

    if (
        count <= 0 ||
        !(width > 0) ||
        !(height > 0) ||
        !samples ||
        !samples.screenX ||
        !samples.screenY
    ) {

        return {
            count: 0,
            cellSizePx,
            columns: 0,
            rows: 0,
            near: () => []
        };

    }

    const columns = Math.max(1, Math.ceil(width / cellSizePx));

    const rows = Math.max(1, Math.ceil(height / cellSizePx));

    const cells = columns * rows;

    const starts = new Int32Array(cells + 1);

    const cellOf = new Int32Array(count);

    const visible = samples.visible ?? null;

    const screenX = samples.screenX;

    const screenY = samples.screenY;

    let kept = 0;

    for (let i = 0; i < count; i++) {

        if (visible && visible[i] < 0.5) {
            cellOf[i] = -1;
            continue;
        }

        const x = screenX[i];

        const y = screenY[i];

        if (!Number.isFinite(x) || !Number.isFinite(y)) {
            cellOf[i] = -1;
            continue;
        }

        const column = Math.floor(x / cellSizePx);

        const row = Math.floor(y / cellSizePx);

        if (column < 0 || column >= columns || row < 0 || row >= rows) {
            cellOf[i] = -1;
            continue;
        }

        const cell = row * columns + column;

        cellOf[i] = cell;

        starts[cell + 1] += 1;

        kept += 1;

    }

    for (let cell = 0; cell < cells; cell++) {
        starts[cell + 1] += starts[cell];
    }

    const cursor = starts.slice(0, cells);

    const items = new Int32Array(kept);

    for (let i = 0; i < count; i++) {

        const cell = cellOf[i];

        if (cell < 0) {
            continue;
        }

        items[cursor[cell]] = i;

        cursor[cell] += 1;

    }

    /**
     * Indices des etoiles dont le centre tombe dans le carre de demi-cote
     * `radiusPx` autour de `(x, y)`. Aucune allocation par appel au-dela du
     * tableau de resultat, et aucune recherche hors des mailles voisines.
     */
    function near(x, y, radius = radiusPx) {

        if (
            !Number.isFinite(x) ||
            !Number.isFinite(y) ||
            kept === 0
        ) {
            return [];
        }

        const span = Math.max(1, Math.ceil(radius / cellSizePx));

        const firstColumn = Math.max(
            0,
            Math.floor((x - radius) / cellSizePx)
        );

        const lastColumn = Math.min(
            columns - 1,
            Math.floor((x + radius) / cellSizePx)
        );

        const firstRow = Math.max(
            0,
            Math.floor((y - radius) / cellSizePx)
        );

        const lastRow = Math.min(
            rows - 1,
            Math.floor((y + radius) / cellSizePx)
        );

        const found = [];

        if (
            lastColumn < firstColumn ||
            lastRow < firstRow ||
            lastColumn - firstColumn >= span * 2 + 1 ||
            lastRow - firstRow >= span * 2 + 1
        ) {
            return found;
        }

        for (let row = firstRow; row <= lastRow; row++) {

            for (let column = firstColumn; column <= lastColumn; column++) {

                const cell = row * columns + column;

                for (
                    let k = starts[cell];
                    k < starts[cell + 1];
                    k++
                ) {
                    found.push(items[k]);
                }

            }

        }

        return found;

    }

    return {
        count: kept,
        cellSizePx,
        columns,
        rows,
        near
    };

}

/**
 * Verdict lisible pour la liste de candidats : situe un candidat par rapport a
 * la cible, dans l'axe de la camera.
 */
export function depthRelation(candidateDepth, targetDepth, epsilonPx = 1e-6) {

    if (
        !Number.isFinite(candidateDepth) ||
        !Number.isFinite(targetDepth)
    ) {
        return "profondeur inconnue";
    }

    if (Math.abs(candidateDepth - targetDepth) <= epsilonPx) {
        return "meme profondeur";
    }

    return candidateDepth < targetDepth ? "devant" : "derriere";

}

/**
 * Distance relative d'un candidat a la camera, en unites de la scene, avec son
 * signe : negatif devant la cible, positif derriere.
 */
export function relativeDepth(candidateDepth, targetDepth) {

    if (
        !Number.isFinite(candidateDepth) ||
        !Number.isFinite(targetDepth)
    ) {
        return null;
    }

    return candidateDepth - targetDepth;

}
