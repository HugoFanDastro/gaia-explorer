
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { setupSelection } from "../selection.js";
import { setupSearch } from "../search.js";
import { setupRankings } from "../rankings.js";

import {
    setCatalogueGeneration,
    CATALOGUE_GENERATION_HEADER
} from "../binary_protocol.js";

const GENERATION = "a".repeat(32);

setCatalogueGeneration(GENERATION);


class FakeElement {

    constructor() {

        this.value = "";
        this.checked = false;
        this.disabled = false;
        this.hidden = false;
        this.textContent = "";
        this.children = [];
        this.listeners = new Map();
        this.dataset = {};
        this.attributes = new Map();
        this.classList = {
            toggle() {},
            add() {},
            remove() {}
        };
        this.clickCount = 0;

    }

        set innerHTML(value) {
        throw new Error("Unsafe DOM sink: innerHTML");
    }

    set outerHTML(value) {
        throw new Error("Unsafe DOM sink: outerHTML");
    }

    insertAdjacentHTML() {
        throw new Error("Unsafe DOM sink: insertAdjacentHTML");
    }

    addEventListener(type, callback) {

        this.listeners.set(type, callback);

    }

    async emit(type) {

        return this.listeners.get(type)?.({
            preventDefault() {}
        });

    }

    click() {

        this.clickCount++;

        return this.emit("click");

    }

    querySelector() {

        return this.button;

    }

    querySelectorAll() {

        return [];

    }

    contains() {

        return false;

    }

    setAttribute(name, value) {

        this.attributes.set(name, value);

    }

    getAttribute(name) {

        return this.attributes.get(name) ?? null;

    }

    appendChild(child) {

        this.children.push(child);

        return child;

    }

    append(...children) {

        this.children.push(...children);

    }

    replaceChildren(...children) {

        this.children = children;
        this.textContent = "";

    }

}


function createEnvironment(t) {

    const previousDocument = globalThis.document;
    const previousFetch = globalThis.fetch;

    const elements = new Map();

    function get(id) {

        if (!elements.has(id)) {

            elements.set(id, new FakeElement());

        }

        return elements.get(id);

    }

    const dispatched = [];

    globalThis.document = {

        getElementById: get,

        listeners: new Map(),

        addEventListener(type, callback) {

            this.listeners.set(type, callback);

        },

        dispatchEvent(event) {

            dispatched.push(event);

            return true;

        },

        createElement() {

            return new FakeElement();

        },

        createDocumentFragment() {

            return new FakeElement();

        }

    };

    t.after(() => {

        globalThis.document = previousDocument;
        globalThis.fetch = previousFetch;

    });

    get.dispatched = dispatched;

    return get;

}


function response(data, status = 200) {

    return new Response(JSON.stringify(data), {

        status,

        headers: {
            "Content-Type": "application/json",
            [CATALOGUE_GENERATION_HEADER]: GENERATION
        }

    });

}


function searchEnvironment(t, catalogueRelease = "DR3") {

    const get = createEnvironment(t);

    const form = get("search-form");

    form.button = new FakeElement();

    const selected = [];

    const selection = {

        async selectSource(index) {

            selected.push(index);

            return true;

        }

    };

    setupSearch(selection, catalogueRelease);

    return {

        get,
        form,
        selected,
        selection,

        async search(query, offline = false) {

            get("search-input").value = query;
            get("search-offline").checked = offline;

            await form.emit("submit");

            return get("search-status").textContent;

        }

    };

}


test("Recherche Gaia : selection et centrage", async t => {

    const env = searchEnvironment(t);

    globalThis.fetch = async (url, options) => {

        assert.equal(url, "/api/search?q=123");

        assert.equal(
    options.headers.get(CATALOGUE_GENERATION_HEADER),
    GENERATION
);

        assert.ok(options.signal instanceof AbortSignal);

        return response({ index: 42 });

    };

    const status = await env.search("123");

    assert.match(status, /Source trouvée/);
    assert.match(status, /Catalogue local/);

    assert.deepEqual(env.selected, [42]);

    assert.equal(
        env.get("center-source").clickCount, 1
    );

    assert.equal(env.form.button.disabled, false);

});


