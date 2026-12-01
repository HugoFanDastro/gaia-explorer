
import test from "node:test";

import assert from "node:assert/strict";

import {
    buildHRHistogram
} from "../hr_science.js";

const bounds = {

    colorMin: 0,

    colorMax: 4,

    magMin: 0,

    magMax: 20

};

const scientificData = new Float32Array([

    10, 1, 20, 1, 1,

    20, 2, 30, 1, 0,

    30, NaN, 40, 1, 0,

    40, 5, 50, 0, 0

]);

const magnitudes =
    new Float32Array([5, 10, 12, 15]);

const valid =
    new Float32Array([1, 1, 1, 1]);

function histogram(
    visible = () => true,
    magnitudeValid = valid
) {

    return buildHRHistogram(

        scientificData,

        magnitudes,

        magnitudeValid,

        visible,

        bounds,

        40,

        40

    );

}

test("Comptage exact des sources", () => {

    const result = histogram();

    assert.equal(result.eligible, 4);

    assert.equal(result.plotted, 2);

    assert.equal(result.missing, 1);

    assert.equal(result.outside, 1);

});

test("Conservation des effectifs", () => {

    const result = histogram();

    assert.equal(

        result.eligible,

        result.plotted +
        result.missing +
        result.outside

    );

});

test("Respect des filtres scientifiques", () => {

    const result = histogram(
        index => index === 0
    );

    assert.equal(result.eligible, 1);

    assert.equal(result.plotted, 1);

    assert.equal(result.missing, 0);

});

test("Magnitude indisponible", () => {

    const result = histogram(

        () => true,

        new Float32Array([0, 1, 1, 1])

    );

    assert.equal(result.missing, 2);

    assert.equal(result.plotted, 1);

});

test("Aucune source retenue", () => {

    const result = histogram(() => false);

    assert.equal(result.eligible, 0);

    assert.equal(result.plotted, 0);

    assert.equal(result.maxDensity, 0);

});

test("Conservation dans les cases", () => {

    const result = histogram();

    const sum = result.bins.reduce(
        (total, value) => total + value,
        0
    );

    assert.equal(sum, result.plotted);

});

test("Bornes inclusives", () => {

    const result = buildHRHistogram(

        new Float32Array([

            10, 0, 20, 1, 1,

            10, 4, 20, 1, 1

        ]),

        new Float32Array([0, 20]),

        new Float32Array([1, 1]),

        () => true,

        bounds,

        10,

        10

    );

    assert.equal(result.plotted, 2);

    assert.equal(result.bins[0], 1);

    assert.equal(result.bins[99], 1);

});

test("Accumulation de la densite", () => {

    const result = buildHRHistogram(

        new Float32Array([

            10, 1, 20, 1, 1,

            20, 1, 30, 1, 1

        ]),

        new Float32Array([5, 5]),

        new Float32Array([1, 1]),

        () => true,

        bounds,

        10,

        10

    );

    assert.equal(result.maxDensity, 2);

});

test("Rejet des dimensions invalides", () => {

    assert.throws(() => {

        buildHRHistogram(

            scientificData,

            magnitudes,

            valid,

            () => true,

            bounds,

            0,

            40

        );

    });

});

test("Rejet des donnees non alignees", () => {

    assert.throws(() => {

        buildHRHistogram(

            scientificData,

            new Float32Array([5]),

            valid,

            () => true,

            bounds,

            40,

            40

        );

    });

});
