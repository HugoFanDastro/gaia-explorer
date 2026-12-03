import * as THREE from "three";

/**
 * Reperes de distance (anneaux esthetiques).
 *
 * Geometrie : des cercles exacts, centres sur le Soleil a l'origine du
 * repere du catalogue, dans son plan XZ. Aucune rotation avec la camera,
 * aucun ecart entre le repere dessine et le repere reel des positions :
 * un anneau de rayon 10 pc passe par toute source a 10 pc du Soleil dans
 * ce plan. Ils ne representent aucune donnee scientifique.
 */

const RADII_PC = [10, 25, 50, 100];

const SEGMENTS = 128;

function createLabelTexture(text) {

    const canvas = document.createElement("canvas");

    const ratio = Math.min(window.devicePixelRatio || 1, 2);

    canvas.width = 160 * ratio;
    canvas.height = 40 * ratio;

    const context = canvas.getContext("2d");

    if (!context) {
        return null;
    }

    context.scale(ratio, ratio);

    context.font = "500 16px ui-monospace, Menlo, Consolas, monospace";

    context.fillStyle = "rgba(154, 166, 188, 0.92)";

    context.textAlign = "center";
    context.textBaseline = "middle";

    context.fillText(text, 80, 20);

    const texture = new THREE.CanvasTexture(canvas);

    texture.colorSpace = THREE.SRGBColorSpace;

    return texture;

}

export function setupDistanceRings(scene) {

    const group = new THREE.Group();

    group.name = "distance-rings";

    const disposables = [];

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

            color: 0x223049,
            transparent: true,
            opacity: radius >= 100 ? 0.45 : 0.62,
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
                opacity: 0.75

            });

            const sprite = new THREE.Sprite(spriteMaterial);

            const diagonal = radius * Math.SQRT1_2;

            sprite.position.set(diagonal, 0, diagonal);

            const scale = Math.max(radius * 0.06, 3.2);

            sprite.scale.set(scale * 2.4, scale * 0.6, 1);

            sprite.renderOrder = 2;

            group.add(sprite);

            disposables.push(texture, spriteMaterial);

        }

    }

    scene.add(group);

    return {

        setVisible(visible) {

            group.visible = Boolean(visible);

        },

        isVisible: () => group.visible,

        dispose() {

            scene.remove(group);

            for (const item of disposables) {
                item.dispose();
            }

        }

    };

}
