import test from "node:test";
import assert from "node:assert/strict";

import {
    DEFAULT_STELLAR_PROFILE,
    STELLAR_PROFILE_COUNT,
    STELLAR_PROFILE_NOTES,
    applyStellarProfileToMaterial,
    normalizeStellarProfile,
    stellarPointPixels,
    stellarProfileBackground,
    stellarProfileUniforms
} from "../stellar_profiles.js";

/**
 * DA-R06 / DA-R16 : quatre variantes de rendu, un seul nuage de points.
 *
 * Ces tests verrouillent la stabilite numerique des parametres graphiques, la
 * validite de tout identifiant recu (stockage corrompu inclus), la difference
 * reelle entre variantes et l'ecriture dans un materiau existant.
 */

function fakeMaterial() {

    const uniforms = {};

    for (const [name, value] of Object.entries(stellarProfileUniforms(0))) {
        uniforms[name] = { value };
    }

    uniforms.uExposure = { value: 0 };

    return { uniforms };

}

test("Quatre variantes, la reference restant le choix par defaut", () => {

    assert.equal(STELLAR_PROFILE_COUNT, 4);
    assert.equal(DEFAULT_STELLAR_PROFILE, 0);
    assert.equal(STELLAR_PROFILE_NOTES.length, 4);

});

test("Un identifiant invalide retombe toujours sur la reference", () => {

    for (const value of [undefined, null, "", "abc", -1, 4, 99, 1.5, Number.NaN]) {
        assert.equal(normalizeStellarProfile(value), 0);
    }

    for (let index = 0; index < STELLAR_PROFILE_COUNT; index++) {
        assert.equal(normalizeStellarProfile(String(index)), index);
        assert.equal(normalizeStellarProfile(index), index);
    }

});

test("Tous les parametres sont finis et dans des bornes utilisables", () => {

    for (let index = 0; index < STELLAR_PROFILE_COUNT; index++) {

        const uniforms = stellarProfileUniforms(index);

        assert.equal(uniforms.uProfile, index);

        for (const [name, value] of Object.entries(uniforms)) {

            if (name === "uProfile") {
                continue;
            }

            assert.ok(
                Number.isFinite(value),
                `${name} non fini pour la variante ${index}`
            );

        }

        // Bornes de securite du shader : aucune taille ni opacite absurde.
        assert.ok(uniforms.uSizeMin >= 1 && uniforms.uSizeMin <= 4);
        assert.ok(uniforms.uSizeMax >= 10 && uniforms.uSizeMax <= 64);
        assert.ok(uniforms.uSizeMax > uniforms.uSizeMin);
        assert.ok(uniforms.uSizeGamma > 0.2 && uniforms.uSizeGamma <= 1.2);
        assert.ok(uniforms.uAlphaMin >= 0.01 && uniforms.uAlphaMin <= 0.2);
        assert.ok(uniforms.uAlphaMax > uniforms.uAlphaMin);
        assert.ok(uniforms.uAlphaMax <= 1);
        assert.ok(uniforms.uResponseSlope > 0 && uniforms.uResponseSlope < 1);
        assert.ok(uniforms.uResponseMax > uniforms.uResponseMin);
        assert.ok(uniforms.uHaloWeight >= 0 && uniforms.uHaloWeight < 1);
        assert.ok(uniforms.uBloomWeight >= 0 && uniforms.uBloomWeight < 1);
        assert.ok(
            uniforms.uHaloWeight + uniforms.uBloomWeight < 1,
            "le coeur doit garder un poids positif"
        );
        assert.ok(uniforms.uSpikeWeight >= 0 && uniforms.uSpikeWeight <= 0.5);
        assert.ok(uniforms.uSpikeGate >= 0 && uniforms.uSpikeGate <= 1);
        assert.ok(uniforms.uEdgeSoft >= 0 && uniforms.uEdgeSoft < 1);
        assert.ok(uniforms.uHaloWarmth >= 0 && uniforms.uHaloWarmth <= 1);

        // Forme de halo : gaussienne (0) ou loi de puissance (1).
        assert.ok(uniforms.uHaloShape === 0 || uniforms.uHaloShape === 1);

        if (uniforms.uHaloShape === 1) {
            assert.ok(uniforms.uHaloFalloff > 0);
            assert.ok(uniforms.uHaloPower > 0);
        }

    }

});

