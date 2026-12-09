export const BINARY_PROTOCOL_VERSION = 1;
export const CATALOGUE_GENERATION_HEADER =
    "X-GAIA-Catalogue-Generation";

//: Flux necessaires a la premiere image : geometrie et brillance des points.
//: Ils sont demandes en premier, avant tout le reste.
export const FIRST_FRAME_STREAMS = Object.freeze([
    "positions",
    "colors",
    "magnitudes"
]);

//: Flux que seuls les outils scientifiques lisent. Ils arrivent apres la
//: premiere image et sont verifies avant d'etre branches.
export const DEFERRED_STREAMS = Object.freeze([
    "kinematics",
    "scientific",
    "origins"
]);

export const STREAM_NAMES = Object.freeze([
    ...FIRST_FRAME_STREAMS,
    ...DEFERRED_STREAMS
]);

const STREAM_BYTES_FIELD = Object.freeze({
    positions: "position_bytes",
    colors: "color_bytes",
    magnitudes: "magnitude_bytes",
    kinematics: "kinematic_bytes",
    scientific: "scientific_bytes",
    origins: "origin_bytes"
});

export function validateCatalogueGeneration(generation) {

    if (
        typeof generation !== "string" ||
        generation.length !== 32 ||
        !/^[0-9a-f]{32}$/.test(generation)
    ) {
        throw new Error(
            "Identifiant de generation du catalogue invalide."
        );
    }
}

export function validateResponseGeneration(
    response,
    expectedGeneration
) {

    validateCatalogueGeneration(expectedGeneration);

    const actualGeneration = response.headers.get(
        CATALOGUE_GENERATION_HEADER
    );

    if (actualGeneration !== expectedGeneration) {

        throw new Error(
            "Generation du catalogue incompatible. " +
            "Rechargez la page."
        );
    }
}

const STREAMS = Object.freeze([

    {
        bytes: "position_bytes",
        dtype: "dtype",
        type: "float32",
        components: "components",
        names: ["x", "y", "z"],
        stride: 12
    },

    {
        bytes: "color_bytes",
        dtype: "color_dtype",
        type: "uint8",
        components: "color_components",
        names: ["r", "g", "b"],
        stride: 3
    },

    {
        bytes: "magnitude_bytes",
        dtype: "magnitude_dtype",
        type: "float32",
        stride: 4
    },

    {
        bytes: "kinematic_bytes",
        dtype: "kinematic_dtype",
        type: "float32",
        components: "kinematic_components",
        names: [
            "vx_pc_year",
            "vy_pc_year",
            "vz_pc_year",
            "motion_status"
        ],
        stride: 16
    },

    {
        bytes: "scientific_bytes",
        dtype: "scientific_dtype",
        type: "float32",
        components: "scientific_components",
        names: [
            "distance_pc",
            "bp_rp",
            "parallax_snr",
            "proper_motion_available",
            "radial_velocity_available"
        ],
        stride: 20
    },

    {
        bytes: "origin_bytes",
        dtype: "origin_dtype",
        type: "uint8",
        stride: 1
    }

]);


function requireEqual(actual, expected, field) {

    if (actual !== expected) {

        throw new Error(
            `Protocole binaire incompatible : ${field}`
        );

    }

}


function requireComponents(actual, expected, field) {

    if (
        !Array.isArray(actual) ||
        actual.length !== expected.length ||
        expected.some(
            (value, index) => actual[index] !== value
        )
    ) {

        throw new Error(
            `Composantes incompatibles : ${field}`
        );

    }

}


