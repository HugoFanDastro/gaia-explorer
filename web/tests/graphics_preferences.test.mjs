import test from "node:test";
import assert from "node:assert/strict";

import {
    GRAPHICS_PREFERENCE_KEYS,
    parseStoredBoolean,
    parseStoredIndex,
    parseStoredNumber,
    readGraphicsPreferences,
    readPreference,
    writePreference
} from "../graphics_preferences.js";

/**
 * DA10 : la luminosite et la magnitude limite n'etaient pas memorisees. Toutes
 * les preferences graphiques passent desormais par un seul validateur, qui
 * ramene une valeur illisible ou hors plage sur sa valeur par defaut.
 */

class FakeStorage {

    constructor(initial = {}) {

        this.values = new Map(Object.entries(initial));
        this.writes = 0;

    }

    getItem(key) {

        return this.values.has(key)
            ? this.values.get(key)
            : null;

    }

    setItem(key, value) {

        this.writes++;
        this.values.set(key, String(value));

    }

}

function storage(initial) {

    return new FakeStorage(initial);

}

test("Preferences graphiques : valeurs par defaut sur un stockage vide", () => {

    const preferences = readGraphicsPreferences(storage());

    assert.deepEqual(preferences, {
        stellarProfile: 0,
        typeProfile: "a",
        selectionSphere: true,
        photometricMode: true,
        exposure: 0,
        // DR4-07 : 22 par defaut, parce que la magnitude mediane du
        // catalogue DR4 est 20,96 et qu'a 18 la majorite des sources etait
        // masquee par le shader.
        magnitudeLimit: 22,
        faintVisibility: 35,
        nightVision: false,
        distanceShells: true,
        // DR4-08 : le panneau release est ouvert au premier lancement, et le
        // rendu commence en mode exploration.
        releasePanelOpen: true,
        renderMode: "exploration",
        // DR4-09 : selection precise desactivee, apercu au survol actif (il
        // n'agit qu'apres l'arret du curseur), saturation non comprimee et
        // densite en rendu stellaire sur echelle automatique.
        precisePick: false,
        hoverPreview: true,
        saturationGuard: 0,
        densityAnalytic: false,
        densityScaleLock: false,
        // DR4-09-B : mode densite desactive par defaut ; il est desormais
        // memorise avec les autres reglages.
        densityMode: "off",
        // DR4-09-B : courbe filmique par defaut, appliquee apres
        // l'accumulation lumineuse en haute dynamique.
        toneMapping: "filmic"
    });

});

test("Preferences graphiques : un mode de rendu inconnu retombe sur exploration", () => {

    const target = storage({ "gaia.render-mode": "cinema" });

    assert.equal(readPreference("renderMode", target), "exploration");

    const reference = storage({ "gaia.render-mode": "reference" });

    assert.equal(readPreference("renderMode", reference), "reference");

});

test("Preferences graphiques : le panneau release replie est memorise", () => {

    const target = storage();

    writePreference("releasePanelOpen", false, target);

    assert.equal(readPreference("releasePanelOpen", target), false);

    writePreference("releasePanelOpen", true, target);

    assert.equal(readPreference("releasePanelOpen", target), true);

});

test("Preferences graphiques : luminosite et magnitude limite restaurees", () => {

    const target = storage({
        "gaia.exposure": "-3.7",
        "gaia.magnitude-limit": "21.4"
    });

    const preferences = readGraphicsPreferences(target);

    assert.equal(preferences.exposure, -3.7);
    assert.equal(preferences.magnitudeLimit, 21.4);

});

test("Preferences graphiques : une valeur illisible retombe sur le defaut", () => {

    for (const raw of ["", "  ", "beaucoup", "NaN", "Infinity", null]) {

        const target = storage({
            "gaia.exposure": raw,
            "gaia.magnitude-limit": raw
        });

        const preferences = readGraphicsPreferences(target);

        assert.equal(preferences.exposure, 0, String(raw));
        assert.equal(preferences.magnitudeLimit, 22, String(raw));

    }

});

test("Preferences graphiques : une valeur hors plage est ramenee dans la plage", () => {

    const target = storage({
        "gaia.exposure": "40",
        "gaia.magnitude-limit": "-2"
    });

    const preferences = readGraphicsPreferences(target);

    assert.equal(preferences.exposure, 10);
    assert.equal(preferences.magnitudeLimit, 6);

});

test("Preferences graphiques : le pas du curseur est respecte", () => {

    assert.equal(
        parseStoredNumber("1.26", { min: -5, max: 10, step: 0.1, fallback: 0 }),
        1.3
    );

    assert.equal(
        parseStoredNumber("-4.94", { min: -5, max: 10, step: 0.1, fallback: 0 }),
        -4.9
    );

    assert.equal(
        parseStoredNumber("18.04", { min: 6, max: 30, step: 0.1, fallback: 18 }),
        18
    );

});

