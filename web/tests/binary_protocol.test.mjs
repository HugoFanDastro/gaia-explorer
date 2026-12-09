import test from "node:test";
import assert from "node:assert/strict";

import { createHash } from "node:crypto";

import {
    BINARY_PROTOCOL_VERSION,
    CATALOGUE_GENERATION_HEADER,
    CatalogueGenerationError,
    validateBinaryMetadata,
    validateBinaryContent,
    decodeFloat32LE,
    fetchCatalogueStream,
    verifyStreamContent
} from "../binary_protocol.js";


const GENERATION = "0123456789abcdef0123456789abcdef";


function makeStreams(count) {

    const sizes = {
        positions: count * 12,
        colors: count * 3,
        magnitudes: count * 4,
        kinematics: count * 16,
        scientific: count * 20,
        origins: count
    };

    return Object.fromEntries(
        Object.entries(sizes).map(([name, size]) => [
            name,
            {
                url: `/api/catalogue/${GENERATION}/${name}`,
                bytes: size,
                compressed_bytes: size === 0
                    ? 0
                    : Math.ceil(size / 2),
                content_sha256: "a".repeat(64),
                etag: "b".repeat(32)
            }
        ])
    );

}


function makeMetadata(count = 3) {

    return {

        binary_protocol_version: 1,

        catalogue_generation: GENERATION,

release: "DR3",

source_count: count,

        byte_order: "little",

        coordinate_unit: "pc",

        coordinate_frame: "ICRS",

        color_space: "sRGB",

        magnitude_type: "absolute_g_mag",

        dtype: "float32",

        components: ["x", "y", "z"],

        position_bytes: count * 12,

        color_dtype: "uint8",

        color_components: ["r", "g", "b"],

        color_bytes: count * 3,

        magnitude_dtype: "float32",

        magnitude_bytes: count * 4,

        kinematic_dtype: "float32",

        kinematic_components: [
            "vx_pc_year",
            "vy_pc_year",
            "vz_pc_year",
            "motion_status"
        ],

        kinematic_bytes: count * 16,

        scientific_dtype: "float32",

        scientific_components: [
            "distance_pc",
            "bp_rp",
            "parallax_snr",
            "proper_motion_available",
            "radial_velocity_available"
        ],

        scientific_bytes: count * 20,

        origin_dtype: "uint8",

        origin_bytes: count,

        origin_codes: [
            { code: 0, key: "unknown", label: "Origine inconnue" },
            { code: 1, key: "all_source_astrometry", label: "AGIS" },
            { code: 2, key: "gaia_source_environment", label: "Source Environment" },
            { code: 3, key: "non_single_star", label: "Non-single star" },
            { code: 4, key: "crowded_field_source", label: "Champ dense" }
        ],

        motion_complete_count: count,

        motion_partial_count: 0,

        motion_unavailable_count: 0,

        streams: makeStreams(count)

    };

}


test("version du protocole V1", () => {

    assert.equal(BINARY_PROTOCOL_VERSION, 1);

});


test("metadonnees valides", () => {

    assert.doesNotThrow(
        () => validateBinaryMetadata(makeMetadata())
    );

});


test("catalogue vide valide", () => {

    assert.doesNotThrow(
        () => validateBinaryMetadata(makeMetadata(0))
    );

});


test("catalogue de 372226 sources", () => {

    assert.doesNotThrow(
        () => validateBinaryMetadata(
            makeMetadata(372226)
        )
    );

});


const invalidFields = [

    ["binary_protocol_version", 2],

    ["binary_protocol_version", undefined],

    ["byte_order", "big"],

    ["coordinate_unit", "ly"],

    ["coordinate_frame", "galactic"],

    ["color_space", "linear"],

    ["magnitude_type", "apparent_g_mag"],

    ["dtype", "float64"],

    ["color_dtype", "float32"],

    ["magnitude_dtype", "float64"],

    ["kinematic_dtype", "float64"],

    ["scientific_dtype", "float64"],

    ["source_count", -1],

    ["source_count", 1.5],

    ["source_count", "3"],

    ["source_count", NaN],

    ["source_count", Infinity],

    ["source_count", true],

    ["position_bytes", 35],

    ["color_bytes", 10],

    ["magnitude_bytes", 13],

    ["kinematic_bytes", 49],

    ["scientific_bytes", 61],

    ["components", ["y", "x", "z"]],

    ["components", ["x", "y"]],

    ["components", null],

    ["color_components", ["b", "g", "r"]],

    [
        "kinematic_components",
        [
            "vy_pc_year",
            "vx_pc_year",
            "vz_pc_year",
            "motion_status"
        ]
    ],

    [
        "scientific_components",
        [
            "distance_pc",
            "parallax_snr",
            "bp_rp",
            "proper_motion_available",
            "radial_velocity_available"
        ]
    ],

    ["motion_complete_count", -1],

    ["motion_complete_count", 4],

    ["motion_complete_count", 2],

    ["motion_partial_count", 0.5],

    ["motion_unavailable_count", undefined]

];


