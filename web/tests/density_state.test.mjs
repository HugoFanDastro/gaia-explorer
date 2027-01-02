/**
 * Persistance de l'etat densite (DR4-09-B).
 *
 * Couvre les scenarios du contrat : mode et rendu analytique conserves,
 * bornes verrouillees identiques dans le meme mode, bornes auto recalculees
 * hors verrou, aucune borne transferee entre unites, densite desactivee qui
 * reste desactivee, stockage corrompu sans crash ni corruption.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
    DENSITY_BOUNDS_KEYS,
    boundsForLockedMode,
    boundsFromInputs,
    captureBounds,
    normalizeBounds,
    parseBounds,
    persistDensityBounds,
    persistDensityMode,
    readDensityState,
    serializeBounds
} from "../density_state.js";

import { readPreference } from "../graphics_preferences.js";

class FakeStorage {

    constructor(initial = {}) {

        this.values = new Map(Object.entries(initial));

    }

    getItem(key) {

        return this.values.has(key)
            ? this.values.get(key)
            : null;

    }

    setItem(key, value) {

        this.values.set(key, String(value));

    }

    removeItem(key) {

        this.values.delete(key);

    }

}

function storage(initial) {

    return new FakeStorage(initial);

}

/* ===== Lecture de l'etat ===== */

test("Etat densite : valeurs par defaut sur un stockage vide", () => {

    const state = readDensityState(storage());

    assert.equal(state.mode, "off");
    assert.equal(state.analytic, false);
    assert.equal(state.locked, false);
    assert.deepEqual(state.bounds, { angular: null, volumetric: null });

});

test("Etat densite : mode, analytique, verrou et bornes restaures", () => {

    const target = storage({
        "gaia.density-mode": "volumetric",
        "gaia.density-analytic": "1",
        "gaia.density-scale-lock": "1",
        [DENSITY_BOUNDS_KEYS.volumetric]: JSON.stringify({ min: 8, max: 325 }),
        [DENSITY_BOUNDS_KEYS.angular]: JSON.stringify({ min: 1.5, max: 2000 })
    });

    const state = readDensityState(target);

    assert.equal(state.mode, "volumetric");
    assert.equal(state.analytic, true);
    assert.equal(state.locked, true);
    // Chaque mode garde ses propres bornes : aucune conversion d'unite.
    assert.deepEqual(state.bounds.volumetric, { min: 8, max: 325 });
    assert.deepEqual(state.bounds.angular, { min: 1.5, max: 2000 });

});

test("Etat densite : mode inconnu ou corrompu retombe sur off", () => {

    for (const raw of ["inconnu", "", "VOLUMETRIC", null, "angular "]) {

        const state = readDensityState(storage({ "gaia.density-mode": raw }));

        assert.equal(state.mode, "off", String(raw));

    }

});

test("Etat densite : bornes corrompues ignorees sans casser le reste", () => {

    const target = storage({
        "gaia.density-mode": "angular",
        "gaia.density-scale-lock": "1",
        [DENSITY_BOUNDS_KEYS.angular]: "{pas du json",
        [DENSITY_BOUNDS_KEYS.volumetric]: JSON.stringify({ min: 2, max: -5 })
    });

    const state = readDensityState(target);

    assert.equal(state.mode, "angular");
    assert.equal(state.locked, true);
    assert.equal(state.bounds.angular, null);
    assert.equal(state.bounds.volumetric, null);

});

/* ===== Normalisation et ecriture ===== */

test("Bornes : une borne haute inutilisable annule le verrouillage", () => {

    for (const max of [0, -1, Number.NaN, "x", null]) {

        assert.equal(normalizeBounds({ min: 1, max }), null, String(max));

    }

    assert.deepEqual(normalizeBounds({ min: 0, max: 10 }), { min: 0, max: 10 });
    assert.deepEqual(normalizeBounds({ min: -3, max: 10 }), { min: 0, max: 10 });
    assert.deepEqual(normalizeBounds({ min: 50, max: 10 }), { min: 10, max: 10 });

});

test("Bornes : aller-retour JSON fidele", () => {

    const bounds = { min: 1.25, max: 1460 };

    const raw = serializeBounds(bounds);

    assert.equal(typeof raw, "string");
    assert.deepEqual(parseBounds(raw), bounds);
    assert.equal(serializeBounds({ min: 0, max: 0 }), null);
    assert.equal(parseBounds(""), null);
    assert.equal(parseBounds(null), null);

});

test("Bornes : saisie manuelle validee, saisie invalide refusee", () => {

    assert.deepEqual(boundsFromInputs("2", "40"), { min: 2, max: 40 });
    assert.deepEqual(boundsFromInputs("", "40"), { min: 0, max: 40 });
    assert.equal(boundsFromInputs("2", ""), null);
    assert.equal(boundsFromInputs("2", "0"), null);
    assert.equal(boundsFromInputs("2", "beaucoup"), null);

});

test("Bornes : capture initiale arrondie a trois chiffres significatifs", () => {

    assert.deepEqual(captureBounds(5.0213, 325.287), { min: 5.02, max: 325 });
    assert.deepEqual(captureBounds(0, 12345.6), { min: 0, max: 12300 });
    assert.deepEqual(captureBounds(0, 0), null);
    assert.equal(captureBounds(0, -1), null);

});

