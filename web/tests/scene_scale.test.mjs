import test from "node:test";
import assert from "node:assert/strict";

import {
    ARROW_HEAD_MAX_SHARE,
    ARROW_HEAD_PIXELS,
    ARROW_HEAD_WIDTH_RATIO,
    SUN_CORE_RADIUS_PC,
    SUN_HALO_RADIUS_PC,
    arrowHead,
    clamp,
    screenedRadius,
    sunLayers,
    worldUnitsPerCssPixel
} from "../scene_scale.js";

/**
 * DA-R15 : la pointe du vecteur vitesse etait dimensionnee en unites monde
 * depuis la distance camera. Pres de la camera, elle grandissait jusqu'a
 * remplir l'ecran (polygone orange). Elle vise desormais une taille en pixels
 * CSS, bornee par une fraction de la longueur projetee du vecteur.
 */

function camera(fov = 60) {
    return { fov };
}

test("Echelle ecran : un pixel CSS couvre plus de monde quand on s'eloigne", () => {

    const near = worldUnitsPerCssPixel(camera(), 10, 900);
    const far = worldUnitsPerCssPixel(camera(), 100, 900);

    assert.ok(near > 0);
    assert.ok(far > near * 9.5, "la conversion doit croitre avec la distance");

});

test("Echelle ecran : un champ plus etroit reduit la couverture par pixel", () => {

    const wide = worldUnitsPerCssPixel(camera(60), 50, 900);
    const narrow = worldUnitsPerCssPixel(camera(30), 50, 900);

    assert.ok(narrow < wide);
    assert.ok(narrow > 0);

});

test("Echelle ecran : une hauteur nulle ou non finie est refusee", () => {

    assert.equal(worldUnitsPerCssPixel(camera(), 10, 0), 0);
    assert.equal(worldUnitsPerCssPixel(camera(), 10, Number.NaN), 0);
    assert.equal(worldUnitsPerCssPixel(camera(), Number.NaN, 900), 0);
    assert.equal(worldUnitsPerCssPixel(null, 10, 900), 0);
    assert.equal(worldUnitsPerCssPixel(camera(0), 10, 900), 0);

});

test("Pointe de fleche : elle vise 10 px CSS quelle que soit la longueur", () => {

    // DA09 : la cible passe de 7 a 10 px, la pointe restant plafonnee par
    // une fraction de la longueur projetee du vecteur.
    assert.equal(ARROW_HEAD_PIXELS, 10);

    const worldPerPixel = worldUnitsPerCssPixel(camera(), 20, 900);

    // A cette distance, 3 unites monde couvrent ~117 px et 23 unites ~896 px :
    // deux vecteurs tres differents a l'ecran, la meme pointe de 10 px.
    const shortArrow = arrowHead({
        screenLength: 117,
        arrowLength: 3,
        worldPerPixel
    });

    const longArrow = arrowHead({
        screenLength: 896,
        arrowLength: 23,
        worldPerPixel
    });

    assert.equal(shortArrow.headPx, ARROW_HEAD_PIXELS);
    assert.equal(longArrow.headPx, ARROW_HEAD_PIXELS);

    // En monde, la pointe vaut bien 7 pixels a cette distance.
    assert.ok(
        Math.abs(shortArrow.headLength - ARROW_HEAD_PIXELS * worldPerPixel) < 1e-12
    );

    // Proportions : la base visible vaut deux fois le rayon, soit la
    // longueur de la pointe. Ni coin large, ni aiguille.
    assert.equal(ARROW_HEAD_WIDTH_RATIO, 0.5);
    assert.ok(
        Math.abs(shortArrow.headWidth * 2 - shortArrow.headLength) < 1e-12
    );

});

test("Pointe de fleche : elle ne depasse jamais 42 % du vecteur", () => {

    assert.equal(ARROW_HEAD_MAX_SHARE, 0.42);

    const worldPerPixel = worldUnitsPerCssPixel(camera(), 3, 900);

    const head = arrowHead({
        screenLength: 4,
        arrowLength: 0.5,
        worldPerPixel
    });

    assert.ok(head.headLength <= 0.5 * 0.42 + 1e-12);
    assert.ok(head.headLength > 0);

});

test("Pointe de fleche : les longueurs invalides ne produisent rien", () => {

    for (const arrowLength of [0, -2, Number.NaN, undefined]) {

        const head = arrowHead({
            screenLength: 100,
            arrowLength,
            worldPerPixel: 0.01
        });

        assert.deepEqual(head, { headLength: 0, headWidth: 0, headPx: 0 });

    }

});

