/**
 * Controle du mode densite (DR4-07, legende et surface reelle en DR4-08).
 *
 * Le mode ne change ni les positions, ni les tailles, ni les opacites : il
 * remplace la couleur BP-RP par une rampe de densite, et il ecrit une classe
 * par source dans l'attribut `densityClass`. La densite complete est gardee en
 * memoire, pour la legende et pour l'inspecteur.
 *
 * La population de reference est celle du profil actif, **avant** les filtres :
 * changer un filtre ne recalcule pas la carte, et la legende affiche l'effectif
 * exact sur lequel le calcul a ete fait.
 */

import {
    DENSITY_RAMP,
    densityGridFor,
    densityValueOfClass,
    setCurrentDensity
} from "./density_mode.js";

const NOTES = {
    off: "Couleur scientifique BP−RP. Aucune densité n'est calculée.",
    angular:
        "Densité angulaire : sources par degré carré, cellules de 1° en " +
        "RA/Dec, surface réelle corrigée en déclinaison. Une projection ne " +
        "prouve pas une structure en volume.",
    volumetric:
        "Densité volumique estimée : sources par parsec cube, voxels de 5 pc, " +
        "d'après la parallaxe non corrigée. Une concentration n'est pas une " +
        "structure astrophysique."
};

function formatDensity(value) {

    if (!(value > 0)) {
        return "0";
    }

    if (value >= 1000) {
        return value.toLocaleString("fr-FR", { maximumFractionDigits: 0 });
    }

    if (value >= 10) {
        return value.toLocaleString("fr-FR", { maximumFractionDigits: 1 });
    }

    if (value >= 0.1) {
        return value.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
    }

    return value.toLocaleString("fr-FR", { maximumFractionDigits: 4 });
}

export function setupDensityControls(
    geometry,
    material,
    positions,
    count,
    metadata = {}
) {

    const select = document.getElementById("density-mode");

    const note = document.getElementById("density-note");

    const legend = document.getElementById("density-legend");

    const legendBar = document.getElementById("density-legend-bar");

    const legendTicks = document.getElementById("density-legend-ticks");

    const legendMeta = document.getElementById("density-legend-meta");

    const cache = new Map();

    const population = Number.isFinite(metadata.source_count)
        ? metadata.source_count
        : count;

    function renderLegend(grid) {

        if (!legend) {
            return;
        }

        if (!grid) {
            legend.hidden = true;
            return;
        }

        legend.hidden = false;

        if (legendBar) {
            const stops = DENSITY_RAMP.map(
                (color, index) =>
                    "rgb(" + color.map(
                        channel => Math.round(channel * 255)
                    ).join(",") + ") " +
                    Math.round(100 * index / (DENSITY_RAMP.length - 1)) + "%"
            );

            legendBar.style.background =
                "linear-gradient(90deg, " + stops.join(", ") + ")";
        }

        if (legendTicks) {

            legendTicks.replaceChildren();

            for (const level of [0, 64, 128, 192, 255]) {

                const tick = document.createElement("span");

                tick.textContent = formatDensity(
                    densityValueOfClass(null, grid.maximum, level)
                );

                legendTicks.append(tick);

            }

        }

        if (legendMeta) {

            legendMeta.textContent =
                grid.unit +
                " · échelle logarithmique (0 → " +
                formatDensity(grid.maximum) + ")" +
                " · " + grid.area +
                " · " + grid.cells.toLocaleString("fr-FR") +
                " mailles occupées" +
                " · population de référence : " +
                population.toLocaleString("fr-FR") +
                " sources (" + (metadata.profile_label ?? "profil actif") +
                "), avant filtres.";

        }

    }

    function apply() {

        const mode = select?.value ?? "off";

        if (note) {
            note.textContent = NOTES[mode] ?? NOTES.off;
        }

        if (!material?.uniforms?.uDensityMode) {
            return mode;
        }

        if (mode === "off") {

            material.uniforms.uDensityMode.value = 0.0;

            setCurrentDensity(null);

            renderLegend(null);

            return mode;

        }

        let grid = cache.get(mode);

        if (!grid) {

            grid = densityGridFor(mode, positions, count);

            cache.set(mode, grid);

        }

        const attribute = geometry.attributes.densityClass;

        if (!attribute || !grid) {
            return mode;
        }

        const target = attribute.array;

        for (let i = 0; i < count; i++) {
            target[i] = grid.classes[i] / 255;
        }

        attribute.needsUpdate = true;

        material.uniforms.uDensityMode.value = 1.0;

        setCurrentDensity(grid, population);

        renderLegend(grid);

        return mode;

    }

    select?.addEventListener("change", apply);

    apply();

    return {
        apply,
        getMode: () => select?.value ?? "off"
    };

}