for (const [field, value] of invalidFields) {

    test(
        `rejet metadonnees : ${field} = ${JSON.stringify(value)}`,
        () => {

            const metadata = makeMetadata();

            metadata[field] = value;

            assert.throws(
                () => validateBinaryMetadata(metadata)
            );

        }
    );

}


test("rejet taille non representable", () => {

    const metadata = makeMetadata(
        Number.MAX_SAFE_INTEGER
    );

    assert.throws(
        () => validateBinaryMetadata(metadata),
        /Taille de flux non representable/
    );

});


test("rejet metadonnees non objets", () => {

    for (const value of [
        null,
        undefined,
        [],
        42,
        "metadata"
    ]) {

        assert.throws(
            () => validateBinaryMetadata(value)
        );

    }

});


function makeFloatBuffer() {

    const values = [
        1,
        -2.5,
        0,
        -0,
        0.125,
        NaN,
        Infinity,
        -Infinity
    ];

    const buffer = new ArrayBuffer(
        values.length * 4
    );

    const view = new DataView(buffer);

    values.forEach((value, index) => {

        view.setFloat32(
            index * 4,
            value,
            true
        );

    });

    return { buffer, values };

}


test("decodage little-endian automatique", () => {

    const { buffer, values } = makeFloatBuffer();

    const decoded = decodeFloat32LE(buffer);

    assert.deepEqual(
        Array.from(decoded),
        values
    );

});


test("decodage portable explicite", () => {

    const { buffer, values } = makeFloatBuffer();

    const decoded = decodeFloat32LE(
        buffer,
        false
    );

    assert.deepEqual(
        Array.from(decoded),
        values
    );

    assert.notEqual(decoded.buffer, buffer);

});


test("chemin rapide sans copie", () => {

    const nativeLittleEndian = (
        new Uint8Array(
            new Uint16Array([1]).buffer
        )[0] === 1
    );

    if (!nativeLittleEndian) {

        return;

    }

    const { buffer, values } = makeFloatBuffer();

    const decoded = decodeFloat32LE(
        buffer,
        true
    );

    assert.equal(decoded.buffer, buffer);

    assert.deepEqual(
        Array.from(decoded),
        values
    );

});


test("decodage des octets de reference", () => {

    const buffer = new Uint8Array([
        0x00, 0x00, 0x80, 0x3f,
        0x00, 0x00, 0x20, 0xc0
    ]).buffer;

    assert.deepEqual(
        Array.from(decodeFloat32LE(buffer)),
        [1, -2.5]
    );

});


test("decodage buffer vide", () => {

    const decoded = decodeFloat32LE(
        new ArrayBuffer(0)
    );

    assert.equal(decoded.length, 0);

});


test("rejet tailles binaires invalides", () => {

    for (const size of [1, 2, 3, 5, 7]) {

        assert.throws(
            () => decodeFloat32LE(
                new ArrayBuffer(size)
            )
        );

    }

});


test("rejet types de buffers invalides", () => {

    for (const value of [
        null,
        undefined,
        [],
        {},
        new Uint8Array(4)
    ]) {

        assert.throws(
            () => decodeFloat32LE(value)
        );

    }

});

function makeBinaryContent() {

    return {

        positions: new Float32Array([
            1, 2, 3,
            -4, 5, 6
        ]),

        colors: new Uint8Array([
            255, 200, 150,
            0, 100, 255
        ]),

        magnitudes: new Float32Array([
            4.67,
            NaN
        ]),

        scientificData: new Float32Array([
            Math.sqrt(14), 0.82, 100, 1, 1,
            Math.sqrt(77), NaN, 20, 1, 0
        ]),

        sourceCount: 2

    };

}


