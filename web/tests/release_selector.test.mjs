/**
 * Release selector: behaviours that must hold even without a browser.
 *
 * The module touches the DOM only inside its functions, so it can be imported
 * in Node. The tests below stub the two globals it reads and check the three
 * outcomes that matter: no panel, another release, and a failed measurement.
 */

import test from "node:test";
import assert from "node:assert/strict";

import {
    setupReleaseSelector,
    loadOverdensityNote
} from "../release_selector.js";

function fakeElement() {

    return {
        textContent: "",
        children: [],
        append(...nodes) {
            this.children.push(...nodes);
        },
        replaceChildren(...nodes) {
            this.children = [...nodes];
        },
        setAttribute() {}
    };

}

test("sans panneau, le selecteur ne fait rien", () => {

    globalThis.document = {
        getElementById: () => null,
        createElement: () => fakeElement()
    };

    assert.equal(setupReleaseSelector(), null);

});

test("une autre release explique l'origine des mesures", async () => {

    const body = fakeElement();

    globalThis.document = {
        getElementById: id => (id === "overdensity-body" ? body : null),
        createElement: () => fakeElement()
    };

    await loadOverdensityNote("DR3");

    assert.match(body.textContent, /DR4/);

});

test("des mesures indisponibles sont annoncees, pas inventees", async () => {

    const body = fakeElement();

    globalThis.document = {
        getElementById: id => (id === "overdensity-body" ? body : null),
        createElement: () => fakeElement()
    };

    globalThis.fetch = async () => ({
        ok: false,
        status: 404,
        json: async () => ({ detail: "absentes" })
    });

    await loadOverdensityNote("DR4");

    assert.equal(body.children.length, 1);
    assert.match(body.children[0].textContent, /ERREUR/);

});
