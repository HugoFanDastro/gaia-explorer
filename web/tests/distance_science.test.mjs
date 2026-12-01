
import test from "node:test";

import assert from "node:assert/strict";

import {

    measureDistance,

    computeTravelTime,

    PC_KM,

    PC_AU,

    LIGHT_SPEED_KM_S,

    YEAR_SECONDS

} from "../distance_science.js";


const origin = {

    x: 0,

    y: 0,

    z: 0

};


function near(actual, expected, tolerance = 1e-9) {

    assert.ok(

        Math.abs(actual - expected) <= tolerance,

        `${actual} != ${expected}`

    );

}


test("Distance nulle", () => {

    const result = measureDistance(
        origin,
        origin
    );

    assert.equal(result.pc, 0);

    assert.equal(result.km, 0);

});


test("Distance sur un axe", () => {

    const result = measureDistance(

        origin,

        { x: 3, y: 0, z: 0 }

    );

    near(result.pc, 3);

});


test("Distance euclidienne tridimensionnelle", () => {

    const result = measureDistance(

        origin,

        { x: 2, y: 3, z: 6 }

    );

    near(result.pc, 7);

});


test("Symetrie de la distance", () => {

    const a = { x: 2, y: -3, z: 7 };

    const b = { x: -5, y: 8, z: 4 };

    near(

        measureDistance(a, b).pc,

        measureDistance(b, a).pc

    );

});


test("Calcul du milieu", () => {

    const result = measureDistance(

        { x: 1, y: 2, z: 3 },

        { x: 3, y: 6, z: 9 }

    );

    assert.deepEqual(

        result.midpoint,

        { x: 2, y: 4, z: 6 }

    );

});


test("Conversion parsec vers kilometres", () => {

    const result = measureDistance(

        origin,

        { x: 1, y: 0, z: 0 }

    );

    near(result.km, PC_KM);

    near(result.km, 3.08567758149e13, 100);

});


test("Conversion parsec vers UA", () => {

    const result = measureDistance(

        origin,

        { x: 1, y: 0, z: 0 }

    );

    near(result.au, PC_AU);

    near(result.au, 206264.806247, 0.00001);

});


test("Conversion parsec vers annee-lumiere", () => {

    const result = measureDistance(

        origin,

        { x: 1, y: 0, z: 0 }

    );

    near(result.ly, 3.261563777, 0.000001);

});


test("Temps de trajet de la lumiere", () => {

    const result = measureDistance(

        origin,

        { x: 1, y: 0, z: 0 }

    );

    near(

        result.lightTravelSeconds,

        result.km / LIGHT_SPEED_KM_S

    );

});


test("Temps de voyage a vitesse constante", () => {

    const result = computeTravelTime(1000, 10);

    near(result.seconds, 100);

});


test("Voyage sur une annee-lumiere a 10% de c", () => {

    const distance =

        LIGHT_SPEED_KM_S * YEAR_SECONDS;

    const result = computeTravelTime(

        distance,

        LIGHT_SPEED_KM_S * 0.1

    );

    near(result.years, 10);

});


test("Rejet des vitesses invalides", () => {

    for (const speed of [

        0,

        -1,

        NaN,

        Infinity,

        LIGHT_SPEED_KM_S * 2

    ]) {

        assert.throws(() => {

            computeTravelTime(1000, speed);

        });

    }

});


test("Rejet des distances invalides", () => {

    for (const distance of [-1, NaN, Infinity]) {

        assert.throws(() => {

            computeTravelTime(distance, 10);

        });

    }

});


test("Rejet des positions invalides", () => {

    assert.throws(() => {

        measureDistance(

            origin,

            { x: NaN, y: 0, z: 0 }

        );

    });

});
