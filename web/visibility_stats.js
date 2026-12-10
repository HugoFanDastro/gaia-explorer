/**
 * Effectif réellement dessinable, et non « nombre de sources chargées ».
 *
 * Le shader écarte une source de deux façons : le filtre scientifique écrit
 * `scientificVisible = 0`, et la magnitude apparente supérieure à la limite
 * met `vVisible = 0`. Une source sans magnitude publiée est dessinée à taille
 * fixe : elle n'est jamais écartée par la limite.
 *
 * La magnitude apparente dépend de la distance de la caméra à la source, donc
 * l'effectif dessiné change quand on se déplace. Pour publier un nombre stable
 * et vérifiable, ce module le calcule **depuis le Soleil** : `m = M + 5·log10(d/10)`,
 * où `d` est la distance au Soleil déjà publiée dans le flux scientifique. Le
 * libellé de l'interface dit « depuis le Soleil » pour qu'aucun chiffre ne soit
 * attribué à une autre position de caméra.
 *
 * Aucune grandeur du catalogue n'est modifiée : le module ne fait que compter.
 */

/** Magnitude apparente vue du Soleil, loi de Pogson. */
export function sunApparentMagnitude(absoluteMagnitude, distancePc) {

    if (
        !Number.isFinite(absoluteMagnitude) ||
        !Number.isFinite(distancePc) ||
        distancePc <= 0
    ) {
        return NaN;
    }

    return absoluteMagnitude + 5 * Math.log10(distancePc / 10);

}

/**
 * Nombre de sources dessinées depuis le Soleil pour une limite de magnitude.
 *
 * `visibility` est le drapeau du filtre scientifique (1 = retenue).
 * `magnitudeValid` vaut 0 quand aucune magnitude n'est publiée : la source est
 * alors dessinée, comme dans le shader, et compte donc comme rendue.
 */
export function renderedCountFromSun(options) {

    const {
        magnitudes,
        magnitudeValid,
        distances,
        visibility,
        limit,
        count,
        // Le flux scientifique est entrelace : cinq valeurs par source, la
        // distance en premiere position. Sans ce pas, on lirait la distance
        // de la mauvaise source.
        stride = 1
    } = options;

    const total = Number.isInteger(count) ? count : visibility.length;

    if (!(limit > 0)) {
        return 0;
    }

    let rendered = 0;

    for (let i = 0; i < total; i++) {

        if (!(visibility[i] > 0.5)) {
            continue;
        }

        if (!(magnitudeValid[i] > 0.5)) {
            rendered += 1;
            continue;
        }

        const apparent = sunApparentMagnitude(
            magnitudes[i],
            distances[i * stride]
        );

        if (Number.isFinite(apparent) && apparent <= limit) {
            rendered += 1;
        }

    }

    return rendered;

}