function validateContent(data) {

    validateBinaryContent(
        data.positions,
        data.colors,
        data.magnitudes,
        data.scientificData,
        data.sourceCount
    );

}


test("contenu binaire valide", () => {

    assert.doesNotThrow(
        () => validateContent(makeBinaryContent())
    );

});


test("contenu binaire vide valide", () => {

    assert.doesNotThrow(
        () => validateBinaryContent(
            new Float32Array(0),
            new Uint8Array(0),
            new Float32Array(0),
            new Float32Array(0),
            0
        )
    );

});


test("valeurs photometriques manquantes conservees", () => {

    const data = makeBinaryContent();

    validateContent(data);

    assert.ok(Number.isNaN(data.magnitudes[1]));
    assert.ok(Number.isNaN(data.scientificData[6]));

});


test("magnitude et indice de couleur negatifs autorises", () => {

    const data = makeBinaryContent();

    data.magnitudes[0] = -5;
    data.scientificData[1] = -0.5;

    assert.doesNotThrow(
        () => validateContent(data)
    );

});


test("tolerance SNR Python et Float32", () => {

    const data = makeBinaryContent();

    data.scientificData[2] =
        Math.fround(10 - 1e-5);

    assert.doesNotThrow(
        () => validateContent(data)
    );

});


const corruptValues = [

    ["positions", 0, NaN, /Position non finie/],

    ["positions", 1, Infinity, /Position non finie/],

    ["positions", 2, -Infinity, /Position non finie/],

    ["magnitudes", 0, Infinity, /Magnitude invalide/],

    ["magnitudes", 1, -Infinity, /Magnitude invalide/],

    ["scientificData", 0, 0, /Distance invalide/],

    ["scientificData", 0, -1, /Distance invalide/],

    ["scientificData", 0, NaN, /Distance invalide/],

    ["scientificData", 0, Infinity, /Distance invalide/],

    ["scientificData", 1, Infinity, /Indice BP-RP invalide/],

    ["scientificData", 1, -Infinity, /Indice BP-RP invalide/],

    ["scientificData", 2, 9.99, /SNR parallaxe invalide/],

    ["scientificData", 2, NaN, /SNR parallaxe invalide/],

    ["scientificData", 2, Infinity, /SNR parallaxe invalide/],

    ["scientificData", 2, -1, /SNR parallaxe invalide/],

    ["scientificData", 3, 2, /Disponibilite MP invalide/],

    ["scientificData", 3, 0.5, /Disponibilite MP invalide/],

    ["scientificData", 3, NaN, /Disponibilite MP invalide/],

    ["scientificData", 4, -1, /Disponibilite VR invalide/],

    ["scientificData", 4, 0.5, /Disponibilite VR invalide/],

    ["scientificData", 4, NaN, /Disponibilite VR invalide/]

];


for (const [field, index, value, error] of corruptValues) {

    test(
        `rejet contenu : ${field}[${index}] = ${String(value)}`,
        () => {

            const data = makeBinaryContent();

            data[field][index] = value;

            assert.throws(
                () => validateContent(data),
                error
            );

        }
    );

}


const invalidDimensions = [

    ["positions", new Float32Array(5)],

    ["colors", new Uint8Array(7)],

    ["magnitudes", new Float32Array(1)],

    ["scientificData", new Float32Array(11)]

];


for (const [field, value] of invalidDimensions) {

    test(`rejet dimensions : ${field}`, () => {

        const data = makeBinaryContent();

        data[field] = value;

        assert.throws(
            () => validateContent(data),
            /Dimensions des tableaux binaires invalides/
        );

    });

}


const invalidTypes = [

    ["positions", new Float64Array(6)],

    ["colors", new Float32Array(6)],

    ["magnitudes", [4.67, NaN]],

    ["scientificData", new Float64Array(10)]

];


for (const [field, value] of invalidTypes) {

    test(`rejet type : ${field}`, () => {

        const data = makeBinaryContent();

        data[field] = value;

        assert.throws(
            () => validateContent(data),
            /Types des tableaux binaires invalides/
        );

    });

}


test("rejet nombres de sources invalides", () => {

    for (const count of [
        -1,
        1.5,
        NaN,
        Infinity,
        "2",
        true,
        Number.MAX_SAFE_INTEGER
    ]) {

        const data = makeBinaryContent();

        data.sourceCount = count;

        assert.throws(
            () => validateContent(data),
            /Nombre de sources invalide/
        );

    }

});


