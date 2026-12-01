
export function decodeKinematicData(
    buffer,
    sourceCount
) {

    if (
        !Number.isSafeInteger(sourceCount) ||
        sourceCount < 0
    ) {

        throw new Error(
            "Nombre de sources invalide."
        );

    }

    const expectedBytes =
        sourceCount * 4 * 4;

    if (buffer.byteLength !== expectedBytes) {

        throw new Error(
            "Taille des donnees cinematiques incorrecte."
        );

    }

    const view = new DataView(buffer);

    const velocities =
        new Float32Array(sourceCount * 3);

    const statuses =
        new Float32Array(sourceCount);

    const counts = {

        complete: 0,

        partial: 0,

        unavailable: 0

    };

    for (let i = 0; i < sourceCount; i++) {

        const offset = i * 16;

        const vx = view.getFloat32(
            offset,
            true
        );

        const vy = view.getFloat32(
            offset + 4,
            true
        );

        const vz = view.getFloat32(
            offset + 8,
            true
        );

        const status = view.getFloat32(
            offset + 12,
            true
        );

        if (
            !Number.isFinite(vx) ||
            !Number.isFinite(vy) ||
            !Number.isFinite(vz)
        ) {

            throw new Error(
                "Vecteur vitesse non fini."
            );

        }

        if (![0, 1, 2].includes(status)) {

            throw new Error(
                "Statut cinematique inconnu."
            );

        }

        if (
            status === 0 &&
            (vx !== 0 || vy !== 0 || vz !== 0)
        ) {

            throw new Error(
                "Vitesse inattendue pour une source indisponible."
            );

        }

        velocities[i * 3] = vx;

        velocities[i * 3 + 1] = vy;

        velocities[i * 3 + 2] = vz;

        statuses[i] = status;

        if (status === 2) {

            counts.complete++;

        } else if (status === 1) {

            counts.partial++;

        } else {

            counts.unavailable++;

        }

    }

    return {

        velocities,

        statuses,

        counts

    };

}