test("Recherche nominale connectee", async t => {

    const env = searchEnvironment(t);

    globalThis.fetch = async url => {

        assert.equal(
            url,
            "/api/search/name?q=Proxima%20Centauri&offline=false"
        );

        return response({
            status: "found",
            index: 17,
            from_cache: false
        });

    };

    const status = await env.search("Proxima Centauri");

    assert.match(status, /Source trouvée/);
    assert.match(status, /SIMBAD/);

    assert.deepEqual(env.selected, [17]);

});


test("Recherche nominale hors ligne", async t => {

    const env = searchEnvironment(t);

    globalThis.fetch = async url => {

        assert.match(url, /offline=true$/);

        return response({
            status: "found",
            index: 12,
            from_cache: true
        });

    };

    const status = await env.search("Proxima", true);

    assert.match(status, /Cache SIMBAD/);

    assert.deepEqual(env.selected, [12]);

});


test("Recherche hors ligne sans correspondance", async t => {

    const env = searchEnvironment(t);

    globalThis.fetch = async () => response({

        status: "offline_unavailable",
        index: null

    });

    const status = await env.search("Unknown", true);

    assert.match(status, /indisponible hors ligne/);

    assert.deepEqual(env.selected, []);

    assert.equal(env.form.button.disabled, false);

});


for (const [code, pattern] of [

    [404, /absente du catalogue/],
    [503, /SIMBAD indisponible/],
    [500, /HTTP 500/]

]) {

    test(`Recherche : erreur HTTP ${code}`, async t => {

        const env = searchEnvironment(t);

        globalThis.fetch = async () => response({}, code);

        const status = await env.search("Unknown");

        assert.match(status, pattern);

        assert.deepEqual(env.selected, []);

        assert.equal(env.form.button.disabled, false);

        assert.equal(
            env.get("center-source").clickCount, 0
        );

    });

}


test("Recherche : erreur reseau", async t => {

    const env = searchEnvironment(t);

    globalThis.fetch = async () => {

        throw new TypeError("Network failure");

    };

    const status = await env.search("123");

    assert.match(status, /ERREUR/);

    assert.doesNotMatch(status, /Recherche en cours/);

    assert.equal(env.form.button.disabled, false);

});


test("Recherche : timeout", async t => {

    const env = searchEnvironment(t);

    globalThis.fetch = async () => {

        throw new DOMException(
            "Timeout",
            "TimeoutError"
        );

    };

    const status = await env.search("123");

    assert.match(status, /Délai de recherche dépassé/);

    assert.equal(env.form.button.disabled, false);

    assert.deepEqual(env.selected, []);

});


test("Recherche : selection interrompue", async t => {

    const env = searchEnvironment(t);

    env.selection.selectSource = async () => false;

    globalThis.fetch = async () => response({

        index: 42

    });

    const status = await env.search("123");

    assert.match(status, /Sélection interrompue/);

    assert.equal(
        env.get("center-source").clickCount, 0
    );

    assert.equal(env.form.button.disabled, false);

});


test("Recherche : double soumission bloquee", async t => {

    const env = searchEnvironment(t);

    let calls = 0;
    let finish;

    globalThis.fetch = () => {

        calls++;

        return new Promise(resolve => {

            finish = resolve;

        });

    };

    const first = env.search("123");

    assert.equal(env.form.button.disabled, true);

    await env.search("456");

    assert.equal(calls, 1);

    finish(response({ index: 42 }));

    await first;

    assert.deepEqual(env.selected, [42]);

    assert.equal(env.form.button.disabled, false);

});


function rankingsEnvironment(t, catalogueRelease = "DR3") {

    const get = createEnvironment(t);

    const selected = [];

    get("rankings-panel").hidden = true;
    get("rankings-mode").value = "speed";
    get("rankings-limit").value = "10";

    const selection = {

        async selectSource(index) {

            selected.push(index);

            return true;

        }

    };

    setupRankings(selection, {}, catalogueRelease);

    return { get, selected, selection };

}


function rankingData() {

    return {

        count: 1,
        eligible_source_count: 100,

        results: [{

            source_id: "5853498713190525696",
            index: 42,
            speed_km_s: 32.4,
            closest_distance_ly: 3.12,
            closest_time_years: 26000

        }]

    };

}


