import test from "node:test";

import assert from "node:assert/strict";

import {
    PICK_DEFAULTS,
    buildScreenIndex,
    depthRelation,
    rankCandidates,
    relativeDepth,
    spritePickRadius
} from "../picking.js";

function sample(index, pixelDistance, radiusPx, depth, visible = true) {

    return { index, pixelDistance, radiusPx, depth, visible };

}

test("rayon ecran : un point d'un pixel garde un demi-pixel", () => {

    assert.equal(spritePickRadius(1, 1), PICK_DEFAULTS.minRadiusPx);

    assert.equal(
        spritePickRadius(2, 1),
        PICK_DEFAULTS.minRadiusPx
    );

    // 27 px de tampon a 1,5 : 27 / 1,5 / 2 = 9 px CSS de rayon.
    assert.equal(spritePickRadius(27, 1.5), 9);

    assert.equal(
        spritePickRadius(Number.NaN, 1),
        PICK_DEFAULTS.minRadiusPx
    );

});

test("couverture : l'etoile de premier plan gagne meme si son centre est plus loin du curseur", () => {

    // Cas signale : etoile de fond a 0 px, etoile de premier plan a 8 px dont
    // le sprite couvre le curseur (rayon 13 px).
    const result = rankCandidates([
        sample(7, 0, 1.5, 400),
        sample(3, 8, 13, 40)
    ]);

    assert.equal(result.target, 3);

    // Les deux couvrent le curseur ; seule la profondeur les separe.
    assert.equal(result.covering, 2);

    assert.deepEqual(
        result.candidates.map(item => item.index),
        [3, 7]
    );

});

test("couverture : deux sprites couvrants, le plus proche de la camera gagne", () => {

    const result = rankCandidates([
        sample(11, 1, 6, 120),
        sample(12, 3, 6, 30)
    ]);

    assert.equal(result.target, 12);

    assert.equal(result.covering, 2);

});

test("aucune couverture : l'ecart au bord du sprite decide, pas la brillance", () => {

    // Etoile 5 : centre plus loin du curseur, mais sprite plus large, donc
    // bord plus proche (9 - 4 = 5 px). Etoile 6 : centre plus pres, mais
    // bord a 8 - 1,5 = 6,5 px. L'ecart au bord decide : 5.
    const withDepths = rankCandidates([
        { index: 5, pixelDistance: 9, radiusPx: 4, depth: 10, visible: true },
        { index: 6, pixelDistance: 8, radiusPx: 1.5, depth: 900, visible: true }
    ]);

    assert.equal(withDepths.covering, 0);

    assert.equal(withDepths.target, 5);

    // Meme geometrie, profondeurs inversees : la cible ne change pas. La
    // profondeur ne departage que les egalites, elle ne choisit pas seule.
    const swapped = rankCandidates([
        { index: 5, pixelDistance: 9, radiusPx: 4, depth: 900, visible: true },
        { index: 6, pixelDistance: 8, radiusPx: 1.5, depth: 10, visible: true }
    ]);

    assert.equal(swapped.target, 5);

    // Un champ de brillance ou de magnitude ne change rien au classement.
    const withMagnitudes = rankCandidates([
        { index: 5, pixelDistance: 9, radiusPx: 4, depth: 10, apparentMagnitude: 3.1 },
        { index: 6, pixelDistance: 8, radiusPx: 1.5, depth: 900, apparentMagnitude: 19.8 }
    ]);

    assert.equal(withMagnitudes.target, 5);

});

test("aucune couverture : a egalite d'ecart, le premier plan gagne", () => {

    const result = rankCandidates([
        sample(21, 8, 3, 800),
        sample(22, 8, 3, 90)
    ]);

    assert.equal(result.target, 22);

});

test("hors tolerance : aucun candidat", () => {

    const result = rankCandidates([
        sample(31, 60, 1.5, 50)
    ]);

    assert.equal(result.target, null);

    assert.equal(result.candidates.length, 0);

    const precise = rankCandidates(
        [sample(31, 12, 1.5, 50)],
        { tolerancePx: PICK_DEFAULTS.preciseTolerancePx }
    );

    assert.equal(precise.target, 31);

});

test("une source masquee par les filtres n'est jamais candidate", () => {

    const result = rankCandidates([
        sample(41, 0, 12, 10, false),
        sample(42, 6, 3, 300)
    ]);

    assert.equal(result.target, 42);

});

test("la liste est bornee et garde l'ordre de decision", () => {

    const many = [];

    for (let i = 0; i < 12; i++) {
        many.push(sample(100 + i, i * 0.4, 5, 10 + i));
    }

    const result = rankCandidates(many, { maxCandidates: 6 });

    assert.equal(result.candidates.length, 6);

    assert.deepEqual(
        result.candidates.map(item => item.index),
        [100, 101, 102, 103, 104, 105]
    );

});

test("index spatial : seules les mailles voisines sont parcourues", () => {

    const count = 5;

    const screenX = new Float32Array([100, 104, 500, 900, 100]);

    const screenY = new Float32Array([100, 103, 100, 500, 980]);

    const visible = new Uint8Array([1, 1, 1, 1, 0]);

    const index = buildScreenIndex(
        { screenX, screenY, visible },
        { count, width: 1000, height: 1000, cellSizePx: 16 }
    );

    assert.equal(index.count, 4);

    const nearCursor = index.near(101, 101, 20);

    assert.deepEqual(nearCursor.sort((a, b) => a - b), [0, 1]);

    // Masquee dans le tableau de visibilite, jamais rendue.
    assert.equal(index.near(100, 980, 20).includes(4), false);

    // Hors des mailles voisines.
    assert.equal(index.near(500, 100, 20).includes(2), true);

    assert.equal(index.near(500, 100, 20).includes(0), false);

    // Hors de l'ecran : aucun resultat, aucune exception.
    assert.deepEqual(index.near(-500, -500, 8), []);

    assert.deepEqual(index.near(Number.NaN, 0, 8), []);

});

test("index spatial : entrees invalides, sortie vide", () => {

    const index = buildScreenIndex(null, { count: 0, width: 0, height: 0 });

    assert.equal(index.count, 0);

    assert.deepEqual(index.near(0, 0), []);

});

test("relations de profondeur, lisibles et signees", () => {

    assert.equal(depthRelation(10, 20), "devant");

    assert.equal(depthRelation(30, 20), "derriere");

    assert.equal(depthRelation(20, 20), "meme profondeur");

    assert.equal(depthRelation(Number.NaN, 20), "profondeur inconnue");

    assert.equal(relativeDepth(15, 20), -5);

    assert.equal(relativeDepth(25, 20), 5);

    assert.equal(relativeDepth(Number.NaN, 20), null);

});
