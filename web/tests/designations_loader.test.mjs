import test from "node:test";
import assert from "node:assert/strict";

import { createDesignationLoader } from "../designations_loader.js";

/**
 * DA-R05 : la recuperation des designations ne doit jamais contaminer la
 * fiche d'une autre etoile, et une source deja consultee n'est pas redemandee.
 */

function deferred() {

    let resolve;
    let reject;

    const promise = new Promise((res, rej) => {
        resolve = res;
        reject = rej;
    });

    return { promise, resolve, reject };

}

test("Designations : une reponse tardive est ignoree", async () => {

    const first = deferred();
    const second = deferred();

    const calls = [first, second];

    let index = 0;

    const loader = createDesignationLoader(() => {
        return calls[index++].promise;
    });

    const slow = loader.load(0);
    const fast = loader.load(1);

    second.resolve({ index: 1, status: "ok", designations: [] });

    const fastResult = await fast;

    assert.equal(fastResult.stale, false);
    assert.equal(fastResult.response.index, 1);

    first.resolve({ index: 0, status: "ok", designations: [] });

    const slowResult = await slow;

    assert.equal(slowResult.stale, true);
    assert.equal(slowResult.response, null);

});

test("Designations : une source deja chargee n'est pas redemandee", async () => {

    let calls = 0;

    const loader = createDesignationLoader(async () => {
        calls++;
        return { index: 2, status: "ok", designations: [] };
    });

    const first = await loader.load(2);
    const second = await loader.load(2);

    assert.equal(calls, 1);
    assert.equal(first.fromMemory, false);
    assert.equal(second.fromMemory, true);
    assert.equal(second.response.index, 2);

});

test("Designations : refresh force une nouvelle requete", async () => {

    let calls = 0;

    const loader = createDesignationLoader(async () => {
        calls++;
        return { index: 3, status: "ok", designations: [] };
    });

    await loader.load(3);
    await loader.load(3, { refresh: true });

    assert.equal(calls, 2);

});

test("Designations : hors ligne et en ligne ont des caches distincts", async () => {

    const seen = [];

    const loader = createDesignationLoader(async (index, settings) => {
        seen.push(settings.offline);
        return { index, status: "ok", designations: [] };
    });

    await loader.load(4);
    await loader.load(4, { offline: true });

    assert.deepEqual(seen, [false, true]);
    assert.equal(loader.memory.size, 2);

});

test("Designations : annuler invalide la reponse en vol", async () => {

    const pending = deferred();

    const loader = createDesignationLoader(() => pending.promise);

    const promise = loader.load(5);

    loader.cancel();

    pending.resolve({ index: 5, status: "ok", designations: [] });

    const result = await promise;

    assert.equal(result.stale, true);
    assert.equal(result.response, null);

});

test("Designations : une erreur du chargement courant remonte", async () => {

    const failing = deferred();

    const loader = createDesignationLoader(() => failing.promise);

    const promise = loader.load(6);

    failing.reject(new Error("reseau"));

    await assert.rejects(promise, /reseau/);

});

test("Designations : une erreur d'un chargement perime est ignoree", async () => {

    const failing = deferred();

    const loader = createDesignationLoader(() => failing.promise);

    const stale = loader.load(8);

    loader.cancel();

    failing.reject(new Error("reseau"));

    const result = await stale;

    assert.equal(result.stale, true);

});

test("Designations : le cache memoire peut etre vide par source", async () => {

    let calls = 0;

    const loader = createDesignationLoader(async index => {
        calls++;
        return { index, status: "ok", designations: [] };
    });

    await loader.load(9);
    loader.clear(9);
    await loader.load(9);

    assert.equal(calls, 2);

});