test("Classement des vitesses", async t => {

    const env = rankingsEnvironment(t);

    globalThis.fetch = async url => {

        assert.equal(url, "/api/velocities?limit=10");

        return response(rankingData());

    };

    await env.get("rankings-mode").emit("change");

    assert.equal(
        env.get("rankings-horizon-row").hidden,
        true
    );

    assert.match(
        env.get("rankings-status").textContent,
        /1 resultats/
    );

    const fragment =
        env.get("rankings-results").children[0];

    const card = fragment.children[0];

    assert.match(
        card.children[0].textContent,
        /5853498713190525696/
    );

    assert.match(
        card.children[1].textContent,
        /km\/s/
    );

    const explore = card.children[2].children[0];

    await explore.click();

    assert.deepEqual(env.selected, [42]);

    assert.equal(
        env.get("center-source").clickCount, 1
    );

});


test("Classement des rencontres", async t => {

    const env = rankingsEnvironment(t);

    env.get("rankings-mode").value = "future";

    globalThis.fetch = async url => {

        assert.match(url, /^\/api\/encounters\?/);
        assert.match(url, /direction=future/);
        assert.match(url, /max_years=100000/);

        return response(rankingData());

    };

    await env.get("rankings-mode").emit("change");

    assert.equal(
        env.get("rankings-horizon-row").hidden,
        false
    );

    const card =
        env.get("rankings-results")
            .children[0].children[0];

    assert.match(
        card.children[1].textContent,
        /Distance minimale/
    );

    assert.equal(
        card.children[2].children.length, 2
    );

});


test("Classement : aucun resultat", async t => {

    const env = rankingsEnvironment(t);

    globalThis.fetch = async () => response({

        count: 0,
        eligible_source_count: 100,
        results: []

    });

    await env.get("rankings-mode").emit("change");

    assert.match(
        env.get("rankings-results").textContent,
        /Aucun resultat/
    );

});


test("Classement : erreur HTTP", async t => {

    const env = rankingsEnvironment(t);

    globalThis.fetch = async () => response({}, 500);

    await env.get("rankings-mode").emit("change");

    assert.match(
        env.get("rankings-status").textContent,
        /HTTP 500/
    );

});


test("Classement : resultat incoherent", async t => {

    const env = rankingsEnvironment(t);

    globalThis.fetch = async () => response({

        count: 2,
        results: []

    });

    await env.get("rankings-mode").emit("change");

    assert.match(
        env.get("rankings-status").textContent,
        /incoherent/
    );

});


test("Classement : requete obsolete ignoree", async t => {

    const env = rankingsEnvironment(t);

    const pending = [];

    globalThis.fetch = (url, options) => {

        return new Promise(resolve => {

            pending.push({
                resolve,
                signal: options.signal
            });

        });

    };

    const first =
        env.get("rankings-mode").emit("change");

    const second =
        env.get("rankings-limit").emit("change");

    assert.equal(pending.length, 2);

    assert.equal(pending[0].signal.aborted, true);
    assert.equal(pending[1].signal.aborted, false);

    pending[1].resolve(response(rankingData()));

    await second;

    const status =
        env.get("rankings-status").textContent;

    pending[0].resolve(response({

        count: 0,
        eligible_source_count: 100,
        results: []

    }));

    await first;

    assert.equal(
        env.get("rankings-status").textContent,
        status
    );

    assert.match(status, /1 resultats/);

});


