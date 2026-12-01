
export let REFERENCE_EPOCH = 2016.0;

export let MAX_SIMULATION_YEARS = 100000;

let timeConfigurationInitialized = false;


export function configureTimeScience(metadata) {

    const epoch = metadata.reference_epoch;
    const horizon = metadata.max_simulation_years;

    if (
        !Number.isFinite(epoch) ||
        epoch <= 0 ||
        !Number.isSafeInteger(horizon) ||
        horizon <= 0
    ) {

        throw new Error(
            "Configuration temporelle invalide."
        );

    }

    if (
        timeConfigurationInitialized &&
        (
            REFERENCE_EPOCH !== epoch ||
            MAX_SIMULATION_YEARS !== horizon
        )
    ) {

        throw new Error(
            "Changement de configuration temporelle interdit."
        );

    }

    REFERENCE_EPOCH = epoch;
    MAX_SIMULATION_YEARS = horizon;

    timeConfigurationInitialized = true;

}


export function referenceEpochLabel() {

    return "J" + REFERENCE_EPOCH.toFixed(
        Number.isInteger(REFERENCE_EPOCH) ? 1 : 8
    ).replace(/(\.\d*?[1-9])0+$/, "$1");

}

export const MOTION_UNAVAILABLE = 0;

export const MOTION_PARTIAL = 1;

export const MOTION_COMPLETE = 2;


export function validateEpoch(deltaYears) {

    if (
        !Number.isFinite(deltaYears) ||
        Math.abs(deltaYears) > MAX_SIMULATION_YEARS
    ) {

        throw new RangeError(
            "Epoque hors des limites."
        );

    }

    return deltaYears;

}


export function isMotionActive(
    status,
    includePartial = false
) {

    return (
        status === MOTION_COMPLETE ||
        (
            includePartial &&
            status === MOTION_PARTIAL
        )
    );

}


export function propagatePosition(
    position,
    velocity,
    status,
    deltaYears,
    includePartial = false
) {

    validateEpoch(deltaYears);

    if (
        !Number.isFinite(position.x) ||
        !Number.isFinite(position.y) ||
        !Number.isFinite(position.z)
    ) {

        throw new Error(
            "Position invalide."
        );

    }

    if (
        !isMotionActive(
            status,
            includePartial
        )
    ) {

        return {
            x: position.x,
            y: position.y,
            z: position.z
        };

    }

    if (
        !Number.isFinite(velocity.x) ||
        !Number.isFinite(velocity.y) ||
        !Number.isFinite(velocity.z)
    ) {

        throw new Error(
            "Vitesse invalide."
        );

    }

    return {

        x: position.x + velocity.x * deltaYears,

        y: position.y + velocity.y * deltaYears,

        z: position.z + velocity.z * deltaYears

    };

}


export function advanceEpoch(
    currentEpoch,
    elapsedSeconds,
    yearsPerSecond,
    direction
) {

    validateEpoch(currentEpoch);

    if (
        !Number.isFinite(elapsedSeconds) ||
        elapsedSeconds < 0 ||
        !Number.isFinite(yearsPerSecond) ||
        yearsPerSecond < 0 ||
        ![-1, 1].includes(direction)
    ) {

        throw new Error(
            "Parametres temporels invalides."
        );

    }

    const nextEpoch =
        currentEpoch +
        elapsedSeconds *
        yearsPerSecond *
        direction;

    return Math.max(

        -MAX_SIMULATION_YEARS,

        Math.min(
            MAX_SIMULATION_YEARS,
            nextEpoch
        )

    );

}