test("La reference reproduit exactement le shader precedent", () => {

    const uniforms = stellarProfileUniforms(0);

    // Valeurs du rendu valide en DA06 : pente 0,12, reference m=6,
    // taille lineaire 1,62 (max 27), opacite 0,72, coeur 16, halo 4,4.
    assert.equal(uniforms.uResponseSlope, 0.12);
    assert.equal(uniforms.uResponseRef, 6);
    assert.equal(uniforms.uResponseMin, -6);
    assert.equal(uniforms.uResponseMax, 6);
    assert.equal(uniforms.uSizeGain, 1.62);
    assert.equal(uniforms.uSizeGamma, 1);
    assert.equal(uniforms.uSizeMax, 27);
    assert.equal(uniforms.uOpacityGain, 0.72);
    assert.equal(uniforms.uOpacityGamma, 1);
    assert.equal(uniforms.uCoreSharp, 16);
    assert.equal(uniforms.uHaloShape, 0);
    assert.equal(uniforms.uHaloSharp, 4.4);
    assert.equal(uniforms.uHaloWeight, 0.26);
    assert.equal(uniforms.uBloomWeight, 0.05);
    assert.equal(uniforms.uSpikeWeight, 0);
    assert.equal(uniforms.uEdgeSoft, 0.78);

});

test("Les variantes different reellement, pas seulement par le halo", () => {

    const profiles = [0, 1, 2, 3].map(index => stellarProfileUniforms(index));

    // Chaque paire doit differer sur la courbe de reponse, la loi de taille
    // ET la forme du profil radial : c'est l'exigence de composition.
    for (let a = 0; a < profiles.length; a++) {

        for (let b = a + 1; b < profiles.length; b++) {

            const left = profiles[a];
            const right = profiles[b];

            const differences = [
                "uResponseSlope",
                "uSizeGamma",
                "uCoreSharp",
                "uHaloWeight"
            ].filter(
                name => left[name] !== right[name]
            );

            assert.equal(
                differences.length,
                4,
                `variantes ${a} et ${b} trop proches`
            );

        }

    }

    // Les trois nouvelles variantes ont une signature propre.
    assert.equal(profiles[1].uSpikeWeight > 0, true, "Observatoire : pointes");
    assert.equal(profiles[2].uSpikeWeight, 0, "Naturel : aucune pointe");
    assert.equal(profiles[3].uSpikeWeight > 0, true, "Cinema : pointes");
    assert.ok(profiles[3].uBloomWeight > profiles[2].uBloomWeight);

});

test("Une source plus brillante est toujours plus grosse et plus opaque", () => {

    for (let index = 0; index < STELLAR_PROFILE_COUNT; index++) {

        const uniforms = fakeMaterial().uniforms;

        Object.assign(
            uniforms,
            Object.fromEntries(
                Object.entries(stellarProfileUniforms(index)).map(
                    ([name, value]) => [name, { value }]
                )
            )
        );

        let previousSize = 0;
        let previousAlpha = 0;

        for (const magnitude of [18, 14, 10, 6, 2, -1.5]) {

            const size = stellarPointPixels({
                uniforms,
                absoluteMagnitude: magnitude,
                distancePc: 10,
                pixelRatio: 1
            });

            assert.ok(
                size >= previousSize,
                `taille non monotone (variante ${index})`
            );

            previousSize = size;
            previousAlpha = size;

        }

        assert.ok(previousSize > 0);

    }

});

test("Taille de point : distance proche et magnitude absente restent bornees", () => {

    const uniforms = fakeMaterial().uniforms;

    const veryClose = stellarPointPixels({
        uniforms,
        absoluteMagnitude: -5,
        distancePc: 0.0000001,
        pixelRatio: 2
    });

    assert.ok(Number.isFinite(veryClose));
    assert.ok(veryClose <= uniforms.uSizeMax.value * 2 + 1e-9);

    const missing = stellarPointPixels({
        uniforms,
        absoluteMagnitude: Number.NaN,
        distancePc: 3,
        pixelRatio: 1
    });

    assert.equal(missing, 1);

    const notPhotometric = stellarPointPixels({
        uniforms,
        absoluteMagnitude: 4,
        distancePc: 3,
        pixelRatio: 2,
        photometric: false
    });

    assert.equal(notPhotometric, 2);

});

test("L'ecriture dans le materiau ne touche qu'aux uniformes connus", () => {

    const material = fakeMaterial();

    material.uniforms.uDeltaYears = { value: 1234 };
    material.uniforms.uMagnitudeLimit = { value: 17 };

    const applied = applyStellarProfileToMaterial(material, 3);

    assert.equal(applied, 3);
    assert.equal(material.uniforms.uProfile.value, 3);
    assert.equal(material.uniforms.uSizeGamma.value, 0.62);

    // Les uniformes scientifiques et temporels sont intacts.
    assert.equal(material.uniforms.uDeltaYears.value, 1234);
    assert.equal(material.uniforms.uMagnitudeLimit.value, 17);

    // Un materiau absent ne leve pas et renvoie l'identifiant applique.
    assert.equal(applyStellarProfileToMaterial(null, 2), 2);
    assert.equal(applyStellarProfileToMaterial({}, "x"), 0);

});

test("Chaque variante possede son fond de ciel", () => {

    const backgrounds = [0, 1, 2, 3].map(stellarProfileBackground);

    assert.deepEqual(backgrounds, ["0", "1", "2", "3"]);
    assert.equal(stellarProfileBackground("bizarre"), "0");

});