function selectionEnvironment(t) {

    const get = createEnvironment(t);

    const scene = new THREE.Scene();

    const camera = new THREE.PerspectiveCamera(
        60, 1, 0.01, 2000
    );

    camera.position.set(0, 0, 10);

    const geometry = new THREE.BufferGeometry();

    geometry.setAttribute(
        "position",
        new THREE.Float32BufferAttribute([
            1, 2, 3,
            4, 5, 6
        ], 3)
    );

    const material = new THREE.PointsMaterial();

    const stars = new THREE.Points(
        geometry,
        material
    );

    scene.add(stars);
    scene.updateMatrixWorld(true);

    const renderer = {
        domElement: new FakeElement()
    };

    let controlUpdates = 0;

    const controls = {

        target: new THREE.Vector3(),

        update() {

            controlUpdates++;

        }

    };

    const navigation = {

        mode: null,

        setMode(mode) {

            this.mode = mode;

        },

        isFlightMode() {
            return false;
        },

        isLooking() {
            return false;
        }

    };

    const hrCalls = [];
    const distanceCalls = [];
    const trajectoryCalls = [];

    const hrDiagram = {

        setSelectedSource(value) {

            hrCalls.push(value);

        }

    };

    const distanceTool = {

        setSelectedSource(value) {

            distanceCalls.push(value);

        }

    };

    const trajectories = {

        setSelectedSource(value) {

            trajectoryCalls.push(value);

        }

    };

    const selection = setupSelection(
        scene,
        camera,
        renderer,
        controls,
        stars,
        navigation,
        hrDiagram,
        distanceTool,
        null,
        trajectories
    );

    const marker = scene.children.find(
        object => object.isMesh
    );

    t.after(() => {

        geometry.dispose();
        material.dispose();

        marker.geometry.dispose();
        marker.material.dispose();

    });

    return {

        get,
        scene,
        camera,
        controls,
        navigation,
        selection,
        marker,
        hrCalls,
        distanceCalls,
        trajectoryCalls,

        getControlUpdates() {

            return controlUpdates;

        }

    };

}


function sourceData(index) {

    return {

        index,
        source_id: String(123 + index),
        distance_pc: 3.74,
        distance_ly: 12.2,
        ra_deg: 45,
        dec_deg: 30,
        parallax_mas: 267,
        parallax_error_mas: 0.1,
        parallax_snr: 2670,
        apparent_g_mag: 8,
        absolute_g_mag: 10,
        bp_rp: 1.2,
        pmra_mas_yr: 100,
        pmdec_mas_yr: 200,
        radial_velocity_km_s: 30

    };

}

test("Selection : rejet des index invalides sans requete", async t => {

    const env = selectionEnvironment(t);

    let requests = 0;

    globalThis.fetch = async () => {
        requests++;
        throw new Error("Requete inattendue");
    };

    const invalidIndices = [
        -1,
        -100,
        2,
        1000000,
        0.5,
        1.5,
        NaN,
        Infinity,
        -Infinity,
        Number.MAX_SAFE_INTEGER + 1,
        "0",
        "1",
        "",
        "../metadata",
        "0?limit=1",
        "0#fragment",
        null,
        undefined,
        true,
        false,
        [],
        [0],
        {},
        0n
    ];

    for (const index of invalidIndices) {

        assert.equal(
            await env.selection.selectSource(index),
            false
        );

    }

    assert.equal(requests, 0);
    assert.equal(env.marker.visible, false);

    assert.deepEqual(env.hrCalls, []);
    assert.deepEqual(env.distanceCalls, []);
    assert.deepEqual(env.trajectoryCalls, []);

});


test("Selection : acceptation des bornes du catalogue", async t => {

    const env = selectionEnvironment(t);

    const requests = [];

    globalThis.fetch = async url => {

        requests.push(url);

        const index = Number(
            url.split("/").at(-1)
        );

        return response(sourceData(index));

    };

    assert.equal(
        await env.selection.selectSource(0),
        true
    );

    assert.equal(
        await env.selection.selectSource(1),
        true
    );

    assert.deepEqual(requests, [
        "/api/source/0",
        "/api/source/1"
    ]);

    assert.deepEqual(
        env.marker.position.toArray(),
        [4, 5, 6]
    );

});


test("Selection : index invalide pendant une requete valide", async t => {

    const env = selectionEnvironment(t);

    const requests = [];

    globalThis.fetch = (url, options) => {

        return new Promise(resolve => {

            requests.push({
                url,
                resolve,
                signal: options.signal
            });

        });

    };

    const pending = env.selection.selectSource(0);

    assert.equal(requests.length, 1);

    assert.equal(
        await env.selection.selectSource("../metadata"),
        false
    );

    assert.equal(requests.length, 1);

    assert.equal(
        requests[0].signal.aborted,
        false
    );

    requests[0].resolve(
        response(sourceData(0))
    );

    assert.equal(await pending, true);

    assert.equal(env.marker.visible, true);

    assert.deepEqual(
        env.marker.position.toArray(),
        [1, 2, 3]
    );

    assert.deepEqual(env.hrCalls, [null, 0]);

});


