import test from "node:test";

import assert from "node:assert/strict";

import {
    EPOCH_TOLERANCE_YEARS,
    FOV_TOLERANCE_DEG,
    POSITION_TOLERANCE_PC,
    QUATERNION_TOLERANCE,
    VIEW_STATE_KEY,
    VIEW_STATE_VERSION,
    absoluteEpochYear,
    captureViewState,
    clearViewState,
    epochDeltaFor,
    parseViewState,
    readViewState,
    restoreViewState,
    writeViewState
} from "../view_state.js";

function sampleState(overrides = {}) {

    return {
        position: [182.83, 121.88, 182.83],
        quaternion: [0, 0.3826834, 0, 0.9238795],
        target: [12.5, -3.25, 47.75],
        fov: 60,
        mode: "orbit",
        speed: 50000,
        flightSpeed: 1.5,
        epochYear: 2017.5,
        playing: false,
        direction: 1,
        includePartial: false,
        release: "DR4",
        profile: "strict",
        ...overrides
    };

}

function memoryStorage() {

    const map = new Map();

    return {
        getItem: key => (map.has(key) ? map.get(key) : null),
        setItem: (key, value) => map.set(key, String(value)),
        removeItem: key => map.delete(key),
        get size() {
            return map.size;
        }
    };

}

test("capture : un etat complet est accepte et type", () => {

    const state = captureViewState(sampleState());

    assert.equal(state.version, VIEW_STATE_VERSION);
    assert.deepEqual(state.position, [182.83, 121.88, 182.83]);
    assert.equal(state.mode, "orbit");
    assert.equal(state.epochYear, 2017.5);

});

test("capture : un champ non fini ou un quaternion nul refuse l'etat", () => {

    assert.equal(
        captureViewState(sampleState({ position: [182.83, Number.NaN, 1] })),
        null
    );

    assert.equal(
        captureViewState(sampleState({ quaternion: [0, 0, 0, 0] })),
        null
    );

    assert.equal(captureViewState(sampleState({ fov: 200 })), null);
    assert.equal(captureViewState(sampleState({ epochYear: 0 })), null);
    assert.equal(captureViewState(sampleState({ position: [1, 2] })), null);

});

test("aller-retour JSON : la position revient au bit pres", () => {

    const state = captureViewState(sampleState());

    const parsed = parseViewState(JSON.stringify(state));

    assert.deepEqual(parsed.position, state.position);
    assert.deepEqual(parsed.quaternion, state.quaternion);
    assert.deepEqual(parsed.target, state.target);

    assert.equal(parsed.position[0], 182.83);
    assert.ok(POSITION_TOLERANCE_PC < 1e-6);
    assert.ok(QUATERNION_TOLERANCE < 1e-5);
    assert.ok(FOV_TOLERANCE_DEG < 1e-5);
    assert.ok(EPOCH_TOLERANCE_YEARS < 1e-5);

});

test("relecture : une version ancienne, un JSON casse ou un objet vide rendent null", () => {

    const state = sampleState();

    assert.equal(parseViewState(""), null);
    assert.equal(parseViewState("{"), null);
    assert.equal(parseViewState("null"), null);
    assert.equal(parseViewState({ ...state, version: 1 }), null);
    assert.equal(parseViewState([1, 2, 3]), null);

    assert.ok(parseViewState({ ...state, version: VIEW_STATE_VERSION }));

});

test("vitesse temporelle et vitesse de vol restent distinctes", () => {

    const state = captureViewState(sampleState());

    assert.equal(state.speed, 50000);
    assert.equal(state.flightSpeed, 1.5);

    const plan = restoreViewState(state, { referenceEpoch: 2017.5, maxYears: 100000 });

    assert.equal(plan.speed, 50000);
    assert.equal(plan.flightSpeed, 1.5);

});

