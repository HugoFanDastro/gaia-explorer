
export function buildHRHistogram(
    scientificData,
    magnitudes,
    magnitudeValid,
    isVisible,
    bounds,
    width,
    height
) {

    if (
        !Number.isInteger(width) ||
        !Number.isInteger(height) ||
        width <= 0 ||
        height <= 0
    ) {

        throw new Error(
            "Dimensions HR invalides."
        );

    }

    if (
        scientificData.length !== magnitudes.length * 5 ||
        magnitudeValid.length !== magnitudes.length
    ) {

        throw new Error(
            "Donnees HR non alignees."
        );

    }

    const colorSpan =
        bounds.colorMax - bounds.colorMin;

    const magSpan =
        bounds.magMax - bounds.magMin;

    if (
        !Number.isFinite(colorSpan) ||
        !Number.isFinite(magSpan) ||
        colorSpan <= 0 ||
        magSpan <= 0
    ) {

        throw new Error(
            "Bornes HR invalides."
        );

    }

    const bins = new Uint32Array(width * height);

    let eligible = 0;

    let missing = 0;

    let plotted = 0;

    let outside = 0;

    let maxDensity = 0;

    for (let i = 0; i < magnitudes.length; i++) {

        if (!isVisible(i)) {

            continue;

        }

        eligible++;

        const color = scientificData[i * 5 + 1];

        const magnitude = magnitudes[i];

        if (
            magnitudeValid[i] < 0.5 ||
            !Number.isFinite(color) ||
            !Number.isFinite(magnitude)
        ) {

            missing++;

            continue;

        }

        if (
            color < bounds.colorMin ||
            color > bounds.colorMax ||
            magnitude < bounds.magMin ||
            magnitude > bounds.magMax
        ) {

            outside++;

            continue;

        }

        const x = Math.min(
            width - 1,
            Math.floor(
                (color - bounds.colorMin) /
                colorSpan * width
            )
        );

        const y = Math.min(
            height - 1,
            Math.floor(
                (magnitude - bounds.magMin) /
                magSpan * height
            )
        );

        const index = y * width + x;

        bins[index]++;

        maxDensity = Math.max(
            maxDensity,
            bins[index]
        );

        plotted++;

    }

    return {

        bins,

        eligible,

        missing,

        plotted,

        outside,

        maxDensity,

        width,

        height

    };

}
