
import * as THREE from "three";

import {
    MAX_SIMULATION_YEARS as MAX_YEARS,
    referenceEpochLabel
} from "./time_science.js";
import {
    arrowHead,
    arrowTipMarker,
    foreshorteningFactor,
    screenedRadius,
    worldUnitsPerCssPixel
} from "./scene_scale.js";

/** Rayon des marqueurs de trajectoire, en pixels CSS (section 9). */
const MARKER_TARGET_PIXELS = 4;

const MARKER_MIN_PIXELS = 2.5;

const MARKER_MAX_PIXELS = 7;
const PC_KM = 149597870.7 * 648000 / Math.PI;
const YEAR_SECONDS = 365.25 * 86400;
const PC_TO_LY = 3.261563777;

export function setupTrajectories(
    stars,
    camera,
    timeController
) {

    const checkbox = document.getElementById(
        "trajectory-enabled"
    );

    const information = document.getElementById(
        "trajectory-information"
    );

    const jumpButton = document.getElementById(
        "trajectory-jump"
    );

    const group = new THREE.Group();

    group.visible = false;

    stars.add(group);

    const positions = stars.geometry.attributes.position;
    const velocities = stars.geometry.attributes.stellarVelocity;

    let selectedIndex = null;
let closestTime = null;
let trajectoryReady = false;

    const origin = new THREE.Vector3();
    const reference = new THREE.Vector3();
    const velocity = new THREE.Vector3();
    const current = new THREE.Vector3();
    const closest = new THREE.Vector3();

const markerWorldPosition = new THREE.Vector3();

const arrowWorldPosition = new THREE.Vector3();

const arrowDirection = new THREE.Vector3(1, 0, 0);

const viewDirection = new THREE.Vector3();

const tipWorldPosition = new THREE.Vector3();

let arrowLength = 0;

    function createLine(color, dashed = false) {

        const geometry = new THREE.BufferGeometry();

        geometry.setAttribute(
            "position",
            new THREE.BufferAttribute(
                new Float32Array(6), 3
            )
        );

        if (dashed) {

    geometry.setAttribute(
        "lineDistance",
        new THREE.BufferAttribute(
            new Float32Array(2), 1
        ).setUsage(THREE.DynamicDrawUsage)
    );

}

        const options = {
            color,
            transparent: true,
            opacity: 0.9,
            depthTest: false,
            depthWrite: false
        };

        const material = dashed
            ? new THREE.LineDashedMaterial({
                ...options,
                dashSize: 0.15,
                gapSize: 0.08
            })
            : new THREE.LineBasicMaterial(options);

        const line = new THREE.Line(
            geometry,
            material
        );

        line.frustumCulled = false;
        line.renderOrder = 103;

        group.add(line);

        return line;
    }

    function setLine(line, a, b) {

        const attribute =
            line.geometry.attributes.position;

        attribute.setXYZ(0, a.x, a.y, a.z);
        attribute.setXYZ(1, b.x, b.y, b.z);

        attribute.needsUpdate = true;

        if (line.material.isLineDashedMaterial) {

    const lineDistance =
        line.geometry.attributes.lineDistance;

    const dx =
        attribute.getX(1) - attribute.getX(0);

    const dy =
        attribute.getY(1) - attribute.getY(0);

    const dz =
        attribute.getZ(1) - attribute.getZ(0);

    const length = Math.sqrt(
        dx * dx + dy * dy + dz * dz
    );

    lineDistance.setX(0, 0);
    lineDistance.setX(1, length);

    lineDistance.needsUpdate = true;

}
    }

    function createMarker(color) {

        const marker = new THREE.Mesh(
            new THREE.SphereGeometry(1, 10, 7),
            new THREE.MeshBasicMaterial({
                color,
                wireframe: true,
                transparent: true,
                opacity: 0.55,
                depthTest: false,
                depthWrite: false
            })
        );

        marker.renderOrder = 104;

        group.add(marker);

        return marker;
    }

    const pastLine = createLine(0xa58aff);
    const futureLine = createLine(0x55c9ef);
    const minimumLine = createLine(0xffd568, true);

    const referenceMarker = createMarker(0xffffff);
    const closestMarker = createMarker(0x55ffb0);

    const arrow = new THREE.ArrowHelper(
        new THREE.Vector3(1, 0, 0),
        origin,
        1,
        0xffaa55
    );

    for (const object of [arrow.line, arrow.cone]) {

        object.material.depthTest = false;
        object.material.depthWrite = false;
        object.renderOrder = 105;

    }

    group.add(arrow);

    // Marqueur d'extremite (DA10). Le cone d'une fleche vue dans son axe
    // n'offre que sa surface laterale de profil : il s'efface presque
    // entierement. Ce point ambre reste centre sur la vraie extremite du
    // vecteur (vitesse x 10 000 ans) et ne remplace jamais la fleche : il
    // n'apparait que lorsque celle-ci est devenue trop courte a l'ecran.
    function createTipMarkerTexture() {

        const size = 32;

        const canvas = document.createElement("canvas");

        canvas.width = size;
        canvas.height = size;

        const context = canvas.getContext("2d");

        if (!context) {
            return null;
        }

        const centre = size / 2;

        const gradient = context.createRadialGradient(
            centre, centre, 0,
            centre, centre, centre
        );

        gradient.addColorStop(0, "rgba(255, 214, 150, 1)");
        gradient.addColorStop(0.45, "rgba(255, 178, 96, 0.85)");
        gradient.addColorStop(1, "rgba(255, 170, 85, 0)");

        context.fillStyle = gradient;
        context.fillRect(0, 0, size, size);

        const texture = new THREE.CanvasTexture(canvas);

        texture.colorSpace = THREE.SRGBColorSpace;

        return texture;

    }

    const tipMarkerTexture = createTipMarkerTexture();

    let tipMarker = null;

    if (tipMarkerTexture) {

        tipMarker = new THREE.Sprite(
            new THREE.SpriteMaterial({
                map: tipMarkerTexture,
                color: 0xffaa55,
                transparent: true,
                opacity: 0,
                // Le marqueur obeit aux plans de coupe et aux occultations :
                // il ne traverse ni le Soleil ni un corps devant lui.
                depthTest: true,
                depthWrite: false
            })
        );

        tipMarker.visible = false;
        tipMarker.renderOrder = 106;

        group.add(tipMarker);

    }

    function format(value, digits = 2) {

        return value.toLocaleString("fr-FR", {
            maximumFractionDigits: digits
        });
    }

    function rebuild() {

    group.visible = false;
    trajectoryReady = false;
    closestTime = null;
    jumpButton.disabled = true;

        if (selectedIndex === null) {

            information.textContent =
                "Aucune source selectionnee.";

            return;
        }

        if (!checkbox.checked) {

            information.textContent =
                "Trajectoire masquee.";

            return;
        }

        const status =
            timeController.getMotionStatus(
                selectedIndex
            );

        if (status !== 2) {

            information.textContent =
                "Trajectoire indisponible : " +
                "cinematique incomplete.";

            return;
        }

        reference.fromBufferAttribute(
            positions,
            selectedIndex
        );

        velocity.fromBufferAttribute(
            velocities,
            selectedIndex
        );

        const speedSquared = velocity.lengthSq();

        if (
            !Number.isFinite(speedSquared) ||
            speedSquared <= 0
        ) {

            information.textContent =
                "Vecteur vitesse nul ou invalide.";

            return;
        }

        const past = reference.clone().addScaledVector(
            velocity, -MAX_YEARS
        );

        const future = reference.clone().addScaledVector(
            velocity, MAX_YEARS
        );

        setLine(pastLine, past, reference);
        setLine(futureLine, reference, future);

        referenceMarker.position.copy(reference);

        const speed =
            Math.sqrt(speedSquared)
            * PC_KM / YEAR_SECONDS;

        const time =
            -reference.dot(velocity) / speedSquared;

        let message =
            "Vitesse spatiale estimee : " +
            format(speed) + " km/s.";

        const withinHorizon =
            Number.isFinite(time) &&
            Math.abs(time) <= MAX_YEARS;

        closestMarker.visible = withinHorizon;
        minimumLine.visible = withinHorizon;

        if (withinHorizon) {

            closestTime = time;

            closest.copy(reference).addScaledVector(
                velocity,
                time
            );

            closestMarker.position.copy(closest);

            setLine(
                minimumLine,
                origin,
                closest
            );

            const distance = closest.length();

            message +=
                "\nPassage au plus pres : " +
                format(time, 1) +
                " ans / " + referenceEpochLabel() + ".";

            message +=
                "\nDistance minimale : " +
                format(distance, 5) +
                " pc (" +
                format(distance * PC_TO_LY, 5) +
                " a.l.).";

            jumpButton.disabled = false;

        } else {

            message +=
                "\nPassage au plus pres hors " +
                "de la plage simulee.";

        }

        arrowDirection.copy(velocity).normalize();

        arrow.setDirection(arrowDirection);

        arrowLength =
    velocity.length() * 10000;

        // Valeur provisoire : `update` la remplace par une pointe
        // dimensionnee en pixels des la premiere image.
        arrow.setLength(
            arrowLength,
            arrowLength * 0.06,
            arrowLength * 0.05
        );

        information.textContent = message;

trajectoryReady = true;

update();
    }

    function setSelectedSource(index) {

        selectedIndex = index;

        rebuild();
    }

    const trajectoryMarkers = [
    referenceMarker,
    closestMarker
];

    function update() {

    if (!trajectoryReady || selectedIndex === null) {

        group.visible = false;

        return;

    }

    const scientificVisibility =
        stars.geometry.attributes.scientificVisible;

    group.visible =
        !scientificVisibility ||
        scientificVisibility.getX(selectedIndex) > 0.5;

    if (!group.visible) {
        return;
    }

        timeController.getPosition(
            selectedIndex,
            current
        );

        arrow.position.copy(current);

        arrow.getWorldPosition(arrowWorldPosition);

const arrowDistance =
    camera.position.distanceTo(
        arrowWorldPosition
    );

// Vecteur vu sous un angle : la longueur projetee vaut la longueur monde
// multipliee par le sinus de l'angle de visee. Dans l'axe, elle s'annule.
viewDirection.copy(camera.position)
    .sub(arrowWorldPosition)
    .normalize();

const alignment =
    Math.abs(arrowDirection.dot(viewDirection));

// Pointe dimensionnee en pixels CSS : sa taille ne depend plus de la
// longueur scientifique du vecteur ni de la proximite de la camera. C'est
// cette conversion qui supprime le « polygone orange » (DA-R15).
const worldPerPixel = worldUnitsPerCssPixel(
    camera,
    arrowDistance,
    window.innerHeight
);

const projectedLength =
    arrowLength * foreshorteningFactor(alignment);

const arrowScreenLength = worldPerPixel > 0
    ? projectedLength / worldPerPixel
    : 0;

const head = arrowHead({
    screenLength: arrowScreenLength,
    arrowLength,
    worldPerPixel
});

arrow.setLength(
    arrowLength,
    Math.max(head.headLength, arrowLength * 0.0001),
    Math.max(head.headWidth, arrowLength * 0.0001)
);

// Extremite reelle du vecteur, puis marqueur ambre proportionne en pixels.
// La transition d'opacite est continue : aucun saut quand la fleche change
// de lisibilite en tournant autour de son axe.
tipWorldPosition.copy(arrowWorldPosition)
    .addScaledVector(arrowDirection, arrowLength);

const tip = arrowTipMarker({ screenLength: arrowScreenLength });

if (tipMarker) {

    const tipWorldPerPixel = worldUnitsPerCssPixel(
        camera,
        camera.position.distanceTo(tipWorldPosition),
        window.innerHeight
    );

    const tipScale = tip.pixels * tipWorldPerPixel;

    if (tip.visible && tipScale > 0) {

        tipMarker.visible = true;
        tipMarker.position.copy(tipWorldPosition);
        tipMarker.scale.setScalar(tipScale);
        tipMarker.material.opacity = 0.9 * tip.opacity;

    } else {

        tipMarker.visible = false;

    }

}

        for (const marker of trajectoryMarkers) {

            if (!marker.visible) {
                continue;
            }

            marker.getWorldPosition(markerWorldPosition);

const distance =
    camera.position.distanceTo(
        markerWorldPosition
    );

            // Taille apparente bornee : un marqueur reste un repere fin, il
            // ne devient jamais une boule au zoom.
            const radius = screenedRadius({
                pixels: MARKER_TARGET_PIXELS,
                minPx: MARKER_MIN_PIXELS,
                maxPx: MARKER_MAX_PIXELS,
                worldPerPixel: worldUnitsPerCssPixel(
                    camera,
                    distance,
                    window.innerHeight
                )
            });

            marker.scale.setScalar(
                radius > 0
                    ? radius
                    : Math.max(0.0001, distance * 0.004)
            );
        }
    }

    checkbox.addEventListener("change", rebuild);

    jumpButton.addEventListener("click", () => {

        if (closestTime === null) {
            return;
        }

        timeController.setEpoch(closestTime);

        document.getElementById("dock")
            ?.classList.remove("col");

        document.getElementById("dock-toggle")
            ?.setAttribute("aria-expanded", "true");

        update();
    });

    rebuild();

    return {
        setSelectedSource,
        update
    };
}
