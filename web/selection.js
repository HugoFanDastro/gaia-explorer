import {
    fetchCatalogue,
    validateApiResponse,
    formatApiError
} from "./binary_protocol.js";
import * as THREE from "three";

import {
    screenedRadius,
    worldUnitsPerCssPixel
} from "./scene_scale.js";

import { currentDensityAt } from "./density_mode.js";

const SELECTION_TIMEOUT_MS = 5000;

/** Sphere de selection : rayon en pixels CSS, borne et discret (DA-R14). */
const SPHERE_TARGET_PIXELS = 6;

const SPHERE_MIN_PIXELS = 4;

const SPHERE_MAX_PIXELS = 8;

/**
 * Publie la selection pour la coque d'interface. L'evenement est un confort :
 * son absence ne doit jamais empecher une selection aboutie.
 */

function notifySelection(index) {

    if (
        typeof CustomEvent !== "function" ||
        typeof document.dispatchEvent !== "function"
    ) {
        return;
    }

    document.dispatchEvent(new CustomEvent(
        "gaia:selection",
        { detail: { index } }
    ));

}

export function setupSelection(

    scene,

    camera,

    renderer,

    controls,

    stars,

    navigation,

    hrDiagram = null,

        distanceTool = null,
    timeController = null,
    trajectories = null

) {

    const panel = document.getElementById("source-panel");
    const details = document.getElementById("source-details");

    const closeButton = document.getElementById("close-source");
    const centerButton = document.getElementById("center-source");

    const canvas = renderer.domElement;

    const positions = stars.geometry.attributes.position;

    const projected = new THREE.Vector3();

    // Sphere grillagee optionnelle : maille large, trait fin, opacite faible.
    // Son rayon est borne en pixels (voir `update`), donc elle ne grossit plus
    // au zoom et ne masque plus le reticule. Elle reste desactivable depuis
    // les reglages de rendu, pour comparer « reticule seul » et
    // « reticule + sphere » sans rien supprimer.
    const marker = new THREE.Mesh(
        new THREE.SphereGeometry(1, 10, 7),
        new THREE.MeshBasicMaterial({
            color: 0xf2b35e,
            wireframe: true,
            transparent: true,
            opacity: 0.22,
            depthTest: false,
            depthWrite: false
        })
    );

    marker.visible = false;
    marker.renderOrder = 100;

    scene.add(marker);

    let selectedPosition = null;

    let selectedIndex = null;

let selectedData = null;

let sphereVisible = true;

let lastDetailsRevision = -1;

let lastDetailsUpdate = 0;
    let pointerStart = null;
    let requestVersion = 0;
    let activeController = null;


    function format(value, digits = 2, unit = "") {

        if (value === null || value === undefined) {
            return "Non disponible";
        }

        return Number(value).toLocaleString("fr-FR", {
            maximumFractionDigits: digits
        }) + (unit ? " " + unit : "");

    }


    function addRow(label, value, title) {

        const row = document.createElement("div");
        row.className = "source-row";

        const labelElement = document.createElement("span");
        labelElement.className = "source-label";
        labelElement.textContent = label;

        const valueElement = document.createElement("span");
        valueElement.className = "source-value";
        valueElement.textContent = value;

        if (title) {
            valueElement.title = title;
        }

        row.append(labelElement, valueElement);
        details.appendChild(row);

    }


    function showDetails(data) {

        details.replaceChildren();

        const scientificVisibility =
    stars.geometry.attributes.scientificVisible;

if (
    scientificVisibility &&
    scientificVisibility.getX(data.index) < 0.5
) {

    addRow(
        "Visibilite",
        "Masquee par les filtres scientifiques"
    );

}

        addRow("Identifiant Gaia", data.source_id);

if (timeController && selectedPosition) {

    const status =
        timeController.getMotionStatus(data.index);

    // Trois categories distinctes, nommees avec leur sens exact. Une source
    // non propagee n'est pas une source immobile : elle n'a pas de donnee
    // cinematique publiee, ou la politique de propagation la laisse fixe.
    const motionLabels = {

        0: "Indisponible · aucune donnée cinématique publiée",

        1: timeController.includesPartial()
            ? "Mouvement propre seul · vitesse radiale non publiée"
            : "Mouvement propre seul · maintenue fixe",

        2: "Complet · mouvement propre et vitesse radiale"

    };

    addRow(
        "Cinematique",
        motionLabels[status]
    );

    if (status === 0) {

        addRow(
            "Pourquoi fixe",
            "Aucun mouvement propre ni vitesse radiale publiés : la source " +
            "reste à sa position d'époque. Ce n'est pas une source immobile."
        );

    }

    addRow(
        "Epoque relative",
        format(
            timeController.getEpoch(),
            0,
            "ans"
        )
    );

    addRow(
        "Distance simulee au Soleil",
        format(
            selectedPosition.length(),
            4,
            "pc"
        )
    );

}

        addRow(
            "Distance",
            format(data.distance_pc, 3, "pc")
        );

        addRow(
            "Distance",
            format(data.distance_ly, 3, "a.l.")
        );

        // Qualification de la distance : elle lit les indicateurs publies et
        // ne remplace jamais la valeur. Absente pour une release qui ne les
        // publie pas.
        if (data.distance_quality) {

            addRow(
                "Qualité de la distance",
                data.distance_quality.label,
                data.distance_quality.definition
            );

        }

        // Origine astrometrique : metadonnee independante. Elle nomme le
        // module qui a produit la solution, jamais sa qualite.
        if (data.astrometry && data.astrometry.origin) {

            addRow(
                "Origine astrométrique",
                data.astrometry.label,
                data.astrometry.definition
            );

        }

        // Densite locale (DR4-08) : lue dans le mode densite actif, avec son
        // unite et sa resolution. Elle n'existe pas quand le mode est
        // desactive, et elle vaut pour la population du profil, avant filtres.
        const localDensity = currentDensityAt(data.index);

        if (localDensity) {

            addRow(
                "Densité locale",
                format(localDensity.value, 3) + " " + localDensity.unit,
                localDensity.area + " — " + localDensity.caveat
            );

        }

        if (
            timeController &&
            timeController.getMotionStatus(data.index) === 1 &&
            !timeController.includesPartial()
        ) {

            addRow(
                "Pourquoi fixe",
                "Pas de vitesse radiale : activez « Extrapolations " +
                "partielles » pour propager le mouvement propre."
            );

        }

        addRow(
            "Ascension droite",
            format(data.ra_deg, 6, "°")
        );

        addRow(
            "Declinaison",
            format(data.dec_deg, 6, "°")
        );

        addRow(
            "Parallaxe",
            format(data.parallax_mas, 4, "mas")
        );

        addRow(
            "Erreur parallaxe",
            format(data.parallax_error_mas, 4, "mas")
        );

        addRow(
            "Rapport signal/bruit",
            format(data.parallax_snr)
        );

        addRow(
            "Magnitude apparente G",
            format(data.apparent_g_mag)
        );

        addRow(
            "Magnitude absolue G",
            format(data.absolute_g_mag)
        );

        addRow(
            "Indice BP-RP",
            format(data.bp_rp, 3)
        );

        // Indicateurs DR4 : affiches avec leur indisponibilite explicite,
        // jamais remplaces par zero ni masques comme s'ils valaient zero.
        if (data.quality) {

            const quality = data.quality.values ?? {};
            const unavailable = new Set(data.quality.unavailable ?? []);
            const missingLabel = "Non publié";

            if (data.release === "DR4") {

                addRow(
                    "RUWE",
                    unavailable.has("ruwe")
                        ? missingLabel
                        : format(quality.ruwe, 3)
                );

                addRow(
                    "Excès de bruit astrométrique",
                    unavailable.has("astrometric_excess_noise")
                        ? missingLabel
                        : format(quality.astrometric_excess_noise, 3, "mas")
                );

                addRow(
                    "Périodes de visibilité",
                    unavailable.has("visibility_periods_used")
                        ? missingLabel
                        : format(quality.visibility_periods_used, 0)
                );

                addRow(
                    "Covariance 5×5",
                    data.quality.covariance_known
                        ? "10 corrélations publiées"
                        : "Inconnue"
                );

            }

            addRow(
                "Époque de référence",
                data.reference_epoch_year === null ||
                data.reference_epoch_year === undefined
                    ? "Non disponible"
                    : "J" + format(data.reference_epoch_year, 3)
            );

        }

        addRow(
            "Mouvement propre RA*",
            format(data.pmra_mas_yr, 3, "mas/an")
        );

        addRow(
            "Mouvement propre Dec",
            format(data.pmdec_mas_yr, 3, "mas/an")
        );

        addRow(
            "Vitesse radiale",
            format(data.radial_velocity_km_s, 2, "km/s")
        );

    }


    function findNearestSource(clientX, clientY) {

        const rect = canvas.getBoundingClientRect();

        const clickX = clientX - rect.left;
        const clickY = clientY - rect.top;

        const tolerance = 8;

        let bestIndex = -1;
        let bestDistance = tolerance * tolerance;
        let bestDepth = Infinity;

        camera.updateMatrixWorld();
        stars.updateMatrixWorld();

        const uniforms = stars.material.uniforms;

const magnitudes =
    stars.geometry.attributes.absoluteMagnitude;

const validMagnitudes =
    stars.geometry.attributes.magnitudeValid;

const photometric =
    uniforms?.uPhotometric?.value ?? false;

const magnitudeLimit =
    uniforms?.uMagnitudeLimit?.value ?? Infinity;

const worldPosition = new THREE.Vector3();

        const scientificVisibility =
    stars.geometry.attributes.scientificVisible;

        for (let i = 0; i < positions.count; i++) {

            if (
    scientificVisibility &&
    scientificVisibility.getX(i) < 0.5
) {

    continue;

}

            if (timeController) {

    timeController.getPosition(i, projected);

} else {

    projected.fromBufferAttribute(positions, i);

}

            projected.applyMatrix4(stars.matrixWorld);

            if (
    photometric &&
    magnitudes &&
    validMagnitudes &&
    validMagnitudes.getX(i) > 0.5
) {

    worldPosition.copy(projected);

    const distance = Math.max(
        worldPosition.distanceTo(camera.position),
        0.001
    );

    const apparentMagnitude =
        magnitudes.getX(i) +
        5 * Math.log10(distance / 10);

    if (apparentMagnitude > magnitudeLimit) {

        continue;

    }

}

            projected.project(camera);

            if (
                projected.z < -1 ||
                projected.z > 1 ||
                projected.x < -1 ||
                projected.x > 1 ||
                projected.y < -1 ||
                projected.y > 1
            ) {
                continue;
            }

            const screenX =
                (projected.x + 1) * rect.width / 2;

            const screenY =
                (1 - projected.y) * rect.height / 2;

            const dx = screenX - clickX;
            const dy = screenY - clickY;

            const distance = dx * dx + dy * dy;

            if (
                distance < bestDistance ||
                (
                    bestIndex >= 0 &&
                    distance === bestDistance &&
                    projected.z < bestDepth
                )
            ) {

                bestIndex = i;
                bestDistance = distance;
                bestDepth = projected.z;

            }

        }

        return bestIndex;

    }

        async function selectSource(index) {

        if (
            !Number.isSafeInteger(index) ||
            index < 0 ||
            index >= positions.count
        ) {
            return false;
        }

        const version = ++requestVersion;

        if (activeController) {
            activeController.abort();
        }

        activeController = new AbortController();

        panel.hidden = false;
        centerButton.disabled = true;

        details.textContent = "Chargement...";

        marker.visible = false;
selectedPosition = null;
selectedIndex = null;
selectedData = null;

hrDiagram?.setSelectedSource(null);
distanceTool?.setSelectedSource(null);
trajectories?.setSelectedSource(null);

        try {

            const response = await fetchCatalogue(
                `/api/source/${index}`,
                {
                    signal: AbortSignal.any([
    activeController.signal,
    AbortSignal.timeout(SELECTION_TIMEOUT_MS)
])
                }
            );

            validateApiResponse(
    response,
    "Source introuvable."
);

            const data = await response.json();

            if (version !== requestVersion) {
                return;
            }

            if (data.index !== index) {
                throw new Error("Index incoherent");
            }

            selectedIndex = index;
selectedData = data;

selectedPosition = new THREE.Vector3();

if (timeController) {

    timeController.getPosition(
        index,
        selectedPosition
    );

} else {

    selectedPosition.fromBufferAttribute(
        positions,
        index
    );

}

selectedPosition.applyMatrix4(
    stars.matrixWorld
);

            marker.position.copy(selectedPosition);

            const scientificVisibility =
    stars.geometry.attributes.scientificVisible;

marker.visible =
    sphereVisible &&
    (
        !scientificVisibility ||
        scientificVisibility.getX(index) > 0.5
    );

            showDetails(data);

            hrDiagram?.setSelectedSource(index);

            distanceTool?.setSelectedSource(data);

            trajectories?.setSelectedSource(index);

            centerButton.disabled = false;

notifySelection(index);

return true;

        } catch (error) {

            if (
                error.name === "AbortError" ||
                version !== requestVersion
            ) {
                return;
            }

            if (error.name === "TimeoutError") {

    details.textContent =
        "Delai de chargement de la source depasse.";

} else {

    details.textContent =
        "ERREUR : " + formatApiError(error);

}

        }

    }


    function closeSelection() {

    requestVersion++;

    if (activeController) {

        activeController.abort();

    }

    panel.hidden = true;

    marker.visible = false;

    selectedPosition = null;

    selectedIndex = null;

    selectedData = null;

    centerButton.disabled = true;

    notifySelection(null);

    hrDiagram?.setSelectedSource(null);

    distanceTool?.setSelectedSource(null);

    trajectories?.setSelectedSource(null);

}

    canvas.addEventListener("pointerdown", event => {

        if (
    navigation.isFlightMode() ||
    navigation.isLooking() ||
    event.altKey
) {

    pointerStart = null;

    return;

}

        if (!event.isPrimary || event.button !== 0) {
            pointerStart = null;
            return;
        }

        pointerStart = {
            id: event.pointerId,
            x: event.clientX,
            y: event.clientY
        };

    });


    canvas.addEventListener("pointercancel", () => {
        pointerStart = null;
    });


    canvas.addEventListener("pointerup", event => {

        if (
    navigation.isFlightMode() ||
    navigation.isLooking() ||
    event.altKey
) {

    pointerStart = null;

    return;

}

        if (
            !pointerStart ||
            pointerStart.id !== event.pointerId
        ) {
            return;
        }

        const movement = Math.hypot(
            event.clientX - pointerStart.x,
            event.clientY - pointerStart.y
        );

        pointerStart = null;

        if (movement > 5) {
            return;
        }

        const start = performance.now();

        const index = findNearestSource(
            event.clientX,
            event.clientY
        );

        console.log(
            "Recherche source :",
            (performance.now() - start).toFixed(2),
            "ms"
        );

        if (index >= 0) {
            selectSource(index);
        }

    });


    closeButton.addEventListener(
        "click",
        closeSelection
    );


    centerButton.addEventListener("click", () => {

        if (!selectedPosition) {
            return;
        }

        navigation.setMode("orbit");

        if (navigation.flyTo?.(selectedPosition)) {
            return;
        }

        const offset = camera.position.clone()
            .sub(controls.target);

        controls.target.copy(selectedPosition);

        camera.position.copy(selectedPosition)
            .add(offset);

        controls.update();

    });


    function update() {

    if (
        selectedIndex === null ||
        selectedPosition === null
    ) {

        marker.visible = false;

        return;

    }

    const scientificVisibility =
        stars.geometry.attributes.scientificVisible;

    marker.visible =
        sphereVisible &&
        (
            !scientificVisibility ||
            scientificVisibility.getX(selectedIndex) > 0.5
        );

    if (
        timeController &&
        selectedIndex !== null &&
        selectedPosition !== null
    ) {

        timeController.getPosition(
            selectedIndex,
            selectedPosition
        );

        selectedPosition.applyMatrix4(
            stars.matrixWorld
        );

        marker.position.copy(
            selectedPosition
        );

        const revision =
            timeController.getRevision();

        const now = performance.now();

        if (
            selectedData &&
            revision !== lastDetailsRevision &&
            now - lastDetailsUpdate >= 100
        ) {

            showDetails(selectedData);

            lastDetailsRevision = revision;

            lastDetailsUpdate = now;

        }

    }

    const distance = camera.position.distanceTo(
        marker.position
    );

    // Rayon en pixels CSS : la sphere garde la meme taille apparente a toute
    // distance, reste sous le diametre du reticule et ne le masque pas.
    const radius = screenedRadius({
        pixels: SPHERE_TARGET_PIXELS,
        minPx: SPHERE_MIN_PIXELS,
        maxPx: SPHERE_MAX_PIXELS,
        worldPerPixel: worldUnitsPerCssPixel(
            camera,
            distance,
            canvas.clientHeight
        )
    });

    marker.scale.setScalar(
        radius > 0
            ? radius
            : Math.max(0.0001, distance * 0.004)
    );

}


return {
    update,
    selectSource,
    close: closeSelection,

    // La sphere grillagee est optionnelle (DA-R14) : le proprietaire compare
    // « reticule seul » et « reticule + sphere » sans recharger la page.
    setSphereVisible(value) {

        sphereVisible = Boolean(value);

        if (!sphereVisible) {
            marker.visible = false;
        }

        return sphereVisible;

    },

    getSphereVisible() {
        return sphereVisible;
    },

    getSelected() {

        if (selectedIndex === null || selectedPosition === null) {
            return null;
        }

        const visibility =
            stars.geometry.attributes.scientificVisible;

        return {
            index: selectedIndex,
            position: selectedPosition,
            data: selectedData,
            visible: !visibility ||
                visibility.getX(selectedIndex) > 0.5
        };

    }
};

}
