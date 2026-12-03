import test from "node:test";
import assert from "node:assert/strict";

import * as THREE from "three";

import { createScreenProjector } from "../star_projection.js";

/**
 * DA-R07 : l'annotation HTML doit projeter avec la camera de l'image en
 * cours. Three.js ne rafraichit `matrixWorldInverse` que dans `render()`,
 * donc une projection faite avant le rendu utilisait la camera precedente.
 */

function makeCamera() {

    const camera = new THREE.PerspectiveCamera(
        60,
        800 / 600,
        0.01,
        2000
    );

    camera.position.set(0, 0, 10);
    camera.lookAt(0, 0, 0);
    camera.updateMatrixWorld();

    return camera;

}

test("Annotation : la projection utilise la camera courante, pas la precedente", () => {

    const camera = makeCamera();
    const projector = createScreenProjector(camera);

    // Point hors du centre vise : sa projection depend de la position exacte
    // de la camera, contrairement a la cible du lookAt.
    const star = new THREE.Vector3(3, 0, 0);

    const before = projector.project(star, 800, 600);

    assert.ok(before.x > 450, "une etoile a droite doit sortir a droite");
    assert.equal(Math.round(before.y), 300);

    // La camera bouge sans passer par render() : c'est exactement ce qui se
    // produit entre deux images. Avec la matrice precedente, x resterait
    // identique et le reticule serait en retard d'une image.
    // Translation laterale sans rotation : l'orientation reste identique, si
    // bien que le deplacement a l'ecran est non ambigu.
    camera.position.set(2, 0, 10);

    const after = projector.project(star, 800, 600);

    assert.ok(
        after.x < before.x - 50,
        "l'etoile doit se deplacer vers la gauche quand la camera va a droite"
    );

    assert.equal(Math.round(after.y), 300);

});

test("Annotation : deux appels successifs sans mouvement sont stables", () => {

    const camera = makeCamera();
    const projector = createScreenProjector(camera);
    const point = new THREE.Vector3(2, 1, 0);

    const first = projector.project(point, 1024, 768);
    const second = projector.project(point, 1024, 768);

    assert.deepEqual(first, second);
    assert.ok(first.visible);

});

test("Annotation : une etoile derriere la camera est signalee invisible", () => {

    const camera = makeCamera();
    const projector = createScreenProjector(camera);

    const behind = projector.project(
        new THREE.Vector3(0, 0, 20),
        800,
        600
    );

    assert.equal(behind.visible, false);

});

test("Annotation : les coordonnees suivent la taille reelle du canvas", () => {

    const camera = makeCamera();
    const projector = createScreenProjector(camera);
    const point = new THREE.Vector3(0, 0, 0);

    const small = projector.project(point, 400, 300);
    const large = projector.project(point, 1600, 1200);

    assert.equal(Math.round(small.x), 200);
    assert.equal(Math.round(small.y), 150);
    assert.equal(Math.round(large.x), 800);
    assert.equal(Math.round(large.y), 600);

});

test("Annotation : dimensions invalides et position absente sont refusees", () => {

    const camera = makeCamera();
    const projector = createScreenProjector(camera);

    assert.equal(projector.project(null, 800, 600).visible, false);
    assert.equal(
        projector.project(new THREE.Vector3(), 0, 600).visible,
        false
    );
    assert.equal(
        projector.project(new THREE.Vector3(), 800, Number.NaN).visible,
        false
    );

});

test("Annotation : la projection reste juste apres un changement de focale", () => {

    const camera = makeCamera();
    const projector = createScreenProjector(camera);

    const near = projector.project(new THREE.Vector3(1, 0, 0), 800, 600);

    camera.fov = 30;
    camera.updateProjectionMatrix();

    const narrow = projector.project(new THREE.Vector3(1, 0, 0), 800, 600);

    assert.ok(
        Math.abs(narrow.x - 400) > Math.abs(near.x - 400),
        "un champ plus etroit doit eloigner le point du centre"
    );

});