test("Pointe de fleche : pres du plan de coupe, elle reste minuscule", () => {

    // Camera a 2 cm du vecteur : la conversion devient tres petite, donc la
    // pointe aussi. C'est ce qui empechait le cone geant de DA06, et cela
    // doit rester vrai avec une cible de 10 px.
    const worldPerPixel = worldUnitsPerCssPixel(camera(), 0.02, 900);

    const head = arrowHead({
        screenLength: 12000,
        arrowLength: 0.5,
        worldPerPixel
    });

    assert.ok(head.headLength > 0);
    assert.ok(head.headLength <= 0.5 * ARROW_HEAD_MAX_SHARE + 1e-12);
    assert.ok(head.headLength < 0.01);
    assert.equal(head.headPx, ARROW_HEAD_PIXELS);

});

test("Pointe de fleche : sans conversion disponible, repli proportionne", () => {

    const head = arrowHead({
        screenLength: 200,
        arrowLength: 1,
        worldPerPixel: 0
    });

    assert.ok(head.headLength > 0);
    assert.ok(head.headLength <= 1 * 0.42);

});

test("Sphere de selection : rayon borne en pixels, donc stable au zoom", () => {

    const near = screenedRadius({
        pixels: 9,
        minPx: 5,
        maxPx: 13,
        worldPerPixel: worldUnitsPerCssPixel(camera(), 2, 900)
    });

    const far = screenedRadius({
        pixels: 9,
        minPx: 5,
        maxPx: 13,
        worldPerPixel: worldUnitsPerCssPixel(camera(), 200, 900)
    });

    assert.ok(far > near * 50, "le rayon monde suit la distance");

    // Les deux restent a 9 px a l'ecran : c'est ce qui rend la sphere discrete.
    const nearPixels = near / worldUnitsPerCssPixel(camera(), 2, 900);
    const farPixels = far / worldUnitsPerCssPixel(camera(), 200, 900);

    assert.ok(Math.abs(nearPixels - 9) < 1e-9);
    assert.ok(Math.abs(farPixels - 9) < 1e-9);

});

test("Sphere de selection : bornes respectees et conversion absente refusee", () => {

    const small = screenedRadius({
        pixels: 0.2,
        minPx: 5,
        maxPx: 13,
        worldPerPixel: 0.01
    });

    const big = screenedRadius({
        pixels: 500,
        minPx: 5,
        maxPx: 13,
        worldPerPixel: 0.01
    });

    assert.ok(Math.abs(small - 0.05) < 1e-12);
    assert.ok(Math.abs(big - 0.13) < 1e-12);

    assert.equal(
        screenedRadius({
            pixels: 9,
            minPx: 5,
            maxPx: 13,
            worldPerPixel: 0
        }),
        0
    );

});

test("Soleil : le corps est opaque loin et s'efface a l'interieur", () => {

    assert.equal(sunLayers(2.5).coreOpacity, 1);
    assert.equal(sunLayers(0.4).coreOpacity, 0);

    const inside = sunLayers(0.35);

    assert.equal(inside.coreOpacity, 0);
    assert.ok(inside.haloOpacity <= 1);

    // La decroissance est monotone : aucun clignotement.
    let previous = -1;

    for (let distance = 0; distance <= 3; distance += 0.1) {

        const { coreOpacity } = sunLayers(distance);

        assert.ok(coreOpacity >= previous - 1e-12);
        assert.ok(coreOpacity >= 0 && coreOpacity <= 1);

        previous = coreOpacity;

    }

});

test("Soleil : rayons illustratifs documentes et halo plus grand que le corps", () => {

    assert.ok(SUN_CORE_RADIUS_PC > 0);
    assert.ok(SUN_HALO_RADIUS_PC > SUN_CORE_RADIUS_PC);

});

test("Soleil : une distance invalide ne produit aucune couche", () => {

    assert.deepEqual(sunLayers(Number.NaN), { coreOpacity: 0, haloOpacity: 0 });
    assert.deepEqual(sunLayers(-1), { coreOpacity: 0, haloOpacity: 0 });

});

test("clamp : valeurs non finies ramenees a la borne basse", () => {

    assert.equal(clamp(5, 0, 1), 1);
    assert.equal(clamp(-5, 0, 1), 0);
    assert.equal(clamp(Number.NaN, 2, 3), 2);
    assert.equal(clamp(0.5, 0, 1), 0.5);

});
