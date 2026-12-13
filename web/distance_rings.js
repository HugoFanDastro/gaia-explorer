import * as THREE from "three";

import { worldUnitsPerCssPixel } from "./scene_scale.js";

/**
 * Reperes de distance (anneaux esthetiques).
 *
 * Geometrie : des cercles exacts, centres sur le Soleil a l'origine du
 * repere du catalogue, dans son plan XZ. Aucune rotation avec la camera,
 * aucun ecart entre le repere dessine et le repere reel des positions :
 * un anneau de rayon 10 pc passe par toute source a 10 pc du Soleil dans
 * ce plan. Ils ne representent aucune donnee scientifique.
 *
 * DR4-09 : trois defauts de lisibilite corriges.
 *
 * 1. Contraste. Les traits etaient a 0,45–0,62 d'opacite sur un fond tres
 *    sombre, et les etiquettes a 0,75 : dans un champ dense, les etoiles
 *    prenaient le dessus. Les traits passent a 0,78–0,9 et les etiquettes a
 *    0,95, avec un liseré sombre qui les detache des etoiles.
 * 2. Taille des etiquettes. Le sprite etait dimensionne en unites monde
 *    (rayon x 0,06) : il devenait minuscule en vue large et enorme de pres.
 *    Sa taille est desormais recalculee a chaque image en pixels CSS, donc
 *    elle ne change plus avec la camera.
 * 3. Superposition. Les etiquettes ne passent plus le test de profondeur :
 *    une etoile devant l'anneau ne peut plus effacer le texte.
 */

const RADII_PC = [10, 25, 50, 100];

const SEGMENTS = 128;

/** Taille visee d'une etiquette, en pixels CSS. */
const LABEL_WIDTH_PX = 58;

const LABEL_HEIGHT_PX = 20;

/** Couleur des traits, choisie pour rester lisible sur le fond de nuit. */
const RING_COLOR = 0x4d6b9c;

/** Angle prefere d'une etiquette sur son cercle, en radians (45 degres). */
export const LABEL_PREFERRED_ANGLE = Math.PI / 4;

/** Pas de recherche d'un emplacement libre, en radians (15 degres). */
export const LABEL_ANGLE_STEP = Math.PI / 12;

/** Marge autour des panneaux de l'interface, en pixels CSS. */
export const LABEL_PANEL_MARGIN = 6;

/**
 * Penalite d'un point d'etiquette : 0 s'il est libre, sinon la surface
 * recouverte par les panneaux (et une penalite forte hors de la fenetre).
 *
 * Le point reste sur son cercle : deplacer l'etiquette le long du repere ne
 * rompt pas son association avec le repere spatial, contrairement a un
 * deplacement arbitraire dans l'ecran.
 */
export function labelPenalty(point, blocked, view = {}) {

    if (!point || !Number.isFinite(point.x) || !Number.isFinite(point.y)) {
        return Number.POSITIVE_INFINITY;
    }

    const width = Number(view.width);
    const height = Number(view.height);

    let penalty = 0;

    if (Number.isFinite(width) && Number.isFinite(height)) {

        const margin = 8;

        if (
            point.x < margin ||
            point.x > width - margin ||
            point.y < margin ||
            point.y > height - margin
        ) {
            penalty += 1e6;
        }

    }

    if (!Array.isArray(blocked)) {
        return penalty;
    }

    for (const rect of blocked) {

        if (!rect) {
            continue;
        }

        const left = rect.left - LABEL_PANEL_MARGIN;
        const right = rect.right + LABEL_PANEL_MARGIN;
        const top = rect.top - LABEL_PANEL_MARGIN;
        const bottom = rect.bottom + LABEL_PANEL_MARGIN;

        const overlapX = Math.min(right, point.x + 30) - Math.max(left, point.x - 30);
        const overlapY = Math.min(bottom, point.y + 10) - Math.max(top, point.y - 10);

        if (overlapX > 0 && overlapY > 0) {
            penalty += overlapX * overlapY;
        }

    }

    return penalty;

}

/**
 * Angle retenu pour une etiquette : celui qui la place hors des panneaux,
 * au plus pres de l'angle prefere.
 *
 * `project(angle)` rend les coordonnees ecran du point du cercle a cet angle,
 * ou `null` si le point est derriere la camera.
 */
export function chooseLabelAngle(project, blocked, view = {}) {

    const steps = Math.round(2 * Math.PI / LABEL_ANGLE_STEP);

    let best = null;
    let bestPenalty = Number.POSITIVE_INFINITY;

    for (let offset = 0; offset <= steps / 2; offset++) {

        const candidates = offset === 0
            ? [0]
            : [-offset * LABEL_ANGLE_STEP, offset * LABEL_ANGLE_STEP];

        for (const delta of candidates) {

            const angle = LABEL_PREFERRED_ANGLE + delta;
            const point = project(angle);

            if (!point) {
                continue;
            }

            const penalty = labelPenalty(point, blocked, view);

            if (penalty < bestPenalty) {
                bestPenalty = penalty;
                best = angle;
            }

            if (bestPenalty === 0) {
                return best;
            }

        }

    }

    return best ?? LABEL_PREFERRED_ANGLE;

}

