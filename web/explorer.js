import * as THREE from "three";

import {
    OrbitControls
} from "three/addons/controls/OrbitControls.js";
import {
    MAX_SIMULATION_YEARS,
    REFERENCE_EPOCH,
    configureTimeScience,
    referenceEpochLabel
} from "./time_science.js";
import { setupSelection } from "./selection.js";
import { setupSearch } from "./search.js";
import { setupNavigation } from "./navigation.js";
import { createStellarMaterial } from "./stellar_material.js?v=2";
import { setupPhotometricControls } from "./photometric_controls.js";
import { setupDensityControls } from "./density_controls.js";
import { setupScientificFilters } from "./scientific_filters.js";
import { setupEffectifsReport } from "./effectifs.js";
import { setupRenderMode } from "./render_mode.js";
import { setupHRDiagram } from "./hr_diagram.js";
import { setupDistanceTool } from "./distance_tool.js";
import { decodeKinematicData } from "./kinematic_data.js";
import {
    DEFERRED_STREAMS,
    FIRST_FRAME_STREAMS,
    validateBinaryMetadata,
    decodeFloat32LE,
    validateCoreContent,
    validateDataContent,
    validateCatalogueGeneration,
    validateResponseGeneration,
    setCatalogueGeneration,
    fetchCatalogueStream,
    verifyStreamContent
} from "./binary_protocol.js";
import { setupTimeController } from "./time_controller.js";
import { setupTrajectories } from "./trajectories.js";
import { setupRankings } from "./rankings.js";
import { createCameraAutopilot } from "./camera_autopilot.js";
import { setupDistanceRings } from "./distance_rings.js";
import { setupStarAnnotation } from "./star_annotation.js";
import { setupDesignations } from "./designations.js";
import { setupAtlasShell } from "./atlas_shell.js";
import {
    setupReleaseSelector,
    loadOverdensityNote
} from "./release_selector.js";
import {
    captureViewState,
    readViewState,
    restoreViewState,
    writeViewState
} from "./view_state.js";
import { createHdrPipeline } from "./hdr_pipeline.js";
import { setupToneControls } from "./tone_controls.js";

import {
    SUN_CORE_RADIUS_PC,
    SUN_HALO_RADIUS_PC,
    sunLayers
} from "./scene_scale.js";

/**
 * Soleil : un disque opaque et un halo, deux billboards au meme centre.
 *
 * Deux defauts se sont succede (DA-R08) : une sphere opaque surmontee d'un
 * sprite de halo se decalait en peripherie d'ecran, parce que la silhouette
 * d'une sphere n'est pas centree sur la projection de son centre ; puis un
 * seul sprite translucide a fait disparaitre le corps, les etoiles le
 * traversant.
 *
 * Les deux couches sont donc des billboards poses exactement sur le meme
 * point : leur projection partage le meme centre a toute distance et sous tout
 * angle, et le disque est rendu opaque (test alpha + ecriture de profondeur),
 * si bien que les etoiles situees derriere lui sont bien masquees. Le halo
 * reste transparent et additif.
 *
 * Les rayons sont illustratifs (voir `scene_scale.js`) : ce n'est pas un
 * modele de photosphere et cela ne represente pas le rayon reel du Soleil.
 *
 * La position scientifique du Soleil reste l'origine du repere catalogue.
 */

const SUN_TEXTURE_SIZE = 256;

/** Texture du disque : cercle inscrit, donc rayon monde = moitie de l'echelle. */
function createSunCoreTexture(textureSize = SUN_TEXTURE_SIZE) {

    const canvas = document.createElement("canvas");

    canvas.width = textureSize;
    canvas.height = textureSize;

    const context = canvas.getContext("2d");

    if (!context) {
        return null;
    }

    const center = textureSize / 2;

    // Assombrissement centre-bord : c'est ce qui donne un volume au disque
    // au lieu d'un aplat. Illustratif, sans aucune pretention photometrique.
    const gradient = context.createRadialGradient(
        center, center, 0,
        center, center, center
    );

    gradient.addColorStop(0, "rgba(255, 249, 231, 1)");
    gradient.addColorStop(0.42, "rgba(255, 236, 197, 1)");
    gradient.addColorStop(0.62, "rgba(255, 226, 174, 1)");
    gradient.addColorStop(0.90, "rgba(249, 199, 130, 0.98)");
    gradient.addColorStop(0.97, "rgba(238, 172, 96, 0.55)");
    gradient.addColorStop(1, "rgba(232, 158, 84, 0)");

    context.fillStyle = gradient;
    context.fillRect(0, 0, textureSize, textureSize);

    const texture = new THREE.CanvasTexture(canvas);

    texture.colorSpace = THREE.SRGBColorSpace;

    return texture;

}