test("corruption detectee sur la derniere source", () => {

    const data = makeBinaryContent();

    data.positions[5] = Infinity;

    assert.throws(
        () => validateContent(data),
        /Position non finie : source 1/
    );

});


test("validation sans modification des tableaux", () => {

    const data = makeBinaryContent();

    const before = {

        positions: data.positions.slice(),

        colors: data.colors.slice(),

        magnitudes: data.magnitudes.slice(),

        scientificData: data.scientificData.slice()

    };

    validateContent(data);

    for (const field of Object.keys(before)) {

        assert.deepEqual(
            data[field],
            before[field]
        );

    }

});

const GENERATION_A = "a".repeat(32);
const GENERATION_B = "b".repeat(32);

async function freshGenerationModule(name) {
    return import(
        `../binary_protocol.js?generation_test=${name}`
    );
}

test("Generation : identifiant valide", async () => {
    const protocol = await freshGenerationModule("valid");

    protocol.validateCatalogueGeneration(GENERATION_A);
});

for (const [name, value] of [
    ["null", null],
    ["undefined", undefined],
    ["nombre", 123],
    ["vide", ""],
    ["trop court", "a".repeat(31)],
    ["trop long", "a".repeat(33)],
    ["majuscules", "A".repeat(32)],
    ["non hexadecimal", "z".repeat(32)],
    ["espace", "a".repeat(31) + " "]
]) {
    test(`Generation : identifiant invalide ${name}`, async () => {

        const protocol = await freshGenerationModule(
            "invalid-" + encodeURIComponent(name)
        );

        assert.throws(() => {
            protocol.validateCatalogueGeneration(value);
        });
    });
}

test("Generation : reponse compatible", async () => {

    const protocol = await freshGenerationModule("response-ok");

    const response = new Response(null, {
        headers: {
            "X-GAIA-Catalogue-Generation": GENERATION_A
        }
    });

    protocol.validateResponseGeneration(
        response,
        GENERATION_A
    );
});

test("Generation : reponse incompatible", async () => {

    const protocol = await freshGenerationModule("response-bad");

    const response = new Response(null, {
        headers: {
            "X-GAIA-Catalogue-Generation": GENERATION_B
        }
    });

    assert.throws(() => {
        protocol.validateResponseGeneration(
            response,
            GENERATION_A
        );
    });
});

test("Generation : en-tete absent", async () => {

    const protocol = await freshGenerationModule("missing-header");

    assert.throws(() => {
        protocol.validateResponseGeneration(
            new Response(null),
            GENERATION_A
        );
    });
});

test("Generation : initialisation valide", async () => {

    const protocol = await freshGenerationModule("init");

    protocol.setCatalogueGeneration(GENERATION_A);
});

test("Generation : initialisation repetee identique", async () => {

    const protocol = await freshGenerationModule("same");

    protocol.setCatalogueGeneration(GENERATION_A);
    protocol.setCatalogueGeneration(GENERATION_A);
});

test("Generation : changement interdit", async () => {

    const protocol = await freshGenerationModule("change");

    protocol.setCatalogueGeneration(GENERATION_A);

    assert.throws(() => {
        protocol.setCatalogueGeneration(GENERATION_B);
    });
});

test("Generation : initialisation invalide", async () => {

    const protocol = await freshGenerationModule("bad-init");

    assert.throws(() => {
        protocol.setCatalogueGeneration(null);
    });
});

test("Generation : requete avant initialisation", async () => {

    const protocol = await freshGenerationModule("uninitialized");

    await assert.rejects(
        protocol.fetchCatalogue("/api/source/0")
    );
});

test("Generation : transmission des options HTTP", async (t) => {

    const protocol = await freshGenerationModule("options");

    protocol.setCatalogueGeneration(GENERATION_A);

    const controller = new AbortController();

    const mockedFetch = t.mock.method(
        globalThis,
        "fetch",
        async (url, options) => {

            assert.equal(url, "/api/source/0");

            assert.equal(
                options.headers.get(
                    "X-GAIA-Catalogue-Generation"
                ),
                GENERATION_A
            );

            assert.equal(
                options.headers.get("Accept"),
                "application/json"
            );

            assert.equal(options.cache, "no-store");

            assert.equal(
                options.signal,
                controller.signal
            );

            return new Response("{}", {
                headers: {
                    "X-GAIA-Catalogue-Generation": GENERATION_A
                }
            });
        }
    );

    const response = await protocol.fetchCatalogue(
        "/api/source/0",
        {
            signal: controller.signal,
            headers: {
                "Accept": "application/json",
                "X-GAIA-Catalogue-Generation": GENERATION_B
            }
        }
    );

    assert.equal(response.status, 200);
    assert.equal(mockedFetch.mock.callCount(), 1);
});

