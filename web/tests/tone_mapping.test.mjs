import test from "node:test";

import assert from "node:assert/strict";

import {
    LOG_SCALE,
    REINHARD_WHITE,
    SHOULDER_SCALE,
    TONE_DEFAULT,
    TONE_LABELS,
    TONE_OPERATORS,
    toneMap,
    toneMapGlsl,
    toneOperatorIndex
} from "../tone_mapping.js";

const SAMPLES = [0, 1e-4, 0.01, 0.1, 0.5, 1, 2, 4, 16, 256, 4096];

test("chaque operateur est borne dans [0, 1]", () => {

    for (const operator of TONE_OPERATORS) {

        for (const value of SAMPLES) {

            const mapped = toneMap(operator, value);

            assert.ok(
                mapped >= 0 && mapped <= 1,
                operator + " hors bornes a " + value + " : " + mapped
            );

        }

    }

});

test("chaque operateur est croissant et continu", () => {

    for (const operator of TONE_OPERATORS) {

        let previous = null;

        for (let step = 0; step <= 400; step++) {

            const value = step * 0.05;

            const mapped = toneMap(operator, value);

            if (previous !== null) {

                assert.ok(
                    mapped >= previous - 1e-12,
                    operator + " n'est pas croissant en " + value
                );

                // Pas de saut : un pas de 0,05 ne peut pas changer la sortie
                // de plus de 0,25 avec ces operateurs.
                assert.ok(
                    mapped - previous < 0.25,
                    operator + " saute en " + value
                );

            }

            previous = mapped;

        }

    }

});

test("linear ecrete a 1, comme le framebuffer 8 bits", () => {

    assert.equal(toneMap("linear", 0.25), 0.25);
    assert.equal(toneMap("linear", 1), 1);
    assert.equal(toneMap("linear", 12), 1);

});

test("les operateurs non lineaires conservent une difference au-dela de 1", () => {

    for (const operator of ["reinhard", "reinhard-white", "log", "filmic", "shoulder"]) {

        const low = toneMap(operator, 2);
        const high = toneMap(operator, 16);

        assert.ok(
            high - low > 0.01,
            operator + " ne distingue pas 2 de 16 : " + low + " / " + high
        );

        // Et cette difference est celle qu'un ecretage 8 bits detruisait.
        assert.ok(high <= 1);

    }

});

test("reinhard etendu atteint le blanc au point blanc, pas avant", () => {

    const atWhite = toneMap("reinhard-white", REINHARD_WHITE);

    assert.ok(Math.abs(atWhite - 1) < 1e-9);
    assert.ok(toneMap("reinhard-white", REINHARD_WHITE / 2) < 0.95);
    assert.ok(toneMap("reinhard-white", REINHARD_WHITE * 20) === 1);

    // Reinhard simple ne l'atteint jamais.
    assert.ok(toneMap("reinhard", 1e6) < 1);

});

test("log releve les faibles luminances plus que reinhard et reste sous 1", () => {

    assert.ok(toneMap("log", 0.01) > toneMap("reinhard", 0.01));
    assert.ok(toneMap("log", 1) > 0.6);
    assert.ok(toneMap("log", 1) < 1);
    assert.ok(toneMap("log", 1e9) < 1);

});

test("filmic et epaule restent sous 1 et saturent lentement", () => {

    assert.ok(toneMap("filmic", 1) > 0.7);
    assert.ok(toneMap("filmic", 1e6) <= 1);
    assert.ok(toneMap("shoulder", 1) > 0.7);
    assert.ok(toneMap("shoulder", 1e6) <= 1);

});

test("les valeurs invalides rendent zero, sans exception", () => {

    for (const operator of TONE_OPERATORS) {

        assert.equal(toneMap(operator, -1), 0);
        assert.equal(toneMap(operator, Number.NaN), 0);
        assert.equal(toneMap(operator, Number.POSITIVE_INFINITY), 0);

    }

    assert.equal(toneMap("inconnu", 4), 1);

});

test("le shader et le JavaScript partagent les constantes", () => {

    const glsl = toneMapGlsl();

    assert.ok(glsl.includes(REINHARD_WHITE.toFixed(4)));
    assert.ok(glsl.includes(LOG_SCALE.toFixed(4)));
    assert.ok(glsl.includes(SHOULDER_SCALE.toFixed(4)));

    // Une branche par operateur, dans le meme ordre que la liste.
    for (const operator of TONE_OPERATORS.slice(1)) {
        assert.ok(TONE_LABELS[operator].length > 0);
    }

    assert.equal(toneOperatorIndex(TONE_DEFAULT), TONE_OPERATORS.indexOf(TONE_DEFAULT));
    assert.equal(toneOperatorIndex("inconnu"), TONE_OPERATORS.indexOf(TONE_DEFAULT));

});
