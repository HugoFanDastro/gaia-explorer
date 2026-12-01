
import * as THREE from "three";

import {
    OrbitControls
} from "three/addons/controls/OrbitControls.js";
import {
    configureTimeScience
} from "./time_science.js";
import { setupSelection } from "./selection.js";
import { setupSearch } from "./search.js";
import { setupNavigation } from "./navigation.js";
import { createStellarMaterial } from "./stellar_material.js?v=2";
import { setupPhotometricControls } from "./photometric_controls.js";
import { setupScientificFilters } from "./scientific_filters.js";
import { setupHRDiagram } from "./hr_diagram.js";
import { setupDistanceTool } from "./distance_tool.js";
import { decodeKinematicData } from "./kinematic_data.js";
import {
    validateBinaryMetadata,
    decodeFloat32LE,
    validateBinaryContent,
    validateCatalogueGeneration,
    validateResponseGeneration,
    setCatalogueGeneration
} from "./binary_protocol.js";
import { setupTimeController } from "./time_controller.js";
import { setupTrajectories } from "./trajectories.js";
import { setupRankings } from "./rankings.js";

async function main() {

    const start = performance.now();

    const scene = new THREE.Scene();

    scene.background = new THREE.Color(0x03050b);

    const camera = new THREE.PerspectiveCamera(
        60,
        window.innerWidth / window.innerHeight,
        0.01,
        2000
    );

    camera.position.set(150, 100, 150);

    const renderer = new THREE.WebGLRenderer({
        antialias: false,
        powerPreference: "high-performance"
    });

    renderer.setPixelRatio(
        Math.min(window.devicePixelRatio, 1.5)
    );

    renderer.setSize(
        window.innerWidth,
        window.innerHeight
    );

    renderer.domElement.setAttribute("role", "img");
    renderer.domElement.setAttribute(
        "aria-label",
        "Vue tridimensionnelle du voisinage solaire"
    );
    renderer.domElement.setAttribute(
        "aria-describedby",
        "scene-description"
    );

    document.body.appendChild(renderer.domElement);

    let contextLost = false;

    let clockResetPending = false;

    let catalogueReady = false;

    let contextRecoveryTimer = null;

const statusElement =
    document.getElementById("status");

renderer.domElement.addEventListener(
    "webglcontextlost",
    event => {

        event.preventDefault();

        contextLost = true;

        statusElement.textContent =
            "Contexte graphique perdu. Restauration en cours...";

        document.getElementById("fps").textContent =
            "FPS : suspendus";

        clearTimeout(contextRecoveryTimer);

        contextRecoveryTimer = setTimeout(() => {

            if (contextLost) {

                statusElement.textContent =
                    "Contexte graphique indisponible. " +
                    "Rechargez la page si le probleme persiste.";

            }

        }, 10000);

    }
);

renderer.domElement.addEventListener(
    "webglcontextrestored",
    () => {

        contextLost = false;

clockResetPending = true;

clearTimeout(contextRecoveryTimer);

        contextRecoveryTimer = null;

        statusElement.textContent = catalogueReady
            ? "Catalogue charge"
            : "Chargement du catalogue...";

    }
);

    const controls = new OrbitControls(
        camera,
        renderer.domElement
    );

    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.minDistance = 0.1;
    controls.maxDistance = 600;

    // Acquisition locale des donnees

    const [
    metadataResponse,
    positionsResponse,
    colorsResponse,
    magnitudesResponse,
    scientificResponse,
kinematicResponse
] = await Promise.all([

    fetch("/api/metadata"),

    fetch("/api/positions"),

    fetch("/api/colors"),

    fetch("/api/magnitudes"),

    fetch("/api/scientific"),
fetch("/api/kinematics")

]);

    if (
    !metadataResponse.ok ||
    !positionsResponse.ok ||
    !colorsResponse.ok ||
    !magnitudesResponse.ok ||
    !scientificResponse.ok ||
!kinematicResponse.ok
) {

    throw new Error(
        "Erreur de chargement API"
    );

}

    const metadata = await metadataResponse.json();
    validateBinaryMetadata(metadata);

    const generation = metadata.catalogue_generation;

validateCatalogueGeneration(generation);

for (const response of [
    metadataResponse,
    positionsResponse,
    colorsResponse,
    magnitudesResponse,
    scientificResponse,
    kinematicResponse
]) {
    validateResponseGeneration(
        response,
        generation
    );
}

    const kinematicBuffer =
    await kinematicResponse.arrayBuffer();

if (
        kinematicBuffer.byteLength !==
        metadata.kinematic_bytes
) {

    throw new Error(
        "Metadonnees cinematiques incoherentes."
    );

}

const kinematicData = decodeKinematicData(
    kinematicBuffer,
    metadata.source_count
);

if (
    kinematicData.counts.complete !==
        metadata.motion_complete_count ||

    kinematicData.counts.partial !==
        metadata.motion_partial_count ||

    kinematicData.counts.unavailable !==
        metadata.motion_unavailable_count
) {

    throw new Error(
        "Effectifs cinematiques incoherents."
    );

}

    const buffer = await positionsResponse.arrayBuffer();
    const colorBuffer = await colorsResponse.arrayBuffer();

    const magnitudeBuffer =
    await magnitudesResponse.arrayBuffer();

    const scientificBuffer =
    await scientificResponse.arrayBuffer();

if (
    scientificBuffer.byteLength !==
        metadata.scientific_bytes ||

    scientificBuffer.byteLength !==
        metadata.source_count * 5 * 4
) {

    throw new Error(
        "Taille des donnees scientifiques incorrecte."
    );

}

const scientificData =
    decodeFloat32LE(scientificBuffer);

if (
    magnitudeBuffer.byteLength !==
    metadata.magnitude_bytes ||

    magnitudeBuffer.byteLength !==
    metadata.source_count * 4
) {

    throw new Error(
        "Taille des magnitudes incorrecte"
    );

}

const magnitudes =
    decodeFloat32LE(magnitudeBuffer);

    if (buffer.byteLength !== metadata.position_bytes) {
        throw new Error("Taille des positions incorrecte");
    }

    if (
        colorBuffer.byteLength !== metadata.color_bytes ||
        colorBuffer.byteLength !== metadata.source_count * 3
    ) {
        throw new Error("Taille des couleurs incorrecte");
    }

        const positions = decodeFloat32LE(buffer);
    const colors = new Uint8Array(colorBuffer);

    if (positions.length !== metadata.source_count * 3) {
        throw new Error("Nombre de coordonnees incorrect");
    }

        const validationStart = performance.now();

    validateBinaryContent(
        positions,
        colors,
        magnitudes,
        scientificData,
        metadata.source_count
    );

    console.info(
        "Validation binaire : " +
        (performance.now() - validationStart).toFixed(2) +
        " ms"
    );

    const magnitudeValid =
        new Float32Array(metadata.source_count);

    for (let i = 0; i < magnitudes.length; i++) {

        if (Number.isFinite(magnitudes[i])) {

            magnitudeValid[i] = 1;

        } else {

            magnitudeValid[i] = 0;

            magnitudes[i] = 0;

        }

    }

        configureTimeScience(metadata);
    setCatalogueGeneration(generation);

    const catalogueRelease = metadata.release;

    document.getElementById("search-input")
        .setAttribute(
            "aria-label",
            "Nom astronomique ou identifiant Gaia " +
            catalogueRelease
        );

    document.getElementById("source-catalogue-title")
        .textContent =
            "Source Gaia " + catalogueRelease;

    document.getElementById("hr-catalogue-label")
        .textContent =
            "Gaia " + catalogueRelease +
            " - Magnitudes non corrigees";

    // Nuage de points GPU

    const geometry = new THREE.BufferGeometry();

    geometry.setAttribute(
        "position",
        new THREE.BufferAttribute(positions, 3)
    );

    // Conversion des couleurs sRGB vers RGB lineaire

    const linearColors = new Float32Array(colors.length);
    const color = new THREE.Color();

    for (let i = 0; i < colors.length; i += 3) {

        color.setRGB(
            colors[i] / 255,
            colors[i + 1] / 255,
            colors[i + 2] / 255,
            THREE.SRGBColorSpace
        );

        linearColors[i] = color.r;
        linearColors[i + 1] = color.g;
        linearColors[i + 2] = color.b;

    }

    geometry.setAttribute(
    "stellarColor",
    new THREE.BufferAttribute(linearColors, 3)
);

geometry.setAttribute(
    "absoluteMagnitude",
    new THREE.BufferAttribute(magnitudes, 1)
);

geometry.setAttribute(
    "magnitudeValid",
    new THREE.BufferAttribute(magnitudeValid, 1)
);

geometry.setAttribute(
    "stellarVelocity",
    new THREE.BufferAttribute(
        kinematicData.velocities,
        3
    )
);

geometry.setAttribute(
    "motionStatus",
    new THREE.BufferAttribute(
        kinematicData.statuses,
        1
    )
);

    geometry.computeBoundingSphere();

    const scientificFilters = setupScientificFilters(
    geometry,
    scientificData
);

    const hrDiagram = setupHRDiagram(

    geometry,

    scientificData,

    scientificFilters

);

    const material = createStellarMaterial(renderer);

    console.log(
    "Uniforms disponibles :",
    Object.keys(material.uniforms)
);

setupPhotometricControls(material);

const timeController = setupTimeController(
    geometry,
    material,
    metadata
);

scientificFilters.setTimeController(
    timeController
);

    const stars = new THREE.Points(
        geometry,
        material
    );

    stars.frustumCulled = false;

    scene.add(stars);

    // Representation du Soleil

    const sun = new THREE.Mesh(
        new THREE.SphereGeometry(0.35, 16, 16),
        new THREE.MeshBasicMaterial({
            color: 0xffcc33
        })
    );

    sun.position.set(0, 0, 0);

    scene.add(sun);

    const navigation = setupNavigation(
    camera,
    renderer,
    controls
);

    const distanceTool = setupDistanceTool(
    scene,
    camera,
    controls,
    navigation,
    timeController,
    stars,
    catalogueRelease
);

    const trajectories = setupTrajectories(
    stars,
    camera,
    timeController
);
    const selection = setupSelection(
    scene,
    camera,
    renderer,
    controls,
    stars,
    navigation,
        hrDiagram,
    distanceTool,
    timeController,
    trajectories
);

setupSearch(
    selection,
    catalogueRelease
);

setupRankings(
    selection,
    timeController,
    catalogueRelease
);

    // Informations

    catalogueReady = true;

if (!contextLost) {

    statusElement.textContent =
        "Catalogue charge";

}

    document.getElementById("sources").textContent =
        "Sources : " +
        metadata.source_count.toLocaleString("fr-FR");

    // Adaptation de la fenetre

    window.addEventListener("resize", () => {

        camera.aspect =
            window.innerWidth / window.innerHeight;

        camera.updateProjectionMatrix();

        renderer.setSize(
            window.innerWidth,
            window.innerHeight
        );

    });

    // Mesure des performances

    if (!contextLost) {

    renderer.render(scene, camera);

}

    document.getElementById("loading").textContent =
        "Chargement : " +
        ((performance.now() - start) / 1000)
            .toFixed(2) + " s";

    let frames = 0;
    let lastTime = performance.now();

    renderer.setAnimationLoop(() => {

    if (contextLost) {

        frames = 0;

        lastTime = performance.now();

        return;

    }

    if (clockResetPending) {

    timeController.resetClock();

    clockResetPending = false;

}

timeController.update();

scientificFilters.updateTime();

    if (navigation.shouldUpdateOrbit()) {
    controls.update();
}

navigation.update();

selection.update();

distanceTool.update();

trajectories.update();

    renderer.render(scene, camera);

        frames++;

        const now = performance.now();
        const elapsed = now - lastTime;

        if (elapsed >= 1000) {

            const fps = frames * 1000 / elapsed;

            document.getElementById("fps").textContent =
                "FPS : " + fps.toFixed(1);

            frames = 0;
            lastTime = now;

        }

    });

}


main().catch(error => {

    console.error(error);

    document.getElementById("status").textContent =
        "ERREUR : " + error.message;

});
