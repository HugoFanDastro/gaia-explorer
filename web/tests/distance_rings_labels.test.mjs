import test from "node:test";

import assert from "node:assert/strict";

import {
    LABEL_ANGLE_STEP,
    LABEL_PANEL_MARGIN,
    LABEL_PREFERRED_ANGLE,
    chooseLabelAngle,
    labelPenalty
} from "../distance_rings.js";

const VIEW = { width: 1440, height: 900 };

// Panneau temporel en bas de l'ecran, comme dans l'interface reelle.
const DOCK = { left: 320, right: 1120, top: 690, bottom: 890 };

test("penalite : un point libre ne coute rien", () => {

    assert.equal(labelPenalty({ x: 200, y: 200 }, [DOCK], VIEW), 0);
    assert.equal(labelPenalty({ x: 200, y: 200 }, [], VIEW), 0);

});

test("penalite : un point sous un panneau coute la surface recouverte", () => {

    const penalty = labelPenalty({ x: 700, y: 800 }, [DOCK], VIEW);

    assert.ok(penalty > 0);

});

test("penalite : un point hors de la fenetre est fortement penalise", () => {

    assert.ok(labelPenalty({ x: -40, y: 200 }, [DOCK], VIEW) >= 1e6);
    assert.ok(labelPenalty({ x: 200, y: 1200 }, [DOCK], VIEW) >= 1e6);
    assert.equal(labelPenalty(null, [DOCK], VIEW), Number.POSITIVE_INFINITY);

});

test("choix : l'angle prefere est garde quand il est libre", () => {

    const free = angle => ({ x: 300, y: 300 });

    assert.equal(
        chooseLabelAngle(free, [DOCK], VIEW),
        LABEL_PREFERRED_ANGLE
    );

});

test("choix : une etiquette masquee se deplace d'un pas au plus pres", () => {

    // Le point a l'angle prefere tombe sous le panneau ; le suivant est libre.
    const project = angle => {

        if (angle === LABEL_PREFERRED_ANGLE) {
            return { x: 700, y: 800 };
        }

        return { x: 700, y: 300 };

    };

    const chosen = chooseLabelAngle(project, [DOCK], VIEW);

    assert.notEqual(chosen, LABEL_PREFERRED_ANGLE);

    // Un seul pas d'ecart au maximum : l'etiquette reste pres de son repere.
    assert.ok(
        Math.abs(chosen - LABEL_PREFERRED_ANGLE) <= LABEL_ANGLE_STEP + 1e-9
    );

});

test("choix : sans emplacement libre, l'angle prefere revient", () => {

    const hidden = () => ({ x: 700, y: 800 });

    assert.equal(
        chooseLabelAngle(hidden, [DOCK], VIEW),
        LABEL_PREFERRED_ANGLE
    );

});

test("choix : un point derriere la camera est ignore", () => {

    const project = angle =>
        angle === LABEL_PREFERRED_ANGLE ? null : { x: 300, y: 300 };

    const chosen = chooseLabelAngle(project, [], VIEW);

    assert.notEqual(chosen, LABEL_PREFERRED_ANGLE);
    assert.ok(Number.isFinite(chosen));

});

test("la marge de panneau reste petite, pour ne pas vider la carte", () => {

    assert.ok(LABEL_PANEL_MARGIN >= 2 && LABEL_PANEL_MARGIN <= 12);

});