test("Bornes : ecriture par mode, effacement sur null", () => {

    const target = storage();

    persistDensityMode("angular", target);

    assert.equal(readPreference("densityMode", target), "angular");

    persistDensityMode("partout", target);

    assert.equal(readPreference("densityMode", target), "off");

    assert.equal(persistDensityBounds("volumetric", { min: 8, max: 325 }, target), true);

    assert.deepEqual(
        parseBounds(target.getItem(DENSITY_BOUNDS_KEYS.volumetric)),
        { min: 8, max: 325 }
    );

    // L'autre mode reste intact.
    assert.equal(target.getItem(DENSITY_BOUNDS_KEYS.angular), null);

    persistDensityBounds("volumetric", null, target);

    assert.equal(readDensityState(target).bounds.volumetric, null);
    assert.equal(target.getItem(DENSITY_BOUNDS_KEYS.volumetric), null);

});

/* ===== Scenarios de changement ===== */

test("Scenario DR4 Brut -> DR4 Strict verrouille : memes bornes, memes classes", () => {

    // Session 1 : DR4 Brut, mode volumique, verrouille sur 8 -> 325.
    const target = storage();

    persistDensityMode("volumetric", target);
    persistDensityBounds("volumetric", { min: 8, max: 325 }, target);

    // Rechargement apres changement de profil : l'etat relu redonne les
    // memes bornes, donc la grille appliquee est exactement la meme echelle.
    const restored = readDensityState(target);

    assert.equal(restored.mode, "volumetric");

    const applied = boundsForLockedMode(
        restored.mode,
        restored.bounds[restored.mode],
        { minimum: 1, maximum: 900 }
    );

    assert.deepEqual(applied.bounds, { min: 8, max: 325 });
    assert.equal(applied.persist, false);

});

test("Scenario deverrouille : borne auto recalculee, jamais l'ancienne", () => {

    const target = storage({
        "gaia.density-mode": "volumetric",
        "gaia.density-scale-lock": "0",
        [DENSITY_BOUNDS_KEYS.volumetric]: JSON.stringify({ min: 8, max: 325 })
    });

    const state = readDensityState(target);

    assert.equal(state.locked, false);

    // Hors verrou, l'appelant n'applique aucune borne : l'echelle est
    // automatique sur la population active (DR3 : 5,02 ; DR4 : 325,3).
    const applied = boundsForLockedMode("volumetric", null, null);

    assert.equal(applied.bounds, null);

});

test("Scenario angulaire -> volumique : aucune borne transferee entre unites", () => {

    const target = storage({
        "gaia.density-mode": "volumetric",
        "gaia.density-scale-lock": "1",
        // Seules des bornes angulaires existent (sources/deg²).
        [DENSITY_BOUNDS_KEYS.angular]: JSON.stringify({ min: 20, max: 5000 })
    });

    const state = readDensityState(target);

    assert.equal(state.mode, "volumetric");

    // Bornes volumiques absentes : on capture l'echelle auto de la population
    // active dans CE mode (8 -> 325), pas les 20 -> 5000 de l'angulaire.
    const applied = boundsForLockedMode(
        "volumetric",
        state.bounds.volumetric,
        { minimum: 8, maximum: 325.3 }
    );

    assert.deepEqual(applied.bounds, { min: 8, max: 325 });
    assert.equal(applied.persist, true);

    persistDensityBounds("volumetric", applied.bounds, target);

    // Retour en angulaire : ses propres bornes sont toujours la.
    const back = readDensityState(target);

    assert.deepEqual(back.bounds.angular, { min: 20, max: 5000 });
    assert.deepEqual(back.bounds.volumetric, { min: 8, max: 325 });

});

test("Scenario densite desactivee : aucun etat residuel, pas de reactivation", () => {

    const target = storage({
        "gaia.density-mode": "off",
        "gaia.density-analytic": "0",
        "gaia.density-scale-lock": "0"
    });

    const state = readDensityState(target);

    assert.equal(state.mode, "off");
    assert.equal(state.analytic, false);
    assert.equal(state.locked, false);

    const applied = boundsForLockedMode("off", { min: 1, max: 2 }, null);

    assert.equal(applied.bounds, null);

});

test("Scenario verrou sans bornes : capture du mode courant, persistee", () => {

    const target = storage({
        "gaia.density-mode": "angular",
        "gaia.density-scale-lock": "1"
    });

    const state = readDensityState(target);

    assert.equal(state.bounds.angular, null);

    const applied = boundsForLockedMode(
        "angular",
        state.bounds.angular,
        { minimum: 0, maximum: 14786 }
    );

    assert.deepEqual(applied.bounds, { min: 0, max: 14800 });
    assert.equal(applied.persist, true);

});

test("Scenario changements rapides : alternances de mode sans corruption", () => {

    const target = storage();

    persistDensityMode("angular", target);
    persistDensityBounds("angular", { min: 20, max: 5000 }, target);
    persistDensityMode("volumetric", target);
    persistDensityBounds("volumetric", { min: 8, max: 325 }, target);
    persistDensityMode("angular", target);
    persistDensityMode("volumetric", target);

    const state = readDensityState(target);

    assert.equal(state.mode, "volumetric");
    assert.deepEqual(state.bounds.angular, { min: 20, max: 5000 });
    assert.deepEqual(state.bounds.volumetric, { min: 8, max: 325 });

});

test("Scenario stockage hostile : etat par defaut, aucune exception", () => {

    const hostile = {

        getItem() {
            throw new Error("stockage refuse");
        },

        setItem() {
            throw new Error("quota depasse");
        }

    };

    const state = readDensityState(hostile);

    assert.equal(state.mode, "off");
    assert.equal(state.locked, false);
    assert.equal(persistDensityMode("angular", hostile), false);
    assert.equal(persistDensityBounds("angular", { min: 1, max: 2 }, hostile), false);

});