function validateStreamTable(metadata) {

    const table = metadata.streams;

    if (
        table === null ||
        typeof table !== "object" ||
        Array.isArray(table)
    ) {

        throw new Error("Flux du catalogue absents.");

    }

    validateCatalogueGeneration(metadata.catalogue_generation);

    if (
        Object.keys(table).length !== STREAM_NAMES.length ||
        STREAM_NAMES.some(name => !(name in table))
    ) {

        throw new Error("Flux du catalogue incomplets.");

    }

    for (const name of STREAM_NAMES) {

        const entry = table[name];

        if (
            entry === null ||
            typeof entry !== "object" ||
            Array.isArray(entry)
        ) {

            throw new Error(`Flux ${name} invalide.`);

        }

        // L'adresse est construite a partir de la generation annoncee : le
        // serveur ne peut pas renvoyer un client vers un autre catalogue.
        if (
            entry.url !==
            "/api/catalogue/" +
            metadata.catalogue_generation +
            "/" +
            name
        ) {

            throw new Error(`Adresse du flux ${name} invalide.`);

        }

        if (
            !Number.isSafeInteger(entry.bytes) ||
            entry.bytes < 0 ||
            entry.bytes !== metadata[STREAM_BYTES_FIELD[name]]
        ) {

            throw new Error(`Taille du flux ${name} invalide.`);

        }

        if (
            !Number.isSafeInteger(entry.compressed_bytes) ||
            entry.compressed_bytes < 0 ||
            entry.compressed_bytes > entry.bytes ||
            (entry.bytes > 0 && entry.compressed_bytes === 0)
        ) {

            throw new Error(
                `Taille compressee du flux ${name} invalide.`
            );

        }

        if (
            typeof entry.content_sha256 !== "string" ||
            !/^[0-9a-f]{64}$/.test(entry.content_sha256)
        ) {

            throw new Error(`Empreinte du flux ${name} invalide.`);

        }

    }

}


export function validateBinaryMetadata(metadata) {

    if (
        metadata === null ||
        typeof metadata !== "object" ||
        Array.isArray(metadata)
    ) {

        throw new Error("Metadonnees invalides.");

    }

    requireEqual(
        metadata.binary_protocol_version,
        BINARY_PROTOCOL_VERSION,
        "binary_protocol_version"
    );

        if (
        typeof metadata.release !== "string" ||
        !/^DR[1-9][0-9]*$/.test(metadata.release)
    ) {
        throw new Error(
            "Version du catalogue Gaia invalide."
        );
    }

    const count = metadata.source_count;

    if (
        !Number.isSafeInteger(count) ||
        count < 0
    ) {

        throw new Error("Nombre de sources invalide.");

    }

    requireEqual(
        metadata.byte_order,
        "little",
        "byte_order"
    );

    requireEqual(
        metadata.coordinate_unit,
        "pc",
        "coordinate_unit"
    );

    requireEqual(
        metadata.coordinate_frame,
        "ICRS",
        "coordinate_frame"
    );

    requireEqual(
        metadata.color_space,
        "sRGB",
        "color_space"
    );

    requireEqual(
        metadata.magnitude_type,
        "absolute_g_mag",
        "magnitude_type"
    );

    for (const stream of STREAMS) {

        requireEqual(
            metadata[stream.dtype],
            stream.type,
            stream.dtype
        );

        const expectedBytes = count * stream.stride;

        if (!Number.isSafeInteger(expectedBytes)) {

            throw new Error(
                "Taille de flux non representable."
            );

        }

        requireEqual(
            metadata[stream.bytes],
            expectedBytes,
            stream.bytes
        );

        if (stream.components) {

            requireComponents(
                metadata[stream.components],
                stream.names,
                stream.components
            );

        }

    }

    validateStreamTable(metadata);

    const counts = [

        metadata.motion_complete_count,
        metadata.motion_partial_count,
        metadata.motion_unavailable_count

    ];

    if (
        counts.some(
            value =>
                !Number.isSafeInteger(value) ||
                value < 0 ||
                value > count
        ) ||
        counts.reduce((a, b) => a + b, 0) !== count
    ) {

        throw new Error(
            "Effectifs cinematiques invalides."
        );

    }

}


const NATIVE_LITTLE_ENDIAN = (
    new Uint8Array(
        new Uint16Array([1]).buffer
    )[0] === 1
);


