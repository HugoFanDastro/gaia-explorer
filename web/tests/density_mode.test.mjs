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

/* ===== DR4-08 : surface reelle et densite localisee ===== */

import {
    cellAreaDeg2,
    angularDensity,
    densityGridFor,
    setCurrentDensity,
    currentDensityAt
} from "../density_mode.js";

test("Surface : une cellule de 1° vaut 1 deg² à l'équateur", () => {

    // La sphere n'est pas plate : une bande de 1° a l'equateur vaut
    // 0,99999 deg², pas exactement 1.
    assert.ok(Math.abs(cellAreaDeg2(1, -0.5, 0.5) - 1) < 1e-4);

    // A 60°, la surface est divisée par deux.
    const mid = cellAreaDeg2(1, 59.5, 60.5);

    assert.ok(Math.abs(mid - 0.5) < 0.01);

});

test("Surface : une cellule polaire est bien plus petite que 1 deg²", () => {

    const pole = cellAreaDeg2(1, 89, 90);

    assert.ok(pole > 0);
    assert.ok(pole < 0.02);

    // Le pole et l'equateur ne peuvent pas partager la meme surface.
    assert.ok(pole < cellAreaDeg2(1, -0.5, 0.5) / 50);

});

test("Densite angulaire : la densité divise par la surface réelle", () => {

    // Une source près de l'équateur, une près du pôle : même comptage dans
    // chaque cellule, mais la cellule polaire est plus petite, donc plus dense.
    const data = positions([
        [10, 0, 0.05],
        [0.1, 0.1, 10]
    ]);

    const grid = angularDensity(data, 2, 1.0);

    assert.equal(grid.mode, "angular");
    assert.ok(grid.values[0] > 0);
    assert.ok(grid.values[1] > grid.values[0]);

});

test("Densite : la grille complète publie unité, bornes et résolution", () => {

    const data = positions([[10, 0, 0], [11, 0, 0], [0, 10, 0]]);

    const grid = densityGridFor("angular", data, 3);

    assert.equal(grid.unit, "sources par degré carré");
    assert.equal(grid.cellDeg, 1);
    assert.ok(grid.maximum > 0);
    assert.ok(grid.maximum >= grid.minimum);
    assert.ok(grid.cells >= 2);
    assert.match(grid.area, /RA\/Dec/);

});

test("Densité locale : lue seulement quand un mode est actif", () => {

    assert.equal(currentDensityAt(0), null);

    const data = positions([[10, 0, 0]]);
    const grid = densityGridFor("angular", data, 1);

    setCurrentDensity(grid, 1);

    const local = currentDensityAt(0);

    assert.equal(local.mode, "angular");
    assert.ok(local.value > 0);
    assert.equal(local.population, 1);
    assert.equal(currentDensityAt(5), null);

    setCurrentDensity(null);

    assert.equal(currentDensityAt(0), null);

});