for (const [name, status, generation] of [
    ["conflit HTTP 409", 409, GENERATION_B],
    ["generation differente", 200, GENERATION_B],
    ["generation absente", 200, null]
]) {
    test(`Generation : rejet ${name}`, async (t) => {

        const protocol = await freshGenerationModule(
            "reject-" + encodeURIComponent(name)
        );

        protocol.setCatalogueGeneration(GENERATION_A);

        t.mock.method(
            globalThis,
            "fetch",
            async () => new Response(null, {
                status,
                headers: generation === null ? {} : {
                    "X-GAIA-Catalogue-Generation": generation
                }
            })
        );

        await assert.rejects(
            protocol.fetchCatalogue("/api/source/0"),
            /Rechargez la page/
        );
    });
}

for (const status of [400, 404, 422, 503]) {

    test(`Generation : conservation HTTP ${status}`, async (t) => {

        const protocol = await freshGenerationModule(
            "http-" + status
        );

        protocol.setCatalogueGeneration(GENERATION_A);

        t.mock.method(
            globalThis,
            "fetch",
            async () => new Response(null, {
                status,
                headers: {
                    "X-GAIA-Catalogue-Generation": GENERATION_A
                }
            })
        );

        const response = await protocol.fetchCatalogue(
            "/api/search"
        );

        assert.equal(response.status, status);
    });
}

test("Generation : conservation des erreurs reseau", async (t) => {

    const protocol = await freshGenerationModule("network");

    protocol.setCatalogueGeneration(GENERATION_A);

    const error = new TypeError("Network error");

    t.mock.method(
        globalThis,
        "fetch",
        async () => {
            throw error;
        }
    );

    await assert.rejects(
        protocol.fetchCatalogue("/api/source/0"),
        received => received === error
    );
});

test("Generation : conservation des annulations", async (t) => {

    const protocol = await freshGenerationModule("abort");

    protocol.setCatalogueGeneration(GENERATION_A);

    const error = new DOMException(
        "Aborted",
        "AbortError"
    );

    t.mock.method(
        globalThis,
        "fetch",
        async () => {
            throw error;
        }
    );

    await assert.rejects(
        protocol.fetchCatalogue("/api/source/0"),
        received => received === error
    );
});

// Validation de la version du catalogue Gaia

for (const release of ["DR3", "DR4", "DR5"]) {

    test(`Version Gaia valide : ${release}`, () => {

        const metadata = makeMetadata();

        metadata.release = release;

        assert.doesNotThrow(
            () => validateBinaryMetadata(metadata)
        );

    });

}

const invalidReleases = [
    undefined,
    null,
    "",
    "Gaia DR3",
    "dr3",
    "DR0",
    "DR03",
    "DR-1",
    "DR3.5",
    "DR4 ",
    4,
    {}
];

for (const [index, release] of invalidReleases.entries()) {

    test(`Version Gaia invalide : cas ${index + 1}`, () => {

        const metadata = makeMetadata();

        metadata.release = release;

        assert.throws(
            () => validateBinaryMetadata(metadata),
            /Version du catalogue Gaia invalide/
        );

    });

}

// ============================================================
// FLUX DU CATALOGUE : TABLE, PROGRESSION, REPRISE, INTEGRITE
// ============================================================

function sha256Hex(bytes) {

    return createHash("sha256")
        .update(Buffer.from(bytes))
        .digest("hex");

}

test("flux : table absente refusee", () => {

    const metadata = makeMetadata();

    delete metadata.streams;

    assert.throws(
        () => validateBinaryMetadata(metadata),
        /Flux du catalogue absents/
    );

});

test("flux : flux manquant refuse", () => {

    const metadata = makeMetadata();

    delete metadata.streams.kinematics;

    assert.throws(
        () => validateBinaryMetadata(metadata),
        /Flux du catalogue incomplets/
    );

});