test("Selection : index invalide conserve la selection courante", async t => {

    const env = selectionEnvironment(t);

    let requests = 0;

    globalThis.fetch = async () => {

        requests++;

        return response(sourceData(1));

    };

    assert.equal(
        await env.selection.selectSource(1),
        true
    );

    assert.equal(
        await env.selection.selectSource(2),
        false
    );

    assert.equal(requests, 1);
    assert.equal(env.marker.visible, true);

    assert.deepEqual(
        env.marker.position.toArray(),
        [4, 5, 6]
    );

    assert.equal(
        env.get("center-source").disabled,
        false
    );

    assert.deepEqual(env.hrCalls, [null, 1]);

    assert.deepEqual(
        env.distanceCalls,
        [null, sourceData(1)]
    );

    assert.deepEqual(
        env.trajectoryCalls,
        [null, 1]
    );

});

test("Selection : chargement et position 3D", async t => {

    const env = selectionEnvironment(t);

    const data = sourceData(0);

    globalThis.fetch = async (url, options) => {

        assert.equal(url, "/api/source/0");

        assert.ok(
            options.signal instanceof AbortSignal
        );

        return response(data);

    };

    assert.equal(
        await env.selection.selectSource(0),
        true
    );

    assert.equal(env.marker.visible, true);

    assert.deepEqual(
        env.marker.position.toArray(),
        [1, 2, 3]
    );

    assert.equal(
        env.get("source-panel").hidden,
        false
    );

    assert.equal(
        env.get("center-source").disabled,
        false
    );

    assert.deepEqual(env.hrCalls, [null, 0]);

    assert.deepEqual(
        env.distanceCalls,
        [null, data]
    );

    assert.deepEqual(
        env.trajectoryCalls,
        [null, 0]
    );

    const firstRow =
        env.get("source-details").children[0];

    assert.equal(
        firstRow.children[0].textContent,
        "Identifiant Gaia"
    );

    assert.equal(
        firstRow.children[1].textContent,
        "123"
    );

});


test("Selection : centrage et conservation du decalage", async t => {

    const env = selectionEnvironment(t);

    globalThis.fetch = async () =>
        response(sourceData(1));

    await env.selection.selectSource(1);

    await env.get("center-source").click();

    assert.deepEqual(
        env.controls.target.toArray(),
        [4, 5, 6]
    );

    assert.deepEqual(
        env.camera.position.toArray(),
        [4, 5, 16]
    );

    assert.equal(env.navigation.mode, "orbit");

    assert.equal(env.getControlUpdates(), 1);

});


for (const [code, pattern] of [

    [404, /Source introuvable/],
    [500, /HTTP 500/]

]) {

    test(`Selection : erreur HTTP ${code}`, async t => {

        const env = selectionEnvironment(t);

        globalThis.fetch = async () =>
            response({}, code);

        assert.notEqual(
            await env.selection.selectSource(0),
            true
        );

        assert.equal(env.marker.visible, false);

        assert.equal(
            env.get("center-source").disabled,
            true
        );

        assert.match(
            env.get("source-details").textContent,
            pattern
        );

        assert.deepEqual(env.hrCalls, [null]);

        assert.deepEqual(
            env.distanceCalls,
            [null]
        );

    });

}


test("Selection : erreur reseau", async t => {

    const env = selectionEnvironment(t);

    globalThis.fetch = async () => {

        throw new TypeError("Network failure");

    };

    await env.selection.selectSource(0);

    assert.match(
        env.get("source-details").textContent,
        /ERREUR/
    );

    assert.equal(env.marker.visible, false);

    assert.equal(
        env.get("center-source").disabled,
        true
    );

});


test("Selection : timeout", async t => {

    const env = selectionEnvironment(t);

    globalThis.fetch = async () => {

        throw new DOMException(
            "Timeout",
            "TimeoutError"
        );

    };

    await env.selection.selectSource(0);

    assert.match(
        env.get("source-details").textContent,
        /Delai de chargement/
    );

    assert.equal(env.marker.visible, false);

    assert.equal(
        env.get("center-source").disabled,
        true
    );

});