export function decodeFloat32LE(
    buffer,
    nativeLittleEndian = NATIVE_LITTLE_ENDIAN
) {

    if (
        !(buffer instanceof ArrayBuffer) ||
        buffer.byteLength % 4 !== 0
    ) {

        throw new Error(
            "Flux Float32 invalide."
        );

    }

    // Chemin rapide : aucune copie supplementaire.

    if (nativeLittleEndian) {

        return new Float32Array(buffer);

    }

    // Chemin portable : lecture explicite little-endian.

    const view = new DataView(buffer);

    const values = new Float32Array(
        buffer.byteLength / 4
    );

    for (let i = 0; i < values.length; i++) {

        values[i] = view.getFloat32(
            i * 4,
            true
        );

    }

    return values;

}

function requireSourceCount(sourceCount) {

    if (
        !Number.isSafeInteger(sourceCount) ||
        sourceCount < 0 ||
        !Number.isSafeInteger(sourceCount * 5)
    ) {

        throw new Error(
            "Nombre de sources invalide."
        );

    }

}


/**
 * Controles des flux de la premiere image : positions, couleurs, magnitudes.
 *
 * Ils s'executent avant le premier rendu, sur les seules donnees necessaires
 * pour le produire.
 */
export function validateCoreContent(
    positions,
    colors,
    magnitudes,
    sourceCount
) {

    requireSourceCount(sourceCount);

    if (
        !(positions instanceof Float32Array) ||
        !(colors instanceof Uint8Array) ||
        !(magnitudes instanceof Float32Array)
    ) {

        throw new Error(
            "Types des tableaux binaires invalides."
        );

    }

    if (
        positions.length !== sourceCount * 3 ||
        colors.length !== sourceCount * 3 ||
        magnitudes.length !== sourceCount
    ) {

        throw new Error(
            "Dimensions des tableaux binaires invalides."
        );

    }

    for (let i = 0; i < sourceCount; i++) {

        const p = i * 3;

        const x = positions[p];
        const y = positions[p + 1];
        const z = positions[p + 2];

        if (
            !Number.isFinite(x) ||
            !Number.isFinite(y) ||
            !Number.isFinite(z)
        ) {

            throw new Error(
                `Position non finie : source ${i}`
            );

        }

        const magnitude = magnitudes[i];

        if (
            !Number.isFinite(magnitude) &&
            !Number.isNaN(magnitude)
        ) {

            throw new Error(
                `Magnitude invalide : source ${i}`
            );

        }

    }

}


/**
 * Controles des proprietes scientifiques, executes a l'arrivee du flux
 * differe et avant de brancher les outils qui le lisent.
 */
export function validateDataContent(
    positions,
    scientificData,
    sourceCount
) {

    requireSourceCount(sourceCount);

    if (
        !(positions instanceof Float32Array) ||
        !(scientificData instanceof Float32Array)
    ) {

        throw new Error(
            "Types des tableaux binaires invalides."
        );

    }

    if (scientificData.length !== sourceCount * 5) {

        throw new Error(
            "Dimensions des tableaux binaires invalides."
        );

    }

    // Tolerance scientifique Python et arrondi Float32.
    const MIN_PARALLAX_SNR = Math.fround(10 - 1e-5);

    for (let i = 0; i < sourceCount; i++) {

        const s = i * 5;

        const distance = scientificData[s];
        const bpRp = scientificData[s + 1];
        const snr = scientificData[s + 2];

        const pmAvailable = scientificData[s + 3];
        const rvAvailable = scientificData[s + 4];

        if (
            !Number.isFinite(distance) ||
            distance <= 0
        ) {

            throw new Error(
                `Distance invalide : source ${i}`
            );

        }

        if (
            !Number.isFinite(bpRp) &&
            !Number.isNaN(bpRp)
        ) {

            throw new Error(
                `Indice BP-RP invalide : source ${i}`
            );

        }

        if (
            !Number.isFinite(snr) ||
            snr < MIN_PARALLAX_SNR
        ) {

            throw new Error(
                `SNR parallaxe invalide : source ${i}`
            );

        }

        if (
            pmAvailable !== 0 &&
            pmAvailable !== 1
        ) {

            throw new Error(
                `Disponibilite MP invalide : source ${i}`
            );

        }

        if (
            rvAvailable !== 0 &&
            rvAvailable !== 1
        ) {

            throw new Error(
                `Disponibilite VR invalide : source ${i}`
            );

        }

    }

}