test("epoque absolue : un meme instant donne deux decalages selon la reference", () => {

    // DR4 est reference a J2017.5, DR3 a J2016.0 (les deux catalogues publient
    // leur epoque de reference dans leurs metadonnees).
    const dr3 = epochDeltaFor(2025.0, 2016.0, 100000);
    const dr4 = epochDeltaFor(2025.0, 2017.5, 100000);

    assert.equal(dr3.deltaYears, 9);
    assert.equal(dr4.deltaYears, 7.5);
    assert.equal(dr3.adapted, false);

    // Les deux decalages designent bien le meme instant absolu.
    assert.equal(absoluteEpochYear(2016.0, dr3.deltaYears), 2025);
    assert.equal(absoluteEpochYear(2017.5, dr4.deltaYears), 2025);

});

test("epoque absolue : hors horizon, le decalage est borne et l'adaptation decrite", () => {

    const result = epochDeltaFor(150000, 2017.5, 100000);

    assert.equal(result.adapted, true);
    assert.equal(result.deltaYears, 100000);
    assert.equal(result.appliedYear, 102017.5);
    assert.equal(result.requestedYear, 150000);

});

test("restauration : la camera et l'epoque du plan sont celles memoreisees", () => {

    const state = captureViewState(sampleState());

    const plan = restoreViewState(state, {
        referenceEpoch: 2017.5,
        maxYears: 100000,
        minDistance: 0.1,
        maxDistance: 600
    });

    assert.deepEqual(plan.position, state.position);
    assert.deepEqual(plan.target, state.target);
    assert.equal(plan.fov, 60);
    assert.equal(plan.mode, "orbit");
    assert.equal(plan.deltaYears, 0);
    assert.equal(plan.epochAdaptation, null);
    assert.equal(plan.distanceAdapted, false);

});

test("restauration : l'epoque absolue traverse un changement de reference", () => {

    const state = captureViewState(sampleState({ epochYear: 2025 }));

    const plan = restoreViewState(state, {
        referenceEpoch: 2016.0,
        maxYears: 100000
    });

    assert.equal(plan.deltaYears, 9);
    assert.equal(plan.epochYear, 2025);

});

test("restauration : une distance hors bornes est ramenee, sauf en vol libre", () => {

    const state = captureViewState(sampleState({
        position: [0, 0, 900],
        target: [0, 0, 0]
    }));

    const bounded = restoreViewState(state, {
        minDistance: 0.1,
        maxDistance: 600
    });

    assert.equal(bounded.distanceAdapted, true);
    assert.equal(
        Math.hypot(...bounded.position),
        600
    );

    // La direction camera -> pivot est conservee : seul le rayon change.
    assert.equal(bounded.target[0], 0);

    const flight = restoreViewState(
        captureViewState(sampleState({
            position: [0, 0, 900],
            target: [0, 0, 0],
            mode: "flight"
        })),
        { minDistance: 0.1, maxDistance: 600 }
    );

    assert.equal(flight.distanceAdapted, false);
    assert.equal(flight.position[2], 900);

});

test("restauration : sans etat, aucun plan n'est produit", () => {

    assert.equal(restoreViewState(null), null);

});

test("stockage : ecriture, relecture et effacement passent par la meme cle", () => {

    const storage = memoryStorage();

    assert.equal(readViewState(storage), null);

    assert.equal(writeViewState(captureViewState(sampleState()), storage), true);

    assert.ok(storage.getItem(VIEW_STATE_KEY));

    const back = readViewState(storage);

    assert.equal(back.epochYear, 2017.5);
    assert.equal(back.profile, "strict");

    assert.equal(clearViewState(storage), true);
    assert.equal(readViewState(storage), null);

});

test("stockage : un stockage qui refuse l'ecriture ne leve pas", () => {

    const storage = {
        getItem: () => {
            throw new Error("refus");
        },
        setItem: () => {
            throw new Error("quota");
        },
        removeItem: () => {
            throw new Error("refus");
        }
    };

    const state = captureViewState(sampleState());

    assert.equal(writeViewState(state, storage), false);
    assert.equal(readViewState(storage), null);
    assert.equal(clearViewState(storage), false);

});