test("Preferences graphiques : booleens relus sous leurs anciennes formes", () => {

    for (const raw of ["1", "true", "on", "yes", "TRUE"]) {
        assert.equal(parseStoredBoolean(raw, false), true, raw);
    }

    for (const raw of ["0", "false", "off", "no", "FALSE"]) {
        assert.equal(parseStoredBoolean(raw, true), false, raw);
    }

    assert.equal(parseStoredBoolean("peut-etre", true), true);
    assert.equal(parseStoredBoolean(null, true), true);
    assert.equal(parseStoredBoolean(undefined, false), false);

});

test("Preferences graphiques : variantes de rendu et typographie validees", () => {

    assert.equal(
        readPreference("stellarProfile", storage({ "gaia.render-profile": "2" })),
        2
    );

    for (const raw of ["4", "-1", "2.5", "reference", "", null]) {

        assert.equal(
            readPreference("stellarProfile", storage({ "gaia.render-profile": raw })),
            0,
            String(raw)
        );

    }

    assert.equal(
        readPreference("typeProfile", storage({ "gaia.type-profile": "c" })),
        "c"
    );

    assert.equal(
        readPreference("typeProfile", storage({ "gaia.type-profile": "z" })),
        "a"
    );

    assert.equal(parseStoredIndex("3", { max: 3, fallback: 0 }), 3);

});

test("Preferences graphiques : ecriture normalisee et relecture identique", () => {

    const target = storage();

    assert.equal(writePreference("exposure", "2.34", target), true);
    assert.equal(writePreference("magnitudeLimit", 19.06, target), true);
    assert.equal(writePreference("nightVision", true, target), true);
    assert.equal(writePreference("distanceShells", false, target), true);
    assert.equal(writePreference("stellarProfile", 3, target), true);

    assert.equal(target.values.get("gaia.exposure"), "2.3");
    assert.equal(target.values.get("gaia.magnitude-limit"), "19.1");
    assert.equal(target.values.get("gaia.night-vision"), "1");
    assert.equal(target.values.get("gaia.distance-shells"), "0");
    assert.equal(target.values.get("gaia.render-profile"), "3");

    const preferences = readGraphicsPreferences(target);

    assert.equal(preferences.exposure, 2.3);
    assert.equal(preferences.magnitudeLimit, 19.1);
    assert.equal(preferences.nightVision, true);
    assert.equal(preferences.distanceShells, false);
    assert.equal(preferences.stellarProfile, 3);

});

test("Preferences graphiques : une ecriture invalide est reparee, pas propagee", () => {

    const target = storage();

    writePreference("exposure", Number.NaN, target);
    writePreference("stellarProfile", 9, target);

    assert.equal(target.values.get("gaia.exposure"), "0");
    assert.equal(target.values.get("gaia.render-profile"), "0");

});

test("Preferences graphiques : un stockage qui leve ne bloque jamais", () => {

    const hostile = {

        getItem() {
            throw new Error("stockage refuse");
        },

        setItem() {
            throw new Error("quota depasse");
        }

    };

    const preferences = readGraphicsPreferences(hostile);

    assert.equal(preferences.exposure, 0);
    assert.equal(preferences.magnitudeLimit, 22);

    assert.equal(writePreference("exposure", 1, hostile), false);

});

test("Preferences graphiques : les cles historiques ne changent pas", () => {

    // Le proprietaire a deja des valeurs memorisees sous ces deux cles :
    // les renommer les perdrait silencieusement.
    assert.equal(GRAPHICS_PREFERENCE_KEYS.stellarProfile, "gaia.render-profile");
    assert.equal(GRAPHICS_PREFERENCE_KEYS.typeProfile, "gaia.type-profile");
    assert.equal(GRAPHICS_PREFERENCE_KEYS.selectionSphere, "gaia.selection-sphere");

    assert.equal(GRAPHICS_PREFERENCE_KEYS.exposure, "gaia.exposure");
    assert.equal(GRAPHICS_PREFERENCE_KEYS.magnitudeLimit, "gaia.magnitude-limit");
    assert.equal(GRAPHICS_PREFERENCE_KEYS.photometricMode, "gaia.photometric-mode");
    assert.equal(GRAPHICS_PREFERENCE_KEYS.nightVision, "gaia.night-vision");
    assert.equal(GRAPHICS_PREFERENCE_KEYS.distanceShells, "gaia.distance-shells");

});

test("Preferences graphiques : un nom inconnu n'ecrit rien", () => {

    const target = storage();

    assert.equal(readPreference("inconnue", target), null);
    assert.equal(writePreference("inconnue", 1, target), false);
    assert.equal(target.writes, 0);

});