test("Selection : index incoherent", async t => {

    const env = selectionEnvironment(t);

    globalThis.fetch = async () =>
        response(sourceData(1));

    await env.selection.selectSource(0);

    assert.match(
        env.get("source-details").textContent,
        /Index incoherent/
    );

    assert.equal(env.marker.visible, false);

    assert.deepEqual(env.hrCalls, [null]);

});


test("Selection : fermeture et nettoyage", async t => {

    const env = selectionEnvironment(t);

    globalThis.fetch = async () =>
        response(sourceData(0));

    await env.selection.selectSource(0);

    await env.get("close-source").click();

    assert.equal(env.marker.visible, false);

    assert.equal(
        env.get("source-panel").hidden,
        true
    );

    assert.equal(
        env.get("center-source").disabled,
        true
    );

    assert.deepEqual(
        env.hrCalls,
        [null, 0, null]
    );

    assert.equal(
        env.distanceCalls.at(-1),
        null
    );

    assert.deepEqual(
        env.trajectoryCalls,
        [null, 0, null]
    );

});


test("Selection : reponse obsolete ignoree", async t => {

    const env = selectionEnvironment(t);

    const pending = [];

    globalThis.fetch = (url, options) => {

        return new Promise(resolve => {

            pending.push({
                resolve,
                signal: options.signal
            });

        });

    };

    const first = env.selection.selectSource(0);

    const second = env.selection.selectSource(1);

    assert.equal(pending.length, 2);

    assert.equal(
        pending[0].signal.aborted,
        true
    );

    assert.equal(
        pending[1].signal.aborted,
        false
    );

    pending[1].resolve(
        response(sourceData(1))
    );

    assert.equal(await second, true);

    pending[0].resolve(
        response(sourceData(0))
    );

    assert.notEqual(await first, true);

    assert.deepEqual(
        env.marker.position.toArray(),
        [4, 5, 6]
    );

    assert.deepEqual(
        env.hrCalls,
        [null, null, 1]
    );

    assert.equal(env.marker.visible, true);

});


test("Selection : fermeture pendant chargement", async t => {

    const env = selectionEnvironment(t);

    let finish;
    let signal;

    globalThis.fetch = (url, options) => {

        signal = options.signal;

        return new Promise(resolve => {

            finish = resolve;

        });

    };

    const pending = env.selection.selectSource(0);

    await env.get("close-source").click();

    assert.equal(signal.aborted, true);

    finish(response(sourceData(0)));

    assert.notEqual(await pending, true);

    assert.equal(env.marker.visible, false);

    assert.equal(
        env.get("source-panel").hidden,
        true
    );

    assert.equal(
        env.get("center-source").disabled,
        true
    );

    assert.deepEqual(
        env.hrCalls,
        [null, null]
    );

});


// Compatibilite multiversions du catalogue Gaia

for (const [label, query] of [

    ["identifiant numerique", "5853498713190525696"],

    ["identifiant prefixe", "Gaia DR4 5853498713190525696"],

    ["prefixe minuscule", "gaia dr4 5853498713190525696"]

]) {

    test(`Recherche DR4 : ${label}`, async t => {

        const env = searchEnvironment(t, "DR4");

        let requests = 0;

        globalThis.fetch = async (url, options) => {

            requests++;

            assert.equal(
                url,
                "/api/search?q=5853498713190525696"
            );

            assert.equal(
                options.headers.get(
                    CATALOGUE_GENERATION_HEADER
                ),
                GENERATION
            );

            assert.ok(
                options.signal instanceof AbortSignal
            );

            return response({ index: 42 });

        };

        const status = await env.search(query);

        assert.match(status, /Source trouvée/);

        assert.match(status, /Catalogue local/);

        assert.deepEqual(env.selected, [42]);

        assert.equal(requests, 1);

        assert.equal(
            env.get("center-source").clickCount,
            1
        );

        assert.equal(
            env.form.button.disabled,
            false
        );

    });

}