/** Controle complet, conserve pour les appelants qui ont tout en main. */
export function validateBinaryContent(
    positions,
    colors,
    magnitudes,
    scientificData,
    sourceCount
) {

    validateCoreContent(
        positions,
        colors,
        magnitudes,
        sourceCount
    );

    validateDataContent(
        positions,
        scientificData,
        sourceCount
    );

}

let activeCatalogueGeneration = null;

export function setCatalogueGeneration(generation) {

    validateCatalogueGeneration(generation);

    if (
        activeCatalogueGeneration !== null &&
        activeCatalogueGeneration !== generation
    ) {
        throw new Error(
            "Changement de generation interdit. " +
            "Rechargez la page."
        );
    }

    activeCatalogueGeneration = generation;
}

export async function fetchCatalogue(
    url,
    options = {}
) {

    const generation = activeCatalogueGeneration;

    validateCatalogueGeneration(generation);

    const headers = new Headers(options.headers);

    headers.set(
        CATALOGUE_GENERATION_HEADER,
        generation
    );

    const response = await fetch(url, {
        ...options,
        headers,
        cache: "no-store"
    });

    if (response.status === 409) {

        throw new Error(
            "Le catalogue a ete actualise. " +
            "Rechargez la page."
        );
    }

    validateResponseGeneration(
        response,
        generation
    );

    return response;
}

export function validateApiResponse(
    response,
    notFoundMessage = "Ressource introuvable."
) {

    if (response.ok) {
        return response;
    }

    let message;

    switch (response.status) {

        case 400:
            message = "Requete invalide.";
            break;

        case 401:
        case 403:
            message = "Acces non autorise.";
            break;

        case 404:
            message = notFoundMessage;
            break;

        case 409:
            message =
                "Le catalogue a ete actualise. " +
                "Rechargez la page.";
            break;

        case 422:
            message = "Parametres de requete invalides.";
            break;

        case 429:
            message =
                "Trop de requetes. Reessayez plus tard.";
            break;

        case 503:
            message =
                "Service temporairement indisponible.";
            break;

        default:
            message = response.status >= 500
                ? "Erreur interne du serveur."
                : "Erreur HTTP.";

    }

    throw new Error(
        message + " (HTTP " + response.status + ")"
    );

}


export function formatApiError(error) {

    if (error instanceof TypeError) {

        return (
            "Erreur de communication ou de traitement : " +
            error.message
        );

    }

    if (error instanceof SyntaxError) {

        return "Reponse du serveur illisible.";

    }

    return error instanceof Error
        ? error.message
        : "Erreur inattendue.";

}


// ============================================================
// FLUX DU CATALOGUE : PROGRESSION, REPRISE, INTEGRITE
// ============================================================

/**
 * Erreur qui ne doit pas etre retentee : la generation demandee n'existe plus.
 * Reessayer ne peut pas reussir, il faut recharger la page.
 */
export class CatalogueGenerationError extends Error {

    constructor(message) {

        super(message);

        this.name = "CatalogueGenerationError";

        this.fatal = true;

    }

}


function delay(milliseconds) {

    return new Promise(resolve => setTimeout(resolve, milliseconds));

}


