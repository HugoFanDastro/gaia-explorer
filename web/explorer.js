import * as THREE from "three";

import {
    OrbitControls
} from "three/addons/controls/OrbitControls.js";
import {
    configureTimeScience,
    referenceEpochLabel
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
import { createCameraAutopilot } from "./camera_autopilot.js";
import { setupDistanceRings } from "./distance_rings.js";
import { setupStarAnnotation } from "./star_annotation.js";
import { setupDesignations } from "./designations.js";
import { setupAtlasShell } from "./atlas_shell.js";

/**
 * Soleil : un seul sprite, donc une seule projection.
 *
 * Le rendu precedent superposait une sphere opaque et un sprite de halo :
 * la silhouette d'une sphere proche n'est pas centree sur la projection de
 * son centre, si bien que les deux couches se decalaient sous certains angles
 * (DA-R08). Le disque et le halo sont desormais dessines dans la meme texture,
 * autour du meme centre, et le sprite fait toujours face a la camera : les
 * deux couches restent concentriques a toute distance et sous tout angle.
 *
 * La position scientifique du Soleil reste l'origine du repere catalogue.
 */

function createSunDisc(textureSize = 128) {

    const canvas = document.createElement("canvas");

    canvas.width = textureSize;
    canvas.height = textureSize;

    const context = canvas.getContext("2d");

    if (!context) {
        return null;
    }

    const center = textureSize / 2;

    // Coeur : disque net, de la couleur du Soleil dans l'interface.
    context.beginPath();
    context.arc(center, center, center * 0.135, 0, Math.PI * 2);
    context.fillStyle = "rgba(255, 210, 122, 1)";
    context.fill();

    // Halo : meme centre, degrade sans frontiere visible.
    const gradient = context.createRadialGradient(
        center, center, 0,
        center, center, center
    );

    gradient.addColorStop(0, "rgba(255, 244, 224, 0.80)");
    gradient.addColorStop(0.14, "rgba(255, 232, 200, 0.48)");
    gradient.addColorStop(0.36, "rgba(242, 203, 140, 0.15)");
    gradient.addColorStop(0.68, "rgba(242, 179, 94, 0.05)");
    gradient.addColorStop(1, "rgba(242, 179, 94, 0)");

    context.fillStyle = gradient;
    context.fillRect(0, 0, textureSize, textureSize);

    const texture = new THREE.CanvasTexture(canvas);

    texture.colorSpace = THREE.SRGBColorSpace;

    return texture;

}

async function main() {

    const start = performance.now();

    const scene = new THREE.Scene();

    const camera = new THREE.PerspectiveCamera(
        60,
        window.innerWidth / window.innerHeight,
        0.01,
        2000
    );

    camera.position.set(150, 100, 150);

    // Canvas transparent : le ciel (degrade statique de la feuille de style)
    // est peint par le compositeur, sans cout par image.
    const renderer = new THREE.WebGLRenderer({
        antialias: false,
        powerPreference: "high-performance",
        alpha: true
    });

    renderer.setPixelRatio(
        Math.min(window.devicePixelRatio, 1.5)
    );

    renderer.setSize(
        window.innerWidth,
        window.innerHeight
    );

    renderer.setClearAlpha(0);

    renderer.domElement.id = "sky";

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

    const fpsLabel =
        document.getElementById("fps-label");

    const fpsValue =
        document.getElementById("fps-value");

    renderer.domElement.addEventListener(
        "webglcontextlost",
        event => {

            event.preventDefault();

            contextLost = true;

            statusElement.textContent =
                "Contexte graphique perdu. Restauration en cours...";

            if (fpsLabel) {
                fpsLabel.textContent = "FPS : suspendus";
            }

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
                ? "Catalogue chargé"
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

    document.getElementById("hr-catalogue-label")
        .textContent =
            "Gaia " + catalogueRelease +
            " · magnitudes non corrigées";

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

    // Representation du Soleil : un disque chaud et son halo dans la meme
    // texture, donc rigoureusement concentriques (voir createSunDisc).

    let sun = null;

    const sunTexture = createSunDisc();

    if (sunTexture) {

        sun = new THREE.Sprite(
            new THREE.SpriteMaterial({
                map: sunTexture,
                transparent: true,
                depthWrite: false,
                depthTest: true,
                blending: THREE.AdditiveBlending,
                opacity: 0.85
            })
        );

        // Meme diametre apparent que la sphere precedente (0,7 unite au
        // coeur) pour conserver l'apparence validee par le proprietaire.
        sun.scale.setScalar(2.6);

        sun.position.set(0, 0, 0);

        sun.renderOrder = -1;

        scene.add(sun);

    }

    // Reperes de distance : cercles exacts dans le plan XZ du catalogue.

    const distanceRings = setupDistanceRings(scene);

    const navigation = setupNavigation(
        camera,
        renderer,
        controls
    );

    const autopilot = createCameraAutopilot(
        camera,
        controls,
        {
            canvas: renderer.domElement,

            // Les touches de deplacement n'agissent qu'en vol libre ou en
            // pivot libre : ailleurs elles ne doivent pas couper la rotation.
            movementActive: () => navigation.getMode() !== "orbit"
        }
    );

    navigation.attachAutopilot(autopilot);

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

    const rankings = setupRankings(
        selection,
        timeController,
        catalogueRelease
    );

    const designations = setupDesignations();

    const annotation = setupStarAnnotation(
        camera,
        selection,
        {
            catalogueRelease,
            canvas: renderer.domElement,
            getName: () => designations.getName()
        }
    );

    document.addEventListener(
        "gaia:designation-name",
        () => annotation.invalidate()
    );

    const shell = setupAtlasShell({

        navigation,

        autopilot,

        hrDiagram,

        distanceTool,

        rankings,

        filters: scientificFilters,

        timeController,

        distanceRings,

        material,

        catalogue: {
            release: catalogueRelease,
            epoch: referenceEpochLabel(),
            sourceCount: metadata.source_count
        }

    });

    catalogueReady = true;

    if (!contextLost) {
        statusElement.textContent = "Catalogue chargé";
    }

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

    if (!contextLost) {
        renderer.render(scene, camera);
    }

    const loadingLabel = document.getElementById("loading");

    if (loadingLabel) {
        loadingLabel.textContent =
            ((performance.now() - start) / 1000)
                .toFixed(2) + " s";
    }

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

        autopilot.update();

        if (navigation.shouldUpdateOrbit()) {
            controls.update();
        }

        navigation.update();

        selection.update();

        distanceTool.update();

        trajectories.update();

        annotation.update();

        shell.update();

        renderer.render(scene, camera);

        frames++;

        const now = performance.now();
        const elapsed = now - lastTime;

        if (elapsed >= 1000) {

            const fps = frames * 1000 / elapsed;

            if (fpsLabel) {
                fpsLabel.textContent =
                    "FPS : " + fps.toFixed(1);
            }

            if (fpsValue) {
                fpsValue.textContent = fps.toFixed(1);
            }

            frames = 0;
            lastTime = now;

        }

    });

}

main().catch(error => {

    console.error(error);

    const status = document.getElementById("status");

    if (status) {
        status.textContent = "ERREUR : " + error.message;
    }

    const badge = document.getElementById("badge");

    badge?.setAttribute("data-state", "error");

});