/** Texture du halo : meme centre, aucune frontiere visible, additive. */
function createSunHaloTexture(textureSize = SUN_TEXTURE_SIZE) {

    const canvas = document.createElement("canvas");

    canvas.width = textureSize;
    canvas.height = textureSize;

    const context = canvas.getContext("2d");

    if (!context) {
        return null;
    }

    const center = textureSize / 2;

    const gradient = context.createRadialGradient(
        center, center, 0,
        center, center, center
    );

    gradient.addColorStop(0, "rgba(255, 246, 226, 0.55)");
    gradient.addColorStop(0.10, "rgba(255, 233, 194, 0.34)");
    gradient.addColorStop(0.24, "rgba(255, 210, 150, 0.14)");
    gradient.addColorStop(0.48, "rgba(247, 184, 106, 0.05)");
    gradient.addColorStop(0.74, "rgba(240, 170, 92, 0.016)");
    gradient.addColorStop(1, "rgba(238, 165, 90, 0)");

    context.fillStyle = gradient;
    context.fillRect(0, 0, textureSize, textureSize);

    const texture = new THREE.CanvasTexture(canvas);

    texture.colorSpace = THREE.SRGBColorSpace;

    return texture;

}

async function main() {

    const start = performance.now();

    // Depart du bootstrap module : la meme origine que l'etiquette « temps de
    // chargement » du panneau de rendu, donc les deux chiffres sont
    // comparables d'une version a l'autre.
    performance.mark("gaia:bootstrap");

    // Etat de vue memorise avant le dernier rechargement (DR4-09-B). Le
    // changement de release et de profil recharge la page : sans ce plan, la
    // camera repartait de (150, 100, 150) et l'epoque de reference du nouveau
    // catalogue, ce qui interdisait toute comparaison a point de vue fixe.
    const savedView = readViewState();

    const viewPlan = savedView
        ? restoreViewState(savedView, {
            minDistance: 0.1,
            maxDistance: 600
        })
        : null;

    const scene = new THREE.Scene();

    const camera = new THREE.PerspectiveCamera(
        viewPlan ? viewPlan.fov : 60,
        window.innerWidth / window.innerHeight,
        0.01,
        2000
    );

    if (viewPlan) {
        camera.position.fromArray(viewPlan.position);
    } else {
        camera.position.set(150, 100, 150);
    }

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

    // DR4-09-B : accumulation lumineuse en haute dynamique, puis tone
    // mapping. Sans tampon flottant dessinable, le pipeline reste inactif et
    // la scene est dessinee directement, comme avant.
    const hdr = createHdrPipeline(renderer, {
        width: Math.round(window.innerWidth * renderer.getPixelRatio()),
        height: Math.round(window.innerHeight * renderer.getPixelRatio())
    });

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

    // Progression reelle : les octets recus, jamais un pourcentage invente.
    const setStatus = text => {

        if (!contextLost) {
            statusElement.textContent = text;
        }

    };

    // DR4-08 : l'attente est nommee, et l'origine du temps est dite. Le serveur
    // a deja prepare le catalogue quand la page se charge apres une bascule ;
    // tout ce qui est affiche ici se passe donc dans le navigateur.
    const phaseElement = document.getElementById("load-phase");

    const phase = text => {

        setStatus(text);

        if (phaseElement) {
            phaseElement.textContent = text;
        }

    };

    document.body.dataset.loadPhase = "start";

    window.__gaiaBooted = true;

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

    // Le pivot est repose avant la premiere image : OrbitControls en deduit
    // l'orientation, donc le cadrage revient exactement.
    if (viewPlan) {
        controls.target.fromArray(viewPlan.target);
        controls.update();
    }

    // Catalogue : metadonnees, puis les trois flux de la premiere image.
    //
    // Le client ne construit aucune adresse : la table `streams` des
    // metadonnees nomme chaque flux pour la generation lue. Un flux perdu est
    // retente une fois ; un changement de generation demande un rechargement.

    phase("Métadonnées du catalogue…");

    const metadataResponse = await fetch(
        "/api/metadata",
        { cache: "no-store" }
    );

    if (!metadataResponse.ok) {

        throw new Error(
            "Metadonnees du catalogue indisponibles " +
            "(HTTP " + metadataResponse.status + ")."
        );

    }

    const metadata = await metadataResponse.json();

    validateBinaryMetadata(metadata);

    // Le selecteur de release et de profil est disponible des la premiere
    // seconde : il ne depend que des metadonnees et de deux routes legeres.
    setupReleaseSelector();

    const generation = metadata.catalogue_generation;

    validateCatalogueGeneration(generation);

    validateResponseGeneration(metadataResponse, generation);

    // Toute requete ulterieure porte la generation lue ici : deux catalogues
    // ne peuvent pas se melanger dans une meme page.
    setCatalogueGeneration(generation);

    const coreReceived = new Map();

    const coreBytes = FIRST_FRAME_STREAMS.reduce(
        (total, name) => total + metadata.streams[name].bytes,
        0
    );

    const coreProgress = (name, bytes) => {

        coreReceived.set(name, bytes);

        let received = 0;

        for (const value of coreReceived.values()) {
            received += value;
        }

        setStatus(
            "Etoiles : " +
            Math.min(
                100,
                Math.round(100 * received / coreBytes)
            ) +
            " %"
        );

    };

    const coreBuffers = await Promise.all(
        FIRST_FRAME_STREAMS.map(async name => {

            const entry = metadata.streams[name];

            const buffer = await fetchCatalogueStream(
                entry.url,
                {
                    generation,
                    onProgress: (delta, cumulative) =>
                        coreProgress(name, cumulative)
                }
            );

            if (buffer.byteLength !== entry.bytes) {

                throw new Error(
                    "Taille du flux " + name + " incorrecte."
                );

            }

            // Preuve que le corps decompresse est exactement celui derive
            // par le serveur pour cette generation.
            await verifyStreamContent(
                buffer,
                entry.content_sha256
            );

            return buffer;

        })
    );

    const [
        positionBuffer,
        colorBuffer,
        magnitudeBuffer
    ] = coreBuffers;

    const positions = decodeFloat32LE(positionBuffer);
    const colors = new Uint8Array(colorBuffer);
    const magnitudes = decodeFloat32LE(magnitudeBuffer);

    const validationStart = performance.now();

    validateCoreContent(
        positions,
        colors,
        magnitudes,
        metadata.source_count
    );

    console.info(
        "Validation binaire : " +
        (performance.now() - validationStart).toFixed(2) +
        " ms"
    );

    performance.mark("gaia:core-ready");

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

    const catalogueRelease = metadata.release;

    loadOverdensityNote(catalogueRelease);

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

    // Attributs scientifiques neutres pour la premiere image : aucune source
    // n'est masquee, et a l'epoque de reference aucune position n'est
    // propagee. Les deux flux differes remplacent ces tableaux juste apres.
    geometry.setAttribute(
        "scientificVisible",
        new THREE.BufferAttribute(
            new Float32Array(metadata.source_count).fill(1),
            1
        )
    );

    geometry.setAttribute(
        "stellarVelocity",
        new THREE.BufferAttribute(
            new Float32Array(metadata.source_count * 3),
            3
        )
    );

    geometry.setAttribute(
        "motionStatus",
        new THREE.BufferAttribute(
            new Float32Array(metadata.source_count),
            1
        )
    );

    // Classe de densite (DR4-07) : nulle tant que le mode densite est
    // desactive. Le mode ne change que la couleur d'affichage.
    geometry.setAttribute(
        "densityClass",
        new THREE.BufferAttribute(
            new Float32Array(metadata.source_count),
            1
        )
    );

    geometry.computeBoundingSphere();

    const material = createStellarMaterial(renderer);

    // L'effectif dessine depend de la magnitude limite : le controleur
    // photometrique previent ce rappel a chaque changement.
    const photometricHooks = { onChange: null };

    setupPhotometricControls(material, {
        onChange: () => photometricHooks.onChange?.()
    });

    // Mode de rendu : le gain d'opacite depend de l'effectif servi, donc du
    // profil. Il est applique des la creation du materiau, avant la premiere
    // image, pour qu'aucune image intermediaire ne soit sous-exposee.
    const renderMode = setupRenderMode(material, metadata, {
        onChange: mode => hdr.setEnabled(mode === "exploration")
    });

    // Le tone mapping est reglable, et son etat reel est affiche.
    const toneControls = setupToneControls(hdr);

    hdr.setEnabled(renderMode.getMode() === "exploration");

    // Mode densite : il ne change que la couleur d'affichage.
    setupDensityControls(
        geometry,
        material,
        positions,
        metadata.source_count,
        metadata
    );

    // Effectifs cinematiques : trois categories distinctes, affichees avec
    // leur sens. Une source non propagee n'est pas une source immobile.
    const motionStats = document.getElementById("motion-stats");

    if (motionStats) {

        const format = value =>
            Number(value ?? 0).toLocaleString("fr-FR");

        motionStats.textContent =
            "Complet : " + format(metadata.motion_complete_count) +
            " · mouvement propre seul : " +
            format(metadata.motion_partial_count) +
            " · indisponible : " +
            format(metadata.motion_unavailable_count) +
            " (sur " + format(metadata.source_count) + ")";

    }

    const stars = new THREE.Points(
        geometry,
        material
    );

    stars.frustumCulled = false;

    scene.add(stars);

    // Representation du Soleil : deux billboards exactement au meme point,
    // donc rigoureusement concentriques (voir l'en-tete de ce module).

    let sunCore = null;
    let sunHalo = null;

    const sunCoreTexture = createSunCoreTexture();
    const sunHaloTexture = createSunHaloTexture();

    if (sunCoreTexture && sunHaloTexture) {

        sunCore = new THREE.Sprite(
            new THREE.SpriteMaterial({
                map: sunCoreTexture,
                transparent: true,
                depthWrite: true,
                depthTest: true,
                // Coupe les fragments transparents hors du disque : seuls les
                // pixels du corps ecrivent la profondeur, donc ils masquent
                // reellement les etoiles situees derriere.
                alphaTest: 0.4,
                blending: THREE.NormalBlending
            })
        );

        sunCore.scale.setScalar(SUN_CORE_RADIUS_PC * 2);

        sunCore.position.set(0, 0, 0);

        sunCore.renderOrder = -2;

        scene.add(sunCore);

        sunHalo = new THREE.Sprite(
            new THREE.SpriteMaterial({
                map: sunHaloTexture,
                transparent: true,
                depthWrite: false,
                depthTest: true,
                blending: THREE.AdditiveBlending,
                opacity: 0.85
            })
        );

        sunHalo.scale.setScalar(SUN_HALO_RADIUS_PC * 2);

        sunHalo.position.set(0, 0, 0);

        sunHalo.renderOrder = -1;

        scene.add(sunHalo);

    }

    // Le disque s'efface quand la camera entre dedans : un aplat opaque
    // remplirait sinon tout l'ecran. Aucun clignotement, aucune discontinuite.
    function updateSun() {

        if (!sunCore || !sunHalo) {
            return;
        }

        const layers = sunLayers(camera.position.length());

        sunCore.visible = layers.coreOpacity > 0.02;
        sunCore.material.opacity = layers.coreOpacity;

        sunHalo.visible = layers.haloOpacity > 0.02;
        sunHalo.material.opacity = layers.haloOpacity;

    }

    // Reperes de distance : cercles exacts dans le plan XZ du catalogue.
    // La hauteur du canvas est passee au module pour que les etiquettes
    // gardent une taille en pixels CSS a toute distance (DR4-09).

    // DR4-09-B : une etiquette de repere ne doit pas tomber sous un panneau.
    // Les zones occupees sont mesurees dans le DOM, pas supposees.
    const panelRects = () => {

        const rects = [];

        for (const id of ["dock", "hud", "rail", "insp", "release-panel"]) {

            const node = document.getElementById(id);

            if (!node || node.hidden || node.offsetParent === null) {
                continue;
            }

            const rect = node.getBoundingClientRect();

            if (rect.width > 0 && rect.height > 0) {
                rects.push(rect);
            }

        }

        return rects;

    };

    const distanceRings = setupDistanceRings(scene, {
        height: () => renderer.domElement.clientHeight,
        width: () => renderer.domElement.clientWidth,
        blockedAreas: panelRects
    });

    // Vitesse de vol memorisee : `setupNavigation` la lit a sa creation.
    const flightSpeedInput = document.getElementById("flight-speed");

    if (viewPlan && viewPlan.flightSpeed !== null && flightSpeedInput) {
        flightSpeedInput.value = String(viewPlan.flightSpeed);
    }

    const navigation = setupNavigation(
        camera,
        renderer,
        controls
    );

    // Le mode de navigation revient aussi : un vol libre restaure en mode
    // orbital aurait rendu la main a OrbitControls et reoriente la vue.
    if (viewPlan && viewPlan.mode === "flight") {

        navigation.setMode("flight");
        camera.quaternion.fromArray(viewPlan.quaternion);

    } else if (viewPlan && viewPlan.mode === "orbit_free") {

        navigation.setMode("orbit_free");

    }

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

    // Outils scientifiques : ils lisent les flux differes, donc ils sont
    // construits apres la premiere image. La boucle ci-dessous les tolere
    // absents jusque-la, sans figer la camera ni l'affichage.

    let scientificFilters = null;
    let hrDiagram = null;
    let timeController = null;
    let distanceTool = null;
    let trajectories = null;
    let selection = null;
    let annotation = null;
    let shell = null;

    let frames = 0;
    let lastTime = performance.now();

    renderer.setAnimationLoop(() => {

        if (contextLost) {

            frames = 0;
            lastTime = performance.now();

            return;

        }

        if (clockResetPending) {

            timeController?.resetClock();

            clockResetPending = false;

        }

        timeController?.update();

        scientificFilters?.updateTime();

        autopilot.update();

        if (navigation.shouldUpdateOrbit()) {
            controls.update();
        }

        navigation.update();

        selection?.update();

        distanceTool?.update();

        trajectories?.update();

        updateSun();

        distanceRings.update(camera);

        annotation?.update();

        shell?.update();

        hdr.render(scene, camera);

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

    // Premiere image : positions, couleurs et magnitudes suffisent a dessiner
    // le champ exact a l'epoque de reference. Rien ici n'attend les deux flux
    // scientifiques, qui pesent les deux tiers du catalogue.

    if (!contextLost) {
        hdr.render(scene, camera);
    }

    performance.mark("gaia:first-frame");

    phase("Étoiles affichées · flux scientifiques…");

    // Flux differes : seuls les outils scientifiques les lisent.

    const dataReceived = new Map();

    const dataBytes = DEFERRED_STREAMS.reduce(
        (total, name) => total + metadata.streams[name].bytes,
        0
    );

    const dataProgress = (name, bytes) => {

        dataReceived.set(name, bytes);

        let received = 0;

        for (const value of dataReceived.values()) {
            received += value;
        }

        phase(
            "Flux scientifiques : " +
            Math.min(
                100,
                Math.round(100 * received / dataBytes)
            ) +
            " %"
        );

    };

    const deferredBuffers = await Promise.all(
        DEFERRED_STREAMS.map(async name => {

            const entry = metadata.streams[name];

            const buffer = await fetchCatalogueStream(
                entry.url,
                {
                    generation,
                    onProgress: (delta, cumulative) =>
                        dataProgress(name, cumulative)
                }
            );

            if (buffer.byteLength !== entry.bytes) {

                throw new Error(
                    "Taille du flux " + name + " incorrecte."
                );

            }

            await verifyStreamContent(
                buffer,
                entry.content_sha256
            );

            return buffer;

        })
    );

    const [
        kinematicBuffer,
        scientificBuffer,
        originBuffer
    ] = deferredBuffers;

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

    const scientificData =
        decodeFloat32LE(scientificBuffer);

    validateDataContent(
        positions,
        scientificData,
        metadata.source_count
    );

    // Origine astrometrique : un octet par source. Une taille fausse est une
    // erreur, jamais un tableau vide traite comme "inconnue".
    const originData = new Uint8Array(originBuffer);

    if (originData.length !== metadata.source_count) {

        throw new Error(
            "Flux d'origine de taille incorrecte."
        );

    }

    performance.mark("gaia:data-ready");

    // Les tableaux neutres de la premiere image recoivent leurs valeurs.
    geometry.attributes.stellarVelocity.array.set(
        kinematicData.velocities
    );

    geometry.attributes.stellarVelocity.needsUpdate = true;

    geometry.attributes.motionStatus.array.set(
        kinematicData.statuses
    );

    geometry.attributes.motionStatus.needsUpdate = true;

    scientificFilters = setupScientificFilters(
        geometry,
        scientificData,
        originData,
        metadata.origin_codes ?? []
    );

    hrDiagram = setupHRDiagram(
        geometry,
        scientificData,
        scientificFilters
    );

    // Epoque absolue memorisee, convertie dans le decalage propre au
    // catalogue charge : DR3 et DR4 n'ont pas la meme epoque de reference.
    const epochPlan = savedView
        ? restoreViewState(savedView, {
            referenceEpoch: REFERENCE_EPOCH,
            maxYears: MAX_SIMULATION_YEARS
        })
        : null;

    timeController = setupTimeController(
        geometry,
        material,
        metadata,
        { restore: epochPlan }
    );

    scientificFilters.setTimeController(
        timeController
    );

    // Effectifs distincts (DR4-08) : catalogue, profil, apres filtres et
    // sources reellement dessinees depuis le Soleil.
    const effectifs = setupEffectifsReport({
        metadata,
        magnitudes,
        magnitudeValid,
        distances: scientificData,
        filters: scientificFilters,
        magnitudeLimit: () => Number(
            document.getElementById("magnitude-limit")?.value
        )
    });

    photometricHooks.onChange = effectifs.refresh;

    distanceTool = setupDistanceTool(
        scene,
        camera,
        controls,
        navigation,
        timeController,
        stars,
        catalogueRelease
    );

    trajectories = setupTrajectories(
        stars,
        camera,
        timeController
    );

    selection = setupSelection(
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

    // Acces de diagnostic, uniquement sur demande explicite (`?diag=1`).
    // Il sert a mesurer l'ancien algorithme de selection sur les memes
    // images que le nouveau, sans le laisser dans le chemin normal.
    if (
        new URLSearchParams(window.location.search).has("diag") &&
        typeof window !== "undefined"
    ) {

        window.__gaiaDiag = {
            stars,
            camera,
            controls,
            navigation,
            timeController,
            material,
            distanceRings,
            hdr,
            toneControls,
            renderMode,
            newVector: () => new THREE.Vector3()
        };

    }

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

    annotation = setupStarAnnotation(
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

    shell = setupAtlasShell({

        navigation,

        selection,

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
            profile: metadata.profile_label ?? null,
            profileKey: metadata.profile ?? null,
            epoch: referenceEpochLabel(),
            sourceCount: metadata.source_count
        }

    });

    catalogueReady = true;

    window.__gaiaReady = true;
    window.__gaiaClearWatchdog?.();

    if (!contextLost) {
        phase("Catalogue affiché et outils prêts");
    }

    // Adaptation de la fenetre

    // Etat de vue fige juste avant tout rechargement, y compris celui que
    // declenche un changement de release ou de profil. `pagehide` couvre le
    // rechargement, la navigation et la fermeture de l'onglet.
    window.addEventListener("pagehide", () => {

        const timeState = timeController ? timeController.getState() : null;

        const state = captureViewState({
            position: camera.position.toArray(),
            quaternion: camera.quaternion.toArray(),
            target: controls.target.toArray(),
            fov: camera.fov,
            mode: navigation.getMode(),
            speed: timeState ? timeState.speed : null,
            flightSpeed: Number(flightSpeedInput?.value ?? 1),
            epochYear: timeState ? timeState.epochYear : REFERENCE_EPOCH,
            playing: timeState ? timeState.playing : false,
            direction: timeState ? timeState.direction : 1,
            includePartial: timeState ? timeState.includePartial : false,
            release: catalogueRelease,
            profile: metadata.profile ?? null
        });

        if (state) {
            writeViewState(state);
        }

    });

    window.addEventListener("resize", () => {

        camera.aspect =
            window.innerWidth / window.innerHeight;

        camera.updateProjectionMatrix();

        renderer.setSize(
            window.innerWidth,
            window.innerHeight
        );

        hdr.resize(
            Math.round(window.innerWidth * renderer.getPixelRatio()),
            Math.round(window.innerHeight * renderer.getPixelRatio())
        );

        toneControls?.refresh();

    });

    // Image complete : les outils scientifiques sont branches.
    if (!contextLost) {
        hdr.render(scene, camera);
    }

    performance.mark("gaia:science-ready");

    const loadingLabel = document.getElementById("loading");

    if (loadingLabel) {
        loadingLabel.textContent =
            ((performance.now() - start) / 1000)
                .toFixed(2) + " s";
    }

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
