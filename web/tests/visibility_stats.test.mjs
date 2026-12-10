import test from "node:test";
import assert from "node:assert/strict";

import {
    renderedCountFromSun,
    sunApparentMagnitude
} from "../visibility_stats.js";

test("la loi de Pogson donne la magnitude apparente vue du Soleil", () => {

    assert.equal(sunApparentMagnitude(0, 10), 0);
    assert.equal(sunApparentMagnitude(0, 100), 5);
    assert.equal(sunApparentMagnitude(4, 10), 4);
    assert.ok(Math.abs(sunApparentMagnitude(0, 1) + 5) < 1e-12);

});

test("une distance nulle ou non finie ne produit pas de magnitude", () => {

    assert.ok(Number.isNaN(sunApparentMagnitude(0, 0)));
    assert.ok(Number.isNaN(sunApparentMagnitude(0, -1)));
    assert.ok(Number.isNaN(sunApparentMagnitude(0, NaN)));
    assert.ok(Number.isNaN(sunApparentMagnitude(NaN, 10)));

});

test("seules les sources retenues et assez brillantes sont dessinees", () => {

    // Flux scientifique : cinq valeurs par source, la distance est la
    // premiere. Magnitudes apparentes depuis le Soleil : 0, 25, 0 et 5.
    const magnitudes = new Float32Array([0, 25, 0, 0]);
    const magnitudeValid = new Float32Array([1, 1, 1, 1]);
    const distances = new Float32Array([
        10, 0, 0, 0, 0,
        10, 0, 0, 0, 0,
        10, 0, 0, 0, 0,
        100, 0, 0, 0, 0
    ]);
    const visibility = new Float32Array([1, 1, 0, 1]);

    // Limite large : trois sources retenues, la quatrieme est masquee.
    assert.equal(
        renderedCountFromSun({
            magnitudes,
            magnitudeValid,
            distances,
            visibility,
            limit: 30,
            count: 4,
            stride: 5
        }),
        3
    );

    // Limite 21 : la source de magnitude apparente 25 disparait, les deux
    // autres (m = 0 et m = 5) restent dessinees.
    assert.equal(
        renderedCountFromSun({
            magnitudes,
            magnitudeValid,
            distances,
            visibility,
            limit: 21,
            count: 4,
            stride: 5
        }),
        2
    );

});

test("une source sans magnitude publiee est dessinee, comme dans le shader", () => {

    const magnitudes = new Float32Array([0, 0]);
    const magnitudeValid = new Float32Array([0, 1]);

    // Deux sources : la premiere n'a pas de magnitude, la seconde a 1000 pc
    // depasse la limite de 6.
    const distances = new Float32Array([
        10, 0, 0, 0, 0,
        1000, 0, 0, 0, 0
    ]);

    const visibility = new Float32Array([1, 1]);

    assert.equal(
        renderedCountFromSun({
            magnitudes,
            magnitudeValid,
            distances,
            visibility,
            limit: 6,
            count: 2,
            stride: 5
        }),
        1
    );

});

test("une limite nulle ne dessine rien et ne boucle pas dans le vide", () => {

    const empty = new Float32Array(0);

    assert.equal(
        renderedCountFromSun({
            magnitudes: empty,
            magnitudeValid: empty,
            distances: empty,
            visibility: empty,
            limit: 0,
            count: 0
        }),
        0
    );

});