for (const [activeRelease, requestedRelease] of [

    ["DR4", "DR3"],

    ["DR3", "DR4"]

]) {

    test(
        `Recherche ${activeRelease} : refus identifiant ${requestedRelease}`,
        async t => {

            const env = searchEnvironment(
                t,
                activeRelease
            );

            let requests = 0;

            globalThis.fetch = async () => {

                requests++;

                throw new Error(
                    "Aucune requete ne doit etre envoyee."
                );

            };

            const status = await env.search(
                `Gaia ${requestedRelease} 5853498713190525696`
            );

            assert.match(status, /incompatible/);

            assert.ok(
                status.includes(
                    `Gaia ${requestedRelease}`
                )
            );

            assert.ok(
                status.includes(
                    `catalogue actif ${activeRelease}`
                )
            );

            assert.equal(requests, 0);

            assert.deepEqual(env.selected, []);

            assert.equal(
                env.get("center-source").clickCount,
                0
            );

            assert.equal(
                env.form.button.disabled,
                false
            );

        }
    );

}


for (const [apiStatus, expectedMessage] of [

    [
        "no_gaia_dr4",
        "Objet connu, mais sans correspondance Gaia DR4."
    ],

    [
        "ambiguous",
        "Plusieurs correspondances Gaia possibles : choisissez une source."
    ]

]) {

    test(`Recherche DR4 : statut ${apiStatus}`, async t => {

        const env = searchEnvironment(t, "DR4");

        let requests = 0;

        globalThis.fetch = async url => {

            requests++;

            assert.equal(
                url,
                "/api/search/name?q=Unknown&offline=false"
            );

            return response({

                status: apiStatus,

                index: null

            });

        };

        const status = await env.search("Unknown");

        assert.equal(status, expectedMessage);

        assert.equal(requests, 1);

        assert.deepEqual(env.selected, []);

        assert.equal(
            env.get("center-source").clickCount,
            0
        );

        assert.equal(
            env.form.button.disabled,
            false
        );

    });

}


for (const release of ["DR3", "DR4"]) {

    test(`Classement : libelle dynamique ${release}`, async t => {

        const env = rankingsEnvironment(t, release);

        globalThis.fetch = async url => {

            assert.equal(
                url,
                "/api/velocities?limit=10"
            );

            return response({

                ...rankingData(),

                release

            });

        };

        await env.get("rankings-mode").emit("change");

        const card =
            env.get("rankings-results")
                .children[0].children[0];

        assert.equal(

            card.children[0].textContent,

            `#1 - Gaia ${release} 5853498713190525696`

        );

        assert.match(
            card.children[1].textContent,
            /km\/s/
        );

        const explore =
            card.children[2].children[0];

        await explore.click();

        assert.deepEqual(env.selected, [42]);

        assert.equal(
            env.get("center-source").clickCount,
            1
        );

    });

}

// Securite DOM et encodage des requetes

const DOM_TEST_PAYLOAD =
    "<strong>GAIA_DOM_TEST</strong>";


test("Securite : encodage de la recherche nominale", async t => {

    const env = searchEnvironment(t);

    const query =
        "Gaia & offline=true # ? + % <test> é";

    let requestedUrl;
    let calls = 0;

    globalThis.fetch = async url => {

        calls++;
        requestedUrl = new URL(
            url,
            "http://localhost"
        );

        return response({
            status: "offline_unavailable",
            index: null
        });

    };

    await env.search(query, true);

    assert.equal(calls, 1);

    assert.equal(
        requestedUrl.pathname,
        "/api/search/name"
    );

    assert.equal(
        requestedUrl.searchParams.get("q"),
        query
    );

    assert.deepEqual(
        requestedUrl.searchParams.getAll("offline"),
        ["true"]
    );

    assert.equal(requestedUrl.hash, "");

    assert.equal(
        [...requestedUrl.searchParams.keys()].length,
        2
    );

    assert.deepEqual(env.selected, []);

});


