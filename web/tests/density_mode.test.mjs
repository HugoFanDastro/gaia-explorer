/**
 * Mode densite (DR4-07) : deux mesures distinctes, jamais confondues.
 *
 * Les tests portent sur les fonctions pures : aucune position n'est modifiee,
 * les classes sont bornees, et une source hors grille n'est jamais comptee
 * comme une source dense.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
    DENSITY_MODES,
    angularDensityClasses,
    densityClasses,
    densityClassesFor,
    volumetricDensityClasses
} from "../density_mode.js";

function positions(list) {

    const array = new Float32Array(list.length * 3);

    list.forEach((point, index) => {
        array[index * 3] = point[0];
        array[index * 3 + 1] = point[1];
        array[index * 3 + 2] = point[2];
    });

    return array;
}

test("Densite : trois modes declares", () => {

    assert.deepEqual([...DENSITY_MODES], ["off", "angular", "volumetric"]);

});

test("Densite : classes bornees et monotones", () => {

    const classes = densityClasses(new Int32Array([0, 1, 10, 100, 1000]));

    assert.equal(classes[0], 0);
    assert.ok(classes[1] >= 1);
    assert.ok(classes[2] > classes[1]);
    assert.ok(classes[3] > classes[2]);
    assert.equal(classes[4], 255);

});

test("Densite : un tableau vide ne produit aucune classe", () => {

    const classes = densityClasses(new Int32Array(0));

    assert.equal(classes.length, 0);

});

test("Densite angulaire : deux sources dans la meme cellule partagent la classe", () => {

    // Deux points dans la meme direction, un troisieme a l'oppose.
    const data = positions([
        [10, 0, 0],
        [12, 0, 0],
        [-10, 0, 0]
    ]);

    const classes = angularDensityClasses(data, 3, 1.0);

    assert.equal(classes[0], classes[1]);
    assert.ok(classes[0] > classes[2]);

});

test("Densite angulaire : une position nulle n'est jamais comptee", () => {

    const data = positions([
        [0, 0, 0],
        [10, 0, 0]
    ]);

    const classes = angularDensityClasses(data, 2, 1.0);

    assert.equal(classes[0], 0);

});

test("Densite volumique : une source hors rayon n'est jamais comptee", () => {

    const data = positions([
        [10, 0, 0],
        [500, 0, 0]
    ]);

    const classes = volumetricDensityClasses(data, 2, 5.0, 100.0);

    assert.ok(classes[0] > 0);
    assert.equal(classes[1], 0);

});

test("Densite volumique : deux sources dans le meme voxel partagent la classe", () => {

    const data = positions([
        [10, 0, 0],
        [11, 0, 0],
        [80, 0, 0]
    ]);

    const classes = volumetricDensityClasses(data, 3, 5.0, 100.0);

    assert.equal(classes[0], classes[1]);
    assert.ok(classes[0] > classes[2]);

});

test("Densite : le mode desactive ne calcule rien", () => {

    const data = positions([[10, 0, 0]]);

    assert.equal(densityClassesFor("off", data, 1), null);

});

test("Densite : des positions invalides sont refusees", () => {

    assert.throws(
        () => angularDensityClasses(new Float32Array(2), 1, 1.0),
        /Positions invalides/
    );

    assert.throws(
        () => volumetricDensityClasses(new Float32Array(2), 1, 5.0, 100.0),
        /Positions invalides/
    );

});
