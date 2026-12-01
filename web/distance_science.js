
export const AU_KM = 149597870.7;

export const PC_AU = 648000 / Math.PI;

export const PC_KM = PC_AU * AU_KM;

export const LIGHT_SPEED_KM_S = 299792.458;

export const YEAR_SECONDS = 365.25 * 86400;

export const LY_KM =
    LIGHT_SPEED_KM_S * YEAR_SECONDS;


function validatePosition(position) {

    if (
        !position ||
        !Number.isFinite(position.x) ||
        !Number.isFinite(position.y) ||
        !Number.isFinite(position.z)
    ) {

        throw new Error(
            "Position spatiale invalide."
        );

    }

}


export function measureDistance(a, b) {

    validatePosition(a);

    validatePosition(b);

    const dx = b.x - a.x;

    const dy = b.y - a.y;

    const dz = b.z - a.z;

    const pc = Math.hypot(dx, dy, dz);

    const km = pc * PC_KM;

    const au = pc * PC_AU;

    const ly = km / LY_KM;

    return {

        pc,

        km,

        au,

        ly,

        lightTravelSeconds:
            km / LIGHT_SPEED_KM_S,

        lightTravelYears: ly,

        midpoint: {

            x: a.x + dx / 2,

            y: a.y + dy / 2,

            z: a.z + dz / 2

        }

    };

}


export function computeTravelTime(
    distanceKm,
    speedKmS
) {

    if (
        !Number.isFinite(distanceKm) ||
        distanceKm < 0
    ) {

        throw new Error(
            "Distance invalide."
        );

    }

    if (
        !Number.isFinite(speedKmS) ||
        speedKmS <= 0 ||
        speedKmS > LIGHT_SPEED_KM_S
    ) {

        throw new Error(
            "Vitesse invalide."
        );

    }

    const seconds = distanceKm / speedKmS;

    return {

        seconds,

        days: seconds / 86400,

        years: seconds / YEAR_SECONDS,

        fractionOfLightSpeed:
            speedKmS / LIGHT_SPEED_KM_S

    };

}