function createLabelTexture(text) {

    const canvas = document.createElement("canvas");

    const ratio = Math.min(window.devicePixelRatio || 1, 2);

    canvas.width = LABEL_WIDTH_PX * 2 * ratio;
    canvas.height = LABEL_HEIGHT_PX * 2 * ratio;

    const context = canvas.getContext("2d");

    if (!context) {
        return null;
    }

    context.scale(ratio, ratio);

    const width = LABEL_WIDTH_PX * 2;

    const height = LABEL_HEIGHT_PX * 2;

    context.font = "600 15px ui-monospace, Menlo, Consolas, monospace";

    context.textAlign = "center";
    context.textBaseline = "middle";

    // Liseré sombre : le texte reste lisible meme pose sur un champ dense.
    context.lineWidth = 4;
    context.strokeStyle = "rgba(5, 7, 13, 0.92)";
    context.strokeText(text, width / 2, height / 2);

    context.fillStyle = "rgba(214, 226, 245, 0.98)";
    context.fillText(text, width / 2, height / 2);

    const texture = new THREE.CanvasTexture(canvas);

    texture.colorSpace = THREE.SRGBColorSpace;

    return texture;

}

export function setupDistanceRings(scene, options = {}) {

    const group = new THREE.Group();

    group.name = "distance-rings";

    const disposables = [];

    const labels = [];

    const scratch = new THREE.Vector3();

    const canvasHeight = typeof options.height === "function"
        ? options.height
        : () => (typeof window === "undefined" ? 900 : window.innerHeight);

    const canvasWidth = typeof options.width === "function"
        ? options.width
        : () => (typeof window === "undefined" ? 1440 : window.innerWidth);

    // Panneaux qui peuvent masquer une etiquette (DR4-09-B).
    const blockedAreas = typeof options.blockedAreas === "function"
        ? options.blockedAreas
        : () => [];

    for (const radius of RADII_PC) {

        const points = new Float32Array(SEGMENTS * 3);

        for (let i = 0; i < SEGMENTS; i++) {

            const angle = i / SEGMENTS * Math.PI * 2;

            points[i * 3] = radius * Math.cos(angle);
            points[i * 3 + 1] = 0;
            points[i * 3 + 2] = radius * Math.sin(angle);

        }

        const geometry = new THREE.BufferGeometry();

        geometry.setAttribute(
            "position",
            new THREE.BufferAttribute(points, 3)
        );

        const material = new THREE.LineBasicMaterial({

            color: RING_COLOR,
            transparent: true,
            opacity: radius >= 100 ? 0.78 : 0.9,
            depthWrite: false,
            depthTest: true
        });

        const ring = new THREE.LineLoop(geometry, material);

        ring.renderOrder = 1;

        group.add(ring);

        disposables.push(geometry, material);

        const texture = createLabelTexture(radius + " pc");

        if (texture) {

            const spriteMaterial = new THREE.SpriteMaterial({

                map: texture,
                transparent: true,
                depthWrite: false,
                // Toujours dessine : le texte ne s'efface plus derriere une
                // etoile de premier plan.
                depthTest: false,
                opacity: 0.95

            });

            const sprite = new THREE.Sprite(spriteMaterial);

            const diagonal = radius * Math.SQRT1_2;

            sprite.position.set(diagonal, 0, diagonal);

            sprite.renderOrder = 5;

            group.add(sprite);

            labels.push({ sprite, radius });

            disposables.push(texture, spriteMaterial);

        }

    }

    scene.add(group);

    /**
     * Taille des etiquettes, en pixels CSS constants, pour la camera
     * courante. Un seul calcul par etiquette et par image.
     */
    function update(camera) {

        if (!camera || labels.length === 0 || !group.visible) {
            return;
        }

        const height = Math.max(1, canvasHeight());

        const width = Math.max(1, canvasWidth());

        const blocked = blockedAreas();

        const view = { width, height };

        for (const entry of labels) {

            const sprite = entry.sprite;

            const distance = camera.position.distanceTo(sprite.position);

            const worldPerPixel = worldUnitsPerCssPixel(
                camera,
                distance,
                height
            );

            if (!(worldPerPixel > 0)) {
                continue;
            }

            sprite.scale.set(
                LABEL_WIDTH_PX * 2 * worldPerPixel,
                LABEL_HEIGHT_PX * 2 * worldPerPixel,
                1
            );

            // Emplacement : le long du cercle, jamais hors de sa portee. Un
            // repere dont l'etiquette tombe sous le panneau temporel change
            // d'angle, il ne change pas de cercle.
            const angle = chooseLabelAngle(
                candidate => {

                    scratch.set(
                        entry.radius * Math.cos(candidate),
                        0,
                        entry.radius * Math.sin(candidate)
                    );

                    scratch.project(camera);

                    if (!(scratch.z <= 1)) {
                        return null;
                    }

                    return {
                        x: (scratch.x + 1) * 0.5 * width,
                        y: (1 - scratch.y) * 0.5 * height
                    };

                },
                blocked,
                view
            );

            sprite.position.set(
                entry.radius * Math.cos(angle),
                0,
                entry.radius * Math.sin(angle)
            );

        }

    }

    return {

        setVisible(visible) {

            group.visible = Boolean(visible);

        },

        isVisible: () => group.visible,

        update,

        dispose() {
            scene.remove(group);
            for (const item of disposables) {
                item.dispose();
            }
        }

    };

}
