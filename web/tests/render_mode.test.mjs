/**
 * Mode de rendu (DR4-08) : le gain d'opacite depend de l'effectif servi, et il
 * reste borne. Aucune magnitude, aucune position, aucune taille n'est touchee.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
    REFERENCE_SOURCE_COUNT,
    RENDER_MODES,
    fieldGainFor
} from "../render_mode.js";

test("Mode de rendu : deux modes déclarés", () => {

    assert.deepEqual([...RENDER_MODES], ["exploration", "reference"]);

});

test("Gain de champ : neutre sur le catalogue de référence", () => {

    assert.equal(fieldGainFor(REFERENCE_SOURCE_COUNT), 1);
    assert.equal(fieldGainFor(REFERENCE_SOURCE_COUNT * 2), 1);

});

test("Gain de champ : compense un profil plus étroit, sans dépasser 2", () => {

    const standard = fieldGainFor(538251);

    assert.ok(standard > 1.8 && standard < 1.9);

    const strict = fieldGainFor(245316);

    assert.equal(strict, 2);

    const agis = fieldGainFor(788188);

    assert.ok(agis > 1.5 && agis < 1.6);

});

test("Gain de champ : une valeur absente ne change rien", () => {

    assert.equal(fieldGainFor(0), 1);
    assert.equal(fieldGainFor(-5), 1);
    assert.equal(fieldGainFor(NaN), 1);
    assert.equal(fieldGainFor(undefined), 1);

});
