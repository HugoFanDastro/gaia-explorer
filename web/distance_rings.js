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

    const canvasHeight = typeof options.height === "function"
        ? options.height
        : () => (typeof window === "undefined" ? 900 : window.innerHeight);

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

            labels.push(sprite);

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

        for (const sprite of labels) {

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
