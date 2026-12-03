import * as THREE from "three";

/**
 * Projection monde -> ecran pour les calques HTML superposes au canvas.
 *
 * `Vector3.project()` utilise `camera.matrixWorldInverse`, que Three.js ne
 * recalcule que dans `renderer.render()`. Une annotation mise a jour avant le
 * rendu projetait donc avec la camera de l'image precedente : pendant une
 * rotation amortie, le reticule restait en arriere d'une image (DA-R07).
 *
 * Ce module rafraichit explicitement les matrices de la camera avant de
 * projeter, ce qui garantit que l'annotation et le rendu partagent la meme
 * camera. Il ne modifie rien d'autre et reste sans DOM pour etre testable.
 */

export function createScreenProjector(camera) {

    if (!camera || typeof camera.updateMatrixWorld !== "function") {
        throw new TypeError("Camera invalide.");
    }

    const projected = new THREE.Vector3();

    /**
     * @param {THREE.Vector3} position position monde (deja propagee a l'epoque)
     * @param {number} width largeur CSS du canvas, en pixels
     * @param {number} height hauteur CSS du canvas, en pixels
     */
    function project(position, width, height) {

        if (!position) {
            return { visible: false, x: 0, y: 0, ndcX: 0, ndcY: 0 };
        }

        if (
            !Number.isFinite(width) ||
            !Number.isFinite(height) ||
            width <= 0 ||
            height <= 0
        ) {
            return { visible: false, x: 0, y: 0, ndcX: 0, ndcY: 0 };
        }

        camera.updateMatrixWorld();

        projected.copy(position).project(camera);

        return {
            visible: projected.z >= -1 && projected.z <= 1,
            x: (projected.x + 1) * width / 2,
            y: (1 - projected.y) * height / 2,
            ndcX: projected.x,
            ndcY: projected.y
        };

    }

    return { project };

}