test("Securite DOM : identifiant de source affiche comme texte", async t => {

    const env = selectionEnvironment(t);

    const data = sourceData(0);

    data.source_id = DOM_TEST_PAYLOAD;

    globalThis.fetch = async () => response(data);

    assert.equal(
        await env.selection.selectSource(0),
        true
    );

    const firstRow =
        env.get("source-details").children[0];

    const value = firstRow.children[1];

    assert.equal(
        value.textContent,
        DOM_TEST_PAYLOAD
    );

    assert.equal(value.children.length, 0);

});


test("Securite DOM : classement affiche comme texte", async t => {

    const env = rankingsEnvironment(t);

    const data = rankingData();

    data.results[0].source_id = DOM_TEST_PAYLOAD;

    globalThis.fetch = async () => response(data);

    await env.get("rankings-mode").emit("change");

    const fragment =
        env.get("rankings-results").children[0];

    const card = fragment.children[0];

    const title = card.children[0];

    assert.ok(
        title.textContent.includes(DOM_TEST_PAYLOAD)
    );

    assert.equal(title.children.length, 0);

});


test("Securite DOM : erreur de recherche affichee comme texte", async t => {

    const env = searchEnvironment(t);

    globalThis.fetch = async () => {

        throw new TypeError(DOM_TEST_PAYLOAD);

    };

    const status = await env.search("123");

    assert.ok(status.includes(DOM_TEST_PAYLOAD));

    assert.equal(
        env.get("search-status").children.length,
        0
    );

    assert.deepEqual(env.selected, []);

});


test("Securite DOM : erreur de selection affichee comme texte", async t => {

    const env = selectionEnvironment(t);

    globalThis.fetch = async () => {

        throw new TypeError(DOM_TEST_PAYLOAD);

    };

    assert.notEqual(
        await env.selection.selectSource(0),
        true
    );

    const details = env.get("source-details");

    assert.ok(
        details.textContent.includes(DOM_TEST_PAYLOAD)
    );

    assert.equal(details.children.length, 0);

    assert.equal(env.marker.visible, false);

});


test("Securite DOM : erreur de classement affichee comme texte", async t => {

    const env = rankingsEnvironment(t);

    globalThis.fetch = async () => {

        throw new TypeError(DOM_TEST_PAYLOAD);

    };

    await env.get("rankings-mode").emit("change");

    const status = env.get("rankings-status");

    assert.ok(
        status.textContent.includes(DOM_TEST_PAYLOAD)
    );

    assert.equal(status.children.length, 0);

});


test("Autocompletion locale : propose sans selectionner", async t => {

    const env = searchEnvironment(t);

    const queries = [];

    globalThis.fetch = async url => {

        assert.equal(
            String(url).startsWith("/api/search/suggest?q=barn"),
            true
        );

        queries.push(String(url));

        return response({
            status: "ok",
            local_only: true,
            notice: "Suggestions locales.",
            count: 1,
            candidates: [
                {
                    gaia_id: "4472832130942575872",
                    index: 7,
                    label: "Barnard's Star",
                    match: "prefix",
                    origin: "cache",
                    alias: null
                }
            ]
        });

    };

    const input = env.get("search-input");

    input.value = "barn";

    await input.emit("input");

    await new Promise(resolve => setTimeout(resolve, 260));

    assert.deepEqual(env.selected, []);

    const chips = env.get("search-suggestions");

    assert.equal(chips.hidden, false);

    // Une puce, plus la note qui rappelle la couverture locale.
    assert.equal(chips.children.length, 2);

    assert.equal(
        chips.children[0].children[0].textContent,
        "Barnard's Star"
    );

    assert.match(
        chips.children[0].getAttribute("aria-label"),
        /Barnard's Star/
    );

    await chips.children[0].click();

    assert.deepEqual(env.selected, [7]);

    assert.equal(env.get("center-source").clickCount, 1);

    assert.equal(chips.hidden, true);

    assert.equal(queries.length, 1);

});


test("Autocompletion : un identifiant Gaia ne declenche rien", async t => {

    const env = searchEnvironment(t);

    let calls = 0;

    globalThis.fetch = async () => {

        calls++;

        return response({});

    };

    const input = env.get("search-input");

    input.value = "4472832130942575872";

    await input.emit("input");

    await new Promise(resolve => setTimeout(resolve, 260));

    assert.equal(calls, 0);

    assert.equal(env.get("search-suggestions").hidden, true);

});
