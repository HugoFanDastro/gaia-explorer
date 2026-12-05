
import * as THREE from "three";

import {

    measureDistance,

    computeTravelTime,

    LIGHT_SPEED_KM_S

} from "./distance_science.js";

import {

    screenedRadius,

    worldUnitsPerCssPixel

} from "./scene_scale.js";


export function setupDistanceTool(
    scene,
    camera,
    controls,
    navigation,
    timeController = null,
    stars = null,
    catalogueRelease
) {

    const panel =
        document.getElementById("distance-panel");

    const pointALabel =
        document.getElementById("distance-point-a");

    const pointBLabel =
        document.getElementById("distance-point-b");

    const selectedLabel =
        document.getElementById("distance-current");

    const results =
        document.getElementById("distance-results");

    const travelYears =
        document.getElementById("travel-years");

    const travelDays =
        document.getElementById("travel-days");

    const speedInput =
        document.getElementById("distance-speed");

    const speedUnit =
        document.getElementById("distance-speed-unit");

    const setAButton =
        document.getElementById("distance-set-a");

    const setBButton =
        document.getElementById("distance-set-b");

    const focusButton =
        document.getElementById("distance-focus");

    let selectedSource = null;

    let pointA = null;

    let pointB = null;

    let measurement = null;

    let lastTimeRevision = -1;
let lastMeasurementRevision = -1;

let lastTemporalRefresh = 0;

const simulatedPosition = new THREE.Vector3();

function updatePointPosition(point) {

    if (
        !point ||
        !timeController ||
        !stars ||
        !Number.isInteger(point.index)
    ) {

        return;

    }

    timeController.getPosition(
        point.index,
        simulatedPosition
    );

    simulatedPosition.applyMatrix4(
        stars.matrixWorld
    );

    point.position.x = simulatedPosition.x;

    point.position.y = simulatedPosition.y;

    point.position.z = simulatedPosition.z;

}

    const sun = {

        sourceId: "sun",

        label: "Soleil",

        position: {

            x: 0,

            y: 0,

            z: 0

        }

    };


    const lineGeometry =
        new THREE.BufferGeometry();

    const linePositions =
        new Float32Array(6);

    const lineAttribute =
        new THREE.BufferAttribute(
            linePositions,
            3
        );

    lineGeometry.setAttribute(
        "position",
        lineAttribute
    );

    const lineMaterial =
        new THREE.LineBasicMaterial({

            color: 0x69b7ff,

            transparent: true,

            opacity: 0.9,

            depthTest: false

        });

    const line =
        new THREE.Line(
            lineGeometry,
            lineMaterial
        );

    line.visible = false;

    line.renderOrder = 101;

    line.frustumCulled = false;

    scene.add(line);


    function createMarker(color) {

        const marker = new THREE.Mesh(

            new THREE.SphereGeometry(
                1,
                16,
                12
            ),

            new THREE.MeshBasicMaterial({

                color,

                wireframe: true,

                transparent: true,

                opacity: 0.5,

                depthTest: false,

                depthWrite: false

            })

        );

        marker.visible = false;

        marker.renderOrder = 102;

        scene.add(marker);

        return marker;

    }


    const markerA = createMarker(0xffda65);

    const markerB = createMarker(0xff9475);

    const measurementGroup = new THREE.Group();

measurementGroup.add(line, markerA, markerB);

scene.add(measurementGroup);

measurementGroup.visible = !panel.hidden;

    function format(value, digits = 4) {

        return value.toLocaleString("fr-FR", {

            maximumFractionDigits: digits

        });

    }


    function addResult(label, value) {

        const row = document.createElement("div");

        row.className = "distance-result-row";

        const name = document.createElement("span");

        name.textContent = label;

        const content =
            document.createElement("strong");

        content.textContent = value;

        row.append(name, content);

        results.appendChild(row);

    }


    function updateTravel() {

        if (!travelYears || !travelDays) {
            return;
        }

        if (measurement === null) {

            travelYears.textContent = "—";
            travelDays.textContent = "";

            return;

        }

        const input = Number(speedInput.value);

        let speed = input;

        if (speedUnit.value === "percent-c") {

            speed =
                input / 100 *
                LIGHT_SPEED_KM_S;

        }

        try {

            const travel = computeTravelTime(

                measurement.km,

                speed

            );

            travelYears.textContent =
                format(travel.years, 6) + " ans";

            travelDays.textContent =
                "soit " +
                format(travel.days, 2) +
                " jours, à vitesse constante.";

        } catch {

            travelYears.textContent = "—";

            travelDays.textContent =
                "Indique une vitesse strictement " +
                "positive et inférieure ou égale à c.";

        }

    }


    function updateMarker(marker, point) {

        marker.visible = point !== null;

        if (point === null) {

            return;

        }

        marker.position.set(

            point.position.x,

            point.position.y,

            point.position.z

        );

    }


    function refresh() {

        if (measurement !== null) {
            navigation?.stopAutoRotation?.("measurement");
        }

    if (timeController) {
        lastMeasurementRevision =
            timeController.getRevision();
    }

        updatePointPosition(selectedSource);

updatePointPosition(pointA);

updatePointPosition(pointB);

        selectedLabel.textContent =
            selectedSource?.label ||
            "Aucune source selectionnee";

        setAButton.disabled =
            selectedSource === null;

        setBButton.disabled =
            selectedSource === null;

        pointALabel.textContent =
            pointA?.label || "Non defini";

        pointBLabel.textContent =
            pointB?.label || "Non defini";

        updateMarker(markerA, pointA);

        updateMarker(markerB, pointB);

        results.replaceChildren();

        measurement = null;

        line.visible = false;

        focusButton.disabled = true;

        if (
            pointA === null ||
            pointB === null
        ) {

            results.textContent =

                "Definis les deux points " +

                "pour calculer la distance.";

            updateTravel();

            return;

        }

        measurement = measureDistance(

            pointA.position,

            pointB.position

        );

        linePositions.set([

            pointA.position.x,

            pointA.position.y,

            pointA.position.z,

            pointB.position.x,

            pointB.position.y,

            pointB.position.z

        ]);

        lineAttribute.needsUpdate = true;

        line.visible = measurement.pc > 0;

        focusButton.disabled = false;

        addResult(

            "Parsecs",

            format(measurement.pc, 6) + " pc"

        );

        addResult(

            "Annees-lumiere",

            format(measurement.ly, 6) + " al"

        );

        addResult(

            "Unites astronomiques",

            format(measurement.au, 2) + " UA"

        );

        addResult(

            "Kilometres",

            measurement.km.toExponential(6) + " km"

        );

        addResult(

            "Temps de trajet de la lumiere",

            format(
                measurement.lightTravelYears,
                6
            ) + " ans"

        );

        updateTravel();

    }


    function setSelectedSource(data) {

        if (data === null) {

            selectedSource = null;

            refresh();

            return;

        }

        const position = data.position_pc;

        if (
            !position ||
            !Number.isFinite(position.x) ||
            !Number.isFinite(position.y) ||
            !Number.isFinite(position.z)
        ) {

            selectedSource = null;

            refresh();

            return;

        }

        selectedSource = {

            index: data.index,

            sourceId: String(data.source_id),

            label: "Gaia " + catalogueRelease + " " + data.source_id,

            position: {

                x: position.x,

                y: position.y,

                z: position.z

            }

        };

        refresh();

    }


    setAButton.addEventListener("click", () => {

        if (selectedSource !== null) {

            pointA = selectedSource;

            refresh();

        }

    });


    setBButton.addEventListener("click", () => {

        if (selectedSource !== null) {

            pointB = selectedSource;

            refresh();

        }

    });


    document.getElementById("distance-sun-a")
        .addEventListener("click", () => {

            pointA = sun;

            refresh();

        });


    document.getElementById("distance-sun-b")
        .addEventListener("click", () => {

            pointB = sun;

            refresh();

        });


    document.getElementById("distance-clear")
        .addEventListener("click", () => {

            pointA = null;

            pointB = null;

            refresh();

        });


    document.getElementById("distance-swap")
        .addEventListener("click", () => {

            [pointA, pointB] = [pointB, pointA];

            refresh();

        });


    focusButton.addEventListener("click", () => {

        refresh();

        if (measurement === null) {
            return;
        }

        navigation.setMode("orbit");

        const midpoint = new THREE.Vector3(
            measurement.midpoint.x,
            measurement.midpoint.y,
            measurement.midpoint.z
        );

        const direction = camera.position.clone()
            .sub(controls.target);

        if (direction.lengthSq() < 1e-12) {
            direction.set(1, 0.5, 1);
        }

        direction.normalize();

        const verticalFov =
            THREE.MathUtils.degToRad(camera.fov);

        const horizontalFov = 2 * Math.atan(
            Math.tan(verticalFov / 2) *
            camera.aspect
        );

        const fov = Math.min(verticalFov, horizontalFov);

        const radius = Math.max(measurement.pc / 2, 0.01);

        const distance = Math.max(
            controls.minDistance,
            radius / Math.sin(fov / 2) * 1.3
        );

        if (navigation.flyTo?.(midpoint, { distance })) {
            return;
        }

        controls.target.copy(midpoint);

        camera.position.copy(midpoint)
            .addScaledVector(direction, distance);

        controls.update();

    });


    speedInput.addEventListener(
        "input",
        updateTravel
    );

    speedUnit.addEventListener(
        "change",
        updateTravel
    );


    function setVisible(visible) {

        const shown = Boolean(visible);

        panel.hidden = !shown;

        measurementGroup.visible = shown;

        if (shown) {
            refresh();
        }

        return shown;

    }


        function update() {

        if (panel.hidden) {
            return;
        }

        if (timeController) {

            const revision =
                timeController.getRevision();

            const now = performance.now();

            if (revision !== lastTimeRevision) {

                updatePointPosition(pointA);
                updatePointPosition(pointB);

                updateMarker(markerA, pointA);
                updateMarker(markerB, pointB);

                if (pointA && pointB) {

                    linePositions.set([
                        pointA.position.x,
                        pointA.position.y,
                        pointA.position.z,
                        pointB.position.x,
                        pointB.position.y,
                        pointB.position.z
                    ]);

                    lineAttribute.needsUpdate = true;

                    line.visible =
                        pointA.position.x !== pointB.position.x ||
                        pointA.position.y !== pointB.position.y ||
                        pointA.position.z !== pointB.position.z;
                }

                lastTimeRevision = revision;
            }

            if (
                pointA &&
                pointB &&
                revision !== lastMeasurementRevision &&
                now - lastTemporalRefresh >= 100
            ) {

                refresh();

                lastTemporalRefresh = now;
            }
        }

        for (const marker of [markerA, markerB]) {

            if (!marker.visible) {
                continue;
            }

            const distance =
                camera.position.distanceTo(marker.position);

            // Meme convention que les autres reperes : taille en pixels,
            // bornee, donc secondaire par rapport au champ stellaire.
            const radius = screenedRadius({
                pixels: 5,
                minPx: 2.5,
                maxPx: 8,
                worldPerPixel: worldUnitsPerCssPixel(
                    camera,
                    distance,
                    window.innerHeight
                )
            });

            marker.scale.setScalar(
                radius > 0
                    ? radius
                    : Math.max(0.0001, distance * 0.005)
            );
        }
    }

    refresh();

    return {
        update,
        setSelectedSource,
        setVisible
    };
}
