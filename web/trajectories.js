
import * as THREE from "three";

import {
    MAX_SIMULATION_YEARS as MAX_YEARS,
    referenceEpochLabel
} from "./time_science.js";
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
            new THREE.SphereGeometry(1, 16, 16),
            new THREE.MeshBasicMaterial({
                color,
                wireframe: true,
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

        arrow.setDirection(
            velocity.clone().normalize()
        );

        arrowLength =
    velocity.length() * 10000;

        arrow.setLength(
            arrowLength,
            arrowLength * 0.15,
            arrowLength * 0.08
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

const headLength = Math.min(
    arrowLength * 0.50,
    Math.max(
        arrowLength * 0.25,
        arrowDistance * 0.025
    )
);

const headWidth = Math.min(
    arrowLength * 0.50,
    Math.max(
        arrowLength * 0.18,
        arrowDistance * 0.020
    )
);

arrow.setLength(
    arrowLength,
    headLength,
    headWidth
);

        for (const marker of trajectoryMarkers) {

            if (!marker.visible) {
                continue;
            }

            marker.getWorldPosition(markerWorldPosition);

const distance =
    camera.position.distanceTo(
        markerWorldPosition
    );

            marker.scale.setScalar(
                Math.max(0.0001, distance * 0.006)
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