async function readBodyWithProgress(response, onProgress) {

    if (
        typeof onProgress !== "function" ||
        !response.body ||
        typeof response.body.getReader !== "function"
    ) {

        const buffer = await response.arrayBuffer();

        if (typeof onProgress === "function") {
            onProgress(buffer.byteLength, buffer.byteLength);
        }

        return buffer;

    }

    const reader = response.body.getReader();

    const chunks = [];

    let total = 0;

    for (;;) {

        const { done, value } = await reader.read();

        if (done) {
            break;
        }

        chunks.push(value);

        total += value.byteLength;

        // Le corps est deja decompresse par le navigateur : les octets
        // comptes sont ceux du catalogue, pas ceux du reseau.
        onProgress(value.byteLength, total);

    }

    const joined = new Uint8Array(total);

    let offset = 0;

    for (const chunk of chunks) {

        joined.set(chunk, offset);

        offset += chunk.byteLength;

    }

    return joined.buffer;

}


/**
 * Telecharge un flux adresse par generation.
 *
 * Le cache navigateur est utilise (`cache: "default"`) : l'URL contient la
 * generation, donc une reponse deja obtenue est encore valable. Une requete
 * interrompue est retentee une fois ; un changement de generation ne l'est
 * jamais, il demande un rechargement.
 */
export async function fetchCatalogueStream(url, options = {}) {

    if (
        typeof url !== "string" ||
        !url.startsWith("/api/catalogue/")
    ) {

        throw new TypeError("Adresse de flux invalide.");

    }

    const generation = options.generation ?? activeCatalogueGeneration;

    validateCatalogueGeneration(generation);

    const attempts = (
        Number.isInteger(options.attempts) &&
        options.attempts > 0
    )
        ? options.attempts
        : 2;

    let lastError = null;

    for (let attempt = 0; attempt < attempts; attempt++) {

        try {

            const headers = new Headers(options.headers);

            headers.set(
                CATALOGUE_GENERATION_HEADER,
                generation
            );

            const response = await fetch(url, {
                headers,
                cache: options.cache ?? "default"
            });

            if (
                response.status === 404 ||
                response.status === 409
            ) {

                throw new CatalogueGenerationError(
                    "Le catalogue a ete actualise. " +
                    "Rechargez la page."
                );

            }

            try {

                validateResponseGeneration(
                    response,
                    generation
                );

            } catch (error) {

                throw new CatalogueGenerationError(
                    error.message
                );

            }

            if (!response.ok) {

                throw new Error(
                    "Flux du catalogue indisponible " +
                    "(HTTP " + response.status + ")."
                );

            }

            return await readBodyWithProgress(
                response,
                options.onProgress
            );

        } catch (error) {

            lastError = error;

            if (error && error.fatal === true) {
                throw error;
            }

            if (attempt + 1 < attempts) {

                await delay(200 * (attempt + 1));

            }

        }

    }

    throw lastError ?? new Error(
        "Flux du catalogue indisponible."
    );

}


/**
 * Verifie l'empreinte du corps decompresse.
 *
 * Retourne `false` quand `crypto.subtle` n'est pas disponible (contexte non
 * securise) : la verification est alors impossible, pas echouee. Une empreinte
 * differente leve, sans possibilite de reprise.
 */
export async function verifyStreamContent(
    buffer,
    expectedSha256
) {

    if (
        typeof expectedSha256 !== "string" ||
        !/^[0-9a-f]{64}$/.test(expectedSha256)
    ) {

        throw new Error("Empreinte de flux invalide.");

    }

    const subtle = globalThis.crypto?.subtle;

    if (!subtle || typeof subtle.digest !== "function") {
        return false;
    }

    const digest = new Uint8Array(
        await subtle.digest("SHA-256", buffer)
    );

    let hexadecimal = "";

    for (const byte of digest) {
        hexadecimal += byte.toString(16).padStart(2, "0");
    }

    if (hexadecimal !== expectedSha256) {

        throw new Error(
            "Flux du catalogue corrompu : empreinte differente."
        );

    }

    return true;

}