test("flux : adresse d'une autre generation refusee", () => {

    const metadata = makeMetadata();

    metadata.streams.positions.url =
        "/api/catalogue/" + "f".repeat(32) + "/positions";

    assert.throws(
        () => validateBinaryMetadata(metadata),
        /Adresse du flux positions invalide/
    );

});

test("flux : taille incoherente refusee", () => {

    const metadata = makeMetadata();

    metadata.streams.colors.bytes += 1;

    assert.throws(
        () => validateBinaryMetadata(metadata),
        /Taille du flux colors invalide/
    );

});

test("flux : empreinte invalide refusee", () => {

    const metadata = makeMetadata();

    metadata.streams.scientific.content_sha256 = "xyz";

    assert.throws(
        () => validateBinaryMetadata(metadata),
        /Empreinte du flux scientific invalide/
    );

});

test("flux : progression reelle jusqu'a la taille annoncee", async t => {

    const payload = new Uint8Array([1, 2, 3, 4, 5, 6]);

    const progress = [];

    t.mock.method(globalThis, "fetch", async () => new Response(
        payload,
        {
            status: 200,
            headers: { [CATALOGUE_GENERATION_HEADER]: GENERATION }
        }
    ));

    const buffer = await fetchCatalogueStream(
        `/api/catalogue/${GENERATION}/positions`,
        {
            generation: GENERATION,
            onProgress: (delta, cumulative) => progress.push(cumulative)
        }
    );

    assert.equal(buffer.byteLength, payload.byteLength);

    assert.equal(progress[progress.length - 1], payload.byteLength);

    assert.deepEqual(
        progress.slice().sort((a, b) => a - b),
        progress
    );

});

test("flux : une requete interrompue est retentee", async t => {

    const payload = new Uint8Array([7, 7, 7]);

    let calls = 0;

    t.mock.method(globalThis, "fetch", async () => {

        calls += 1;

        if (calls === 1) {
            throw new TypeError("reseau interrompu");
        }

        return new Response(
            payload,
            {
                status: 200,
                headers: { [CATALOGUE_GENERATION_HEADER]: GENERATION }
            }
        );

    });

    const buffer = await fetchCatalogueStream(
        `/api/catalogue/${GENERATION}/colors`,
        { generation: GENERATION }
    );

    assert.equal(calls, 2);

    assert.equal(buffer.byteLength, 3);

});

test("flux : un changement de generation n'est pas retente", async t => {

    let calls = 0;

    t.mock.method(globalThis, "fetch", async () => {

        calls += 1;

        return new Response("", { status: 404 });

    });

    await assert.rejects(
        fetchCatalogueStream(
            `/api/catalogue/${GENERATION}/positions`,
            { generation: GENERATION }
        ),
        error => error instanceof CatalogueGenerationError &&
            error.fatal === true
    );

    assert.equal(calls, 1);

});

test("flux : generation absente du corps refusee", async t => {

    t.mock.method(globalThis, "fetch", async () => new Response(
        new Uint8Array([1]),
        {
            status: 200,
            headers: {
                [CATALOGUE_GENERATION_HEADER]: "f".repeat(32)
            }
        }
    ));

    await assert.rejects(
        fetchCatalogueStream(
            `/api/catalogue/${GENERATION}/positions`,
            { generation: GENERATION }
        ),
        CatalogueGenerationError
    );

});

test("empreinte de flux conforme", async () => {

    const bytes = new Uint8Array([1, 2, 3, 4]);

    assert.equal(
        await verifyStreamContent(
            bytes.buffer,
            sha256Hex(bytes)
        ),
        true
    );

});

test("empreinte de flux differente refusee", async () => {

    await assert.rejects(
        verifyStreamContent(
            new Uint8Array([9]).buffer,
            "0".repeat(64)
        ),
        /corrompu/
    );

});

test("empreinte de flux mal formee refusee", async () => {

    await assert.rejects(
        verifyStreamContent(new Uint8Array([1]).buffer, "abc"),
        /Empreinte de flux invalide/
    );

});

test("flux : adresse hors catalogue refusee", async () => {

    await assert.rejects(
        fetchCatalogueStream(
            "/api/positions",
            { generation: GENERATION }
        ),
        /Adresse de flux invalide/
    );

});
