
import * as THREE from "three";
import { isMotionActive } from "./time_science.js";
export function setupScientificFilters(
    geometry,
    scientificData,
    originData = null,
    originCodes = []
) {

    const magnitudes =
        geometry.attributes.absoluteMagnitude.array;

    const magnitudeValid =
        geometry.attributes.magnitudeValid.array;

    const count =
        geometry.attributes.position.count;

    if (scientificData.length !== count * 5) {

        throw new Error(
            "Donnees scientifiques incoherentes."
        );

    }

    const visibility = new Float32Array(count);

    visibility.fill(1);

    const visibilityAttribute =
        new THREE.BufferAttribute(visibility, 1);

    visibilityAttribute.setUsage(
        THREE.DynamicDrawUsage
    );

    geometry.setAttribute(
        "scientificVisible",
        visibilityAttribute
    );

    const get = id =>
        document.getElementById(id);

    const controls = {

        distanceEnabled: get("filter-distance-enabled"),
        distance: get("filter-distance"),

        magnitudeEnabled: get("filter-magnitude-enabled"),
        magnitudeMin: get("filter-magnitude-min"),
        magnitudeMax: get("filter-magnitude-max"),

        colorEnabled: get("filter-color-enabled"),
        colorMin: get("filter-color-min"),
        colorMax: get("filter-color-max"),

        snrEnabled: get("filter-snr-enabled"),
        snr: get("filter-snr"),

        radialVelocity: get("filter-rv"),
        properMotion: get("filter-pm"),
        colorAvailable: get("filter-color-available"),

        // Origine astrometrique : un filtre independant du profil. Il
        // selectionne une population, il ne qualifie pas la distance.
        origin: get("filter-origin")

    };

    const originCountLabel = get("filter-origin-count");

    const originLabels = new Map(
        (originCodes ?? []).map(entry => [Number(entry.code), entry.label])
    );

    const countLabel = get("filter-count");

    const percentLabel = get("filter-percent");

    const timeLabel = get("filter-time");

    let retainedCount = count;

    const baseVisibility = new Uint8Array(count);

baseVisibility.fill(1);

let hrRegion = null;

const listeners = new Set();

    let scheduled = false;

    let timeController = null;

let lastFilteredEpoch = null;
let lastFilteredPartial = null;

const positions =
    geometry.attributes.position.array;

const velocities =
    geometry.attributes.stellarVelocity.array;

const statuses =
    geometry.attributes.motionStatus.array;

    function updateLabels() {

        get("filter-distance-label").textContent =
            controls.distance.value + " pc";

        get("filter-magnitude-label").textContent =
            controls.magnitudeMin.value +
            " a " +
            controls.magnitudeMax.value;

        get("filter-color-label").textContent =
            controls.colorMin.value +
            " a " +
            controls.colorMax.value;

        get("filter-snr-label").textContent =
            controls.snr.value;

        controls.distance.disabled =
            !controls.distanceEnabled.checked;

        controls.magnitudeMin.disabled =
            !controls.magnitudeEnabled.checked;

        controls.magnitudeMax.disabled =
            !controls.magnitudeEnabled.checked;

        controls.colorMin.disabled =
            !controls.colorEnabled.checked;

        controls.colorMax.disabled =
            !controls.colorEnabled.checked;

        controls.snr.disabled =
            !controls.snrEnabled.checked;

    }

    function applyFilters(temporalUpdate = false) {

        const start = performance.now();

        updateLabels();

        const distanceEnabled =
            controls.distanceEnabled.checked;

        const magnitudeEnabled =
            controls.magnitudeEnabled.checked;

        const colorEnabled =
            controls.colorEnabled.checked;

        const snrEnabled =
            controls.snrEnabled.checked;

        const maxDistance =
            Number(controls.distance.value);

        const maxDistanceSquared =
    maxDistance * maxDistance;

const epoch =
    timeController?.getEpoch() ?? 0;

const includePartial =
    timeController?.includesPartial() ?? false;

lastFilteredEpoch = epoch;
lastFilteredPartial = includePartial;

        const minMagnitude = Math.min(
            Number(controls.magnitudeMin.value),
            Number(controls.magnitudeMax.value)
        );

        const maxMagnitude = Math.max(
            Number(controls.magnitudeMin.value),
            Number(controls.magnitudeMax.value)
        );

        const minColor = Math.min(
            Number(controls.colorMin.value),
            Number(controls.colorMax.value)
        );

        const maxColor = Math.max(
            Number(controls.colorMin.value),
            Number(controls.colorMax.value)
        );

        const minSnr =
            Number(controls.snr.value);

        const requireRv =
            controls.radialVelocity.checked;

        const requirePm =
            controls.properMotion.checked;

        const requireColor =
            controls.colorAvailable.checked;

        const originCode =
            controls.origin ? Number(controls.origin.value) : 0;

        let originCount = 0;

        retainedCount = 0;

let baseChanged = false;
let visibilityChanged = false;

for (let i = 0; i < count; i++) {

            const offset = i * 5;

            const bpRp =
                scientificData[offset + 1];

            const snr =
                scientificData[offset + 2];

            const hasPm =
                scientificData[offset + 3] > 0.5;

            const hasRv =
                scientificData[offset + 4] > 0.5;

            let visible = true;

            if (distanceEnabled) {

    if (
        epoch !== 0 &&
        isMotionActive(
            statuses[i],
            includePartial
        )
    ) {

        const p = i * 3;

        const x =
            positions[p] +
            velocities[p] * epoch;

        const y =
            positions[p + 1] +
            velocities[p + 1] * epoch;

        const z =
            positions[p + 2] +
            velocities[p + 2] * epoch;

        const distanceSquared =
            x * x + y * y + z * z;

        visible =
            Number.isFinite(distanceSquared) &&
            distanceSquared <= maxDistanceSquared;

    } else {

        const distance =
            scientificData[offset];

        visible =
            Number.isFinite(distance) &&
            distance <= maxDistance;

    }

}

            if (
                visible &&
                magnitudeEnabled &&
                (
                    magnitudeValid[i] < 0.5 ||
                    magnitudes[i] < minMagnitude ||
                    magnitudes[i] > maxMagnitude
                )
            ) {

                visible = false;

            }

            if (
                visible &&
                colorEnabled &&
                (
                    !Number.isFinite(bpRp) ||
                    bpRp < minColor ||
                    bpRp > maxColor
                )
            ) {

                visible = false;

            }

            if (
                visible &&
                snrEnabled &&
                (
                    !Number.isFinite(snr) ||
                    snr < minSnr
                )
            ) {

                visible = false;

            }

            if (
                visible &&
                originCode > 0 &&
                originData !== null &&
                originData[i] !== originCode
            ) {

                visible = false;

            }

            if (requireRv && !hasRv) {

                visible = false;

            }

            if (requirePm && !hasPm) {

                visible = false;

            }

            if (
                requireColor &&
                !Number.isFinite(bpRp)
            ) {

                visible = false;

            }

            const nextBaseVisibility = visible ? 1 : 0;

if (baseVisibility[i] !== nextBaseVisibility) {

    baseVisibility[i] = nextBaseVisibility;
    baseChanged = true;

}

if (visible && hrRegion !== null) {

    const magnitude = magnitudes[i];

    visible = (
        magnitudeValid[i] > 0.5 &&
        Number.isFinite(bpRp) &&

        bpRp >= hrRegion.colorMin &&
        bpRp <= hrRegion.colorMax &&

        magnitude >= hrRegion.magMin &&
        magnitude <= hrRegion.magMax
    );

}

const nextVisibility = visible ? 1 : 0;

if (visibility[i] !== nextVisibility) {

    visibility[i] = nextVisibility;
    visibilityChanged = true;

}

            if (visible) {

                retainedCount++;

                if (originData !== null && originData[i] === originCode) {
                    originCount++;
                }

            }

        }

        if (visibilityChanged) {

    visibilityAttribute.needsUpdate = true;

}

        // La ligne « Apres filtres » ne porte que son effectif : le total du
        // catalogue a sa propre ligne, dans le meme bloc (DR4-08).
        countLabel.textContent =
            retainedCount.toLocaleString("fr-FR");

        percentLabel.textContent =
            (
                count > 0
                    ? 100 * retainedCount / count
                    : 0
            ).toFixed(2) + " %";

        timeLabel.textContent =
            "Filtrage : " +
            (performance.now() - start).toFixed(2) +
            " ms";

        if (originCountLabel) {

            originCountLabel.textContent = originCode > 0
                ? (
                    (originLabels.get(originCode) ?? "Origine") +
                    " · " +
                    originCount.toLocaleString("fr-FR") +
                    " source" + (originCount > 1 ? "s" : "")
                )
                : "Toutes origines · " +
                    retainedCount.toLocaleString("fr-FR") +
                    " source" + (retainedCount > 1 ? "s" : "");

        }

        if (
    !temporalUpdate ||
    baseChanged ||
    visibilityChanged
) {

    for (const listener of listeners) {

        listener();

    }

}

    }

    function scheduleUpdate() {

        if (scheduled) {
            return;
        }

        scheduled = true;

        requestAnimationFrame(() => {

            scheduled = false;

            applyFilters();

        });

    }

    for (const element of Object.values(controls)) {

        if (!element) {
            continue;
        }

        element.addEventListener(
            "input",
            scheduleUpdate
        );

        element.addEventListener(
            "change",
            scheduleUpdate
        );

    }

    get("filter-reset").addEventListener(
        "click",
        () => {

            for (
                const element of Object.values(controls)
            ) {

                if (!element) {
                    continue;
                }

                if (element.type === "checkbox") {

                    element.checked = false;

                } else {

                    element.value = element.defaultValue;

                }

            }

            hrRegion = null;

            applyFilters();

        }
    );

    applyFilters();

    return {

    applyFilters,

    setTimeController(controller) {

        timeController = controller;

        applyFilters();

    },

    updateTime() {

        if (
            !timeController ||
            !controls.distanceEnabled.checked
        ) {

            return;

        }

        const epoch =
            timeController.getEpoch();

        const includePartial =
            timeController.includesPartial();

        if (
            epoch === lastFilteredEpoch &&
            includePartial === lastFilteredPartial
        ) {

            return;

        }

        applyFilters(true);

    },

    getRetainedCount: () => retainedCount,

    getOriginCode: () =>
        controls.origin ? Number(controls.origin.value) : 0,

    isVisible: index =>
        visibility[index] > 0.5,

    isBaseVisible: index =>
        baseVisibility[index] === 1,

    getHRRegion: () =>
        hrRegion === null
            ? null
            : { ...hrRegion },

    setHRRegion(region) {

        hrRegion = region === null
            ? null
            : { ...region };

        applyFilters();

    },

    subscribe(listener) {

        listeners.add(listener);

        return () => listeners.delete(listener);

    }

};

}
