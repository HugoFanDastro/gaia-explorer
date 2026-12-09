
import test from "node:test";

import assert from "node:assert/strict";

import {

    validateEpoch,

    isMotionActive,

    propagatePosition,

    advanceEpoch

} from "../time_science.js";

import {

    decodeKinematicData

} from "../kinematic_data.js";


const position = {

    x: 10,

    y: 2,

    z: -3

};


const velocity = {

    x: 0.001,

    y: -0.002,

    z: 0.003

};


test("Epoque de reference", () => {

    assert.deepEqual(

        propagatePosition(
            position, velocity, 2, 0
        ),

        position

    );

});


test("Propagation future", () => {

    assert.deepEqual(

        propagatePosition(
            position, velocity, 2, 1000
        ),

        { x: 11, y: 0, z: 0 }

    );

});


test("Propagation passee", () => {

    assert.deepEqual(

        propagatePosition(
            position, velocity, 2, -1000
        ),

        { x: 9, y: 4, z: -6 }

    );

});


test("Cinématique partielle inactive par defaut", () => {

    assert.deepEqual(

        propagatePosition(
            position, velocity, 1, 1000
        ),

        position

    );

});


test("Cinématique partielle active sur demande", () => {

    assert.deepEqual(

        propagatePosition(
            position, velocity, 1, 1000, true
        ),

        { x: 11, y: 0, z: 0 }

    );

});


test("Cinématique indisponible toujours inactive", () => {

    assert.equal(
        isMotionActive(0, true),
        false
    );

    assert.deepEqual(

        propagatePosition(
            position, velocity, 0, 1000, true
        ),

        position

    );

});


test("Rejet des epoques invalides", () => {

    for (const epoch of [
        -100001, 100001, NaN, Infinity
    ]) {

        assert.throws(
            () => validateEpoch(epoch)
        );

    }

});


test("Lecture temporelle vers le futur", () => {

    assert.equal(

        advanceEpoch(0, 0.5, 2000, 1),

        1000

    );

});


test("Lecture temporelle vers le passe", () => {

    assert.equal(

        advanceEpoch(0, 0.5, 2000, -1),

        -1000

    );

});


test("Arret aux limites temporelles", () => {

    assert.equal(

        advanceEpoch(99000, 2, 1000, 1),

        100000

    );

    assert.equal(

        advanceEpoch(-99000, 2, 1000, -1),

        -100000

    );

});


test("Rejet des parametres temporels invalides", () => {

    assert.throws(
        () => advanceEpoch(0, -1, 1000, 1)
    );

    assert.throws(
        () => advanceEpoch(0, 1, -1000, 1)
    );

    assert.throws(
        () => advanceEpoch(0, 1, 1000, 0)
    );

});


function makeBuffer(values) {

    const buffer =
        new ArrayBuffer(values.length * 4);

    const view = new DataView(buffer);

    values.forEach((value, i) => {

        view.setFloat32(i * 4, value, true);

    });

    return buffer;

}


test("Decodage des donnees cinematiques", () => {

    const buffer = makeBuffer([

        0.125, -0.25, 0.5, 2,

        0.25, 0, -0.125, 1,

        0, 0, 0, 0

    ]);

    const result =
        decodeKinematicData(buffer, 3);

    assert.deepEqual(

        Array.from(result.velocities),

        [
            0.125, -0.25, 0.5,
            0.25, 0, -0.125,
            0, 0, 0
        ]

    );

    assert.deepEqual(

        Array.from(result.statuses),

        [2, 1, 0]

    );

    assert.deepEqual(

        result.counts,

        {
            complete: 1,
            partial: 1,
            unavailable: 1
        }

    );

});


test("Rejet des tailles binaires incorrectes", () => {

    assert.throws(

        () => decodeKinematicData(
            new ArrayBuffer(12),
            1
        )

    );

});


test("Rejet des statuts inconnus", () => {

    assert.throws(

        () => decodeKinematicData(

            makeBuffer([0, 0, 0, 3]),

            1

        )

    );

});


test("Rejet des vitesses non finies", () => {

    assert.throws(

        () => decodeKinematicData(

            makeBuffer([NaN, 0, 0, 2]),

            1

        )

    );

});


test("Rejet des vitesses indisponibles non nulles", () => {

    assert.throws(

        () => decodeKinematicData(

            makeBuffer([1, 0, 0, 0]),

            1

        )

    );

});


/* Propagation analytique, cote client.

   14 mas/an a 30 pc = 14e-3 arcsec/an * 30 pc = 2,0362e-6 pc/an,
   soit 0,002036 pc en 1 000 ans. 2 pc est le deplacement en un million
   d'annees : c'est l'erreur de facteur 1 000 que ce test verrouille. */

const ANALYTIC_VELOCITY = {

    x: 0,

    y: 2.0362e-6,

    z: 0

};

const ANALYTIC_POSITION = {

    x: 30,

    y: 0,

    z: 0

};


test("Propagation client : 0,002036 pc en 1 000 ans", () => {

    const end = propagatePosition(

        ANALYTIC_POSITION,

        ANALYTIC_VELOCITY,

        1,

        1000,

        true

    );

    assert.ok(Math.abs(end.y - 0.002036) < 1e-6);
    assert.ok(end.y < 0.01);
    assert.equal(end.x, 30);

});


test("Propagation client : source partielle fixe sans l'option", () => {

    const end = propagatePosition(

        ANALYTIC_POSITION,

        ANALYTIC_VELOCITY,

        1,

        1000,

        false

    );

    assert.deepEqual(end, ANALYTIC_POSITION);

});


test("Propagation client : 0,20362 pc sur l'horizon complet", () => {

    const end = propagatePosition(

        ANALYTIC_POSITION,

        ANALYTIC_VELOCITY,

        1,

        100000,

        true

    );

    assert.ok(Math.abs(end.y - 0.20362) < 1e-4);

});
