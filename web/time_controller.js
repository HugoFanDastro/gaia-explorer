
import {
    REFERENCE_EPOCH,
    MAX_SIMULATION_YEARS,
    referenceEpochLabel,
    validateEpoch,
    advanceEpoch,
    isMotionActive
} from "./time_science.js";


export function setupTimeController(
    geometry,
    material,
    metadata,
    options = {}
) {

    const positions = geometry.attributes.position;
    const velocities = geometry.attributes.stellarVelocity;
    const statuses = geometry.attributes.motionStatus;

    const get = id => document.getElementById(id);

    const slider = get("time-slider");
    const epochLabel = get("time-epoch");
    const relativeLabel = get("time-relative");
    const playButton = get("time-play");
    const directionButton = get("time-direction");
    const resetButton = get("time-reset");
    const speedInput = get("time-speed");
    const partialInput = get("time-partial");
    const activeLabel = get("time-active");
    const fixedLabel = get("time-fixed");
    const warningLabel = get("time-warning");

    // DR4-09-B : message d'adaptation quand l'epoque demandee n'existe pas
    // dans le catalogue charge (horizon plus court, par exemple).
    const adaptationLabel = get("time-adaptation");

    // DR4-09-B : message d'adaptation quand l'epoque demandee n'existe pas
    // dans le catalogue charge (horizon plus court, par exemple).

        const formatYears = value =>
        value.toLocaleString("fr-FR");

    slider.min = String(-MAX_SIMULATION_YEARS);
    slider.max = String(MAX_SIMULATION_YEARS);
    slider.value = "0";

    get("time-min-limit").textContent =
        "-" + formatYears(MAX_SIMULATION_YEARS) + " ans";

    get("time-max-limit").textContent =
        "+" + formatYears(MAX_SIMULATION_YEARS) + " ans";

    resetButton.textContent =
        referenceEpochLabel();

    get("trajectory-reference-epoch").textContent =
        referenceEpochLabel();

    get("trajectory-horizon").textContent =
        formatYears(MAX_SIMULATION_YEARS);

    let deltaYears = 0;
    let includePartial = false;
    let playing = false;
    let direction = 1;

    let lastTime = performance.now();
    let revision = 0;

    function updateInterface() {

        slider.value = String(Math.round(deltaYears));

        epochLabel.textContent = deltaYears === 0
            ? referenceEpochLabel()
            : referenceEpochLabel() +
                (deltaYears > 0 ? " + " : " − ") +
                Math.abs(Math.round(deltaYears))
                    .toLocaleString("fr-FR") +
                " a";

        relativeLabel.textContent =
            "année julienne " +
            (REFERENCE_EPOCH + deltaYears)
                .toLocaleString("fr-FR", {
                    maximumFractionDigits: 1
                });

        playButton.setAttribute(
            "aria-label",
            playing
                ? "Mettre la simulation temporelle en pause"
                : "Lancer la simulation temporelle"
        );

        playButton.setAttribute(
            "aria-pressed",
            playing ? "true" : "false"
        );

        const playIcon = playButton.querySelector("use");

        if (playIcon) {

            playIcon.setAttribute(
                "href",
                playing ? "#i-pau" : "#i-play"
            );

        }

        directionButton.textContent =
            direction === 1
                ? "Vers le futur"
                : "Vers le passe";

        const active =
            metadata.motion_complete_count +
            (
                includePartial
                    ? metadata.motion_partial_count
                    : 0
            );

        activeLabel.textContent =
            active.toLocaleString("fr-FR");

        fixedLabel.textContent =
            (metadata.source_count - active)
                .toLocaleString("fr-FR");

        warningLabel.hidden = !includePartial;

    }

    function showAdaptation(adaptation) {

        if (!adaptationLabel) {
            return;
        }

        if (!adaptation) {

            adaptationLabel.hidden = true;
            adaptationLabel.textContent = "";

            return;

        }

        adaptationLabel.hidden = false;

        adaptationLabel.textContent =
            "Époque demandée J" +
            Number(adaptation.requestedYear).toFixed(1) +
            " hors limites de ce catalogue (±" +
            formatYears(adaptation.horizonYears) +
            " ans autour de J" +
            Number(adaptation.referenceYear).toFixed(1) +
            ") : appliquée à J" +
            Number(adaptation.appliedYear).toFixed(1) + ".";

    }

    function synchronize() {

        material.uniforms.uDeltaYears.value =
            deltaYears;

        material.uniforms.uIncludePartial.value =
            includePartial;

        revision++;

        updateInterface();

    }

    function setEpoch(value) {

        deltaYears = validateEpoch(value);

        synchronize();

    }

    function getPosition(index, target) {

        if (
            !Number.isInteger(index) ||
            index < 0 ||
            index >= positions.count
        ) {

            throw new RangeError(
                "Index de source invalide."
            );

        }

        target.fromBufferAttribute(
            positions,
            index
        );

        if (
            isMotionActive(
                statuses.getX(index),
                includePartial
            )
        ) {

            target.x +=
                velocities.getX(index) * deltaYears;

            target.y +=
                velocities.getY(index) * deltaYears;

            target.z +=
                velocities.getZ(index) * deltaYears;

        }

        return target;

    }

    slider.addEventListener("input", () => {

        playing = false;

        setEpoch(Number(slider.value));

    });

    playButton.addEventListener("click", () => {

        playing = !playing;

        lastTime = performance.now();

        updateInterface();

    });

    directionButton.addEventListener("click", () => {

        direction *= -1;

        updateInterface();

    });

    resetButton.addEventListener("click", () => {

        playing = false;

        setEpoch(0);

    });

    partialInput.addEventListener("change", () => {

        includePartial = partialInput.checked;

        synchronize();

    });

    document.addEventListener(
        "visibilitychange",
        () => {

            playing = false;

            lastTime = performance.now();

            updateInterface();

        }
    );

    function update() {

        const now = performance.now();

        const dt = Math.min(
            (now - lastTime) / 1000,
            0.1
        );

        lastTime = now;

        if (!playing) {
            return;
        }

        const nextEpoch = advanceEpoch(
            deltaYears,
            dt,
            Number(speedInput.value),
            direction
        );

        if (
            Math.abs(nextEpoch) >=
            MAX_SIMULATION_YEARS
        ) {

            playing = false;

        }

        setEpoch(nextEpoch);

    }

    // DR4-09-B : reprise de l'etat temporel memorise avant le rechargement.
    // L'epoque appliquee est deja convertie en decalage du catalogue courant :
    // la date absolue est conservee, pas la position du curseur.
    const restore = options.restore ?? null;

    if (restore && Number.isFinite(restore.deltaYears)) {

        try {
            deltaYears = validateEpoch(restore.deltaYears);
        } catch {
            deltaYears = 0;
        }

        includePartial = Boolean(restore.includePartial);
        partialInput.checked = includePartial;

        direction = restore.direction === -1 ? -1 : 1;
        playing = Boolean(restore.playing);

        if (Number.isFinite(restore.speed)) {

            const value = String(restore.speed);

            if (
                Array.from(speedInput.options)
                    .some(option => option.value === value)
            ) {
                speedInput.value = value;
            }

        }

        showAdaptation(restore.epochAdaptation);

    }

        synchronize();

    slider.disabled = false;

    return {

    update,

    resetClock() {

        lastTime = performance.now();

    },

    setEpoch,

        getPosition,

        // Etat complet de la frise, pour le figer avant un rechargement.
        getState: () => ({
            deltaYears,
            epochYear: REFERENCE_EPOCH + deltaYears,
            playing,
            direction,
            speed: Number(speedInput.value),
            includePartial
        }),

        getEpoch: () => deltaYears,

        getRevision: () => revision,

        includesPartial: () => includePartial,

        getMotionStatus: index =>
            statuses.getX(index)

    };

}
