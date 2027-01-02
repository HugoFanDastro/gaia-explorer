/**
 * Controle du mode densite (DR4-07, legende et surface reelle en DR4-08,
 * rendu analytique et echelle verrouillee en DR4-09, persistance de l'etat
 * en DR4-09-B).
 *
 * Trois rendus, une seule mesure :
 *
 * - **stellaire** (defaut) : la couleur BP-RP vient du catalogue, la rampe de
 *   densite la teinte seulement ;
 * - **analytique** : la couleur vient de la seule rampe de densite, la taille
 *   et l'opacite d'un point sont fixes et le melange additif est desactive.
 *   Deux points superposes ne s'additionnent donc plus : la couleur ne monte
 *   plus vers le blanc et ne depend plus de l'exposition stellaire ;
 * - **echelle verrouillee** : les classes sont calculees sur des bornes
 *   choisies au lieu du maximum des donnees, ce qui permet de comparer deux
 *   profils ou deux releases sur la meme echelle.
 *
 * Persistance (DR4-09-B) : le mode, le rendu analytique, le verrou et les
 * bornes verrouillees de chaque mode survivent au rechargement du changement de
 * release ou de profil. Les densites restent recalculees pour la population
 * active : seules les bornes sont conservees, pas les classes ni les grilles.
 * Une borne memorisee en sources/deg² n'est jamais relue en sources/pc³ : le
 * stockage est separe par mode (`density_state.js`).
 *
 * Ce que le mode ne fait pas : il ne change ni les positions, ni les tailles
 * scientifiques, ni les effectifs, et il ne confond jamais la densite du
 * catalogue selectionne avec la densite physique d'une population stellaire.
 */

import * as THREE from "three";

import {
    DENSITY_RAMP,
    densityGridFor,
    densityValueForBounds,
    setCurrentDensity
} from "./density_mode.js";

import {
    readPreference,
    writePreference
} from "./graphics_preferences.js";

import {
    boundsForLockedMode,
    boundsFromInputs,
    persistDensityBounds,
    persistDensityMode,
    readDensityState
} from "./density_state.js";

const NOTES = {
    off: "Couleur scientifique BP−RP. Aucune densité n'est calculée.",
    angular:
        "Densité angulaire : sources par degré carré, cellules de 1° en " +
        "RA/Dec, surface réelle corrigée en déclinaison. Une projection ne " +
        "prouve pas une structure en volume.",
    volumetric:
        "Densité volumique estimée : sources par parsec cube, voxels de 5 pc, " +
        "d'après la parallaxe non corrigée. Une concentration ne démontre pas " +
        "à elle seule l'existence d'une structure astrophysique."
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

    // DR4-09-B : le detail methodologique est replie. La ligne principale
    // garde ce qui sert a lire la carte : unite, bornes, population.
    const legendDetail = document.getElementById("density-legend-detail-text");

    const analyticBox = document.getElementById("density-analytic");

    const lockBox = document.getElementById("density-scale-lock");

    const lockFields = document.getElementById("density-scale-fields");

    const minInput = document.getElementById("density-scale-min");

    const maxInput = document.getElementById("density-scale-max");

    const cache = new Map();

    const population = Number.isFinite(metadata.source_count)
        ? metadata.source_count
        : count;

    // DR4-09-B : etat relu avant la premiere image. Le mode revient avec sa
    // valeur memorisee, et chaque mode retrouve ses propres bornes.
    const restored = readDensityState();

    let analytic = restored.analytic;

    let locked = restored.locked;

    const saved = {
        angular: locked ? restored.bounds.angular : null,
        volumetric: locked ? restored.bounds.volumetric : null
    };

    let normalBlending = false;

    if (select) {
        select.value = restored.mode;
    }

    if (analyticBox) {
        analyticBox.checked = analytic;
    }

    if (lockBox) {
        lockBox.checked = locked;
    }

    if (lockFields) {
        lockFields.hidden = !locked;
    }

    function currentMode() {

        return select?.value ?? "off";

    }

    function showBounds(bounds) {

        if (minInput) {
            minInput.value = bounds ? String(bounds.min) : "";
        }

        if (maxInput) {
            maxInput.value = bounds ? String(bounds.max) : "";
        }

    }

    /** Grille en echelle automatique, pour connaitre les bornes de la population active. */
    function autoBoundsFor(mode) {

        const grid = gridFor(mode, null);

        return grid
            ? { minimum: grid.minimum, maximum: grid.maximum }
            : null;

    }

    /**
     * Aligne les champs sur l'etat verrouille du mode courant. Sans borne
     * memorisee pour CE mode, capture les bornes automatiques de la population
     * active et les persiste : jamais celles de l'autre mode.
     */
    function syncBounds(mode) {

        if (!locked || mode === "off") {
            showBounds(null);
            return;
        }

        const resolved = boundsForLockedMode(
            mode,
            saved[mode],
            saved[mode] ? null : autoBoundsFor(mode)
        );

        if (!resolved.bounds) {
            saved[mode] = null;
            showBounds(null);
            return;
        }

        saved[mode] = resolved.bounds;

        showBounds(resolved.bounds);

        if (resolved.persist) {
            persistDensityBounds(mode, resolved.bounds);
        }

    }

    function gridFor(mode, bounds) {

        const key = mode + "|" + (bounds
            ? bounds.min + "|" + bounds.max
            : "auto");

        let grid = cache.get(key);

        if (!grid) {

            grid = densityGridFor(mode, positions, count, { bounds });

            cache.set(key, grid);

        }

        return grid;

    }

    function applyBlending(useNormal) {

        if (!material || normalBlending === useNormal) {
            return;
        }

        normalBlending = useNormal;

        // Deux pixels superposes s'additionnent en melange additif ; en melange
        // normal, le dernier ecrit remplace : aucune couleur trompeuse par
        // accumulation. Le changement recompile le shader une fois.
        material.blending = useNormal
            ? THREE.NormalBlending
            : THREE.AdditiveBlending;

        material.needsUpdate = true;

    }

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

        const bounds = grid.bounds;

        const low = bounds ? bounds.min : 0;

        const high = bounds ? bounds.max : grid.maximum;

        if (legendTicks) {

            legendTicks.replaceChildren();

            for (const level of [0, 64, 128, 192, 255]) {

                const tick = document.createElement("span");

                tick.textContent = formatDensity(
                    densityValueForBounds(low, high, level)
                );

                legendTicks.append(tick);

            }

        }

        if (legendMeta) {

            legendMeta.textContent =
                grid.unit +
                " · " + formatDensity(low) + " → " + formatDensity(high) +
                " · " + population.toLocaleString("fr-FR") + " sources";

        }

        if (legendDetail) {

            legendDetail.textContent =
                "Cellules : " + grid.area +
                " · " + grid.cells.toLocaleString("fr-FR") +
                " mailles occupées" +
                " · échelle logarithmique (" + formatDensity(low) +
                " → " + formatDensity(high) + ")" +
                (bounds
                    ? " · échelle verrouillée : valeurs sous la borne basse " +
                      "au bas de l'échelle, valeurs au-dessus du sommet au " +
                      "sommet, aucune source retirée"
                    : " · échelle automatique sur le maximum des données") +
                " · population de référence : " +
                population.toLocaleString("fr-FR") +
                " sources (" + (metadata.profile_label ?? "profil actif") +
                "), avant filtres" +
                (analytic
                    ? " · rendu analytique : couleur de densité seule, taille " +
                      "et opacité fixes, sans mélange additif"
                    : " · rendu stellaire : la rampe teinte la couleur BP−RP") +
                " · densité des sources sélectionnées, pas densité physique " +
                "d'une population stellaire.";

        }

    }

    function apply() {

        const mode = currentMode();

        analytic = analyticBox ? analyticBox.checked : analytic;

        locked = lockBox ? lockBox.checked : locked;

        if (lockFields) {
            lockFields.hidden = !locked;
        }

        if (note) {
            note.textContent = NOTES[mode] ?? NOTES.off;
        }

        if (!material?.uniforms?.uDensityMode) {
            return mode;
        }

        if (mode === "off") {

            material.uniforms.uDensityMode.value = 0.0;

            if (material.uniforms.uDensityAnalytic) {
                material.uniforms.uDensityAnalytic.value = 0.0;
            }

            applyBlending(false);

            setCurrentDensity(null);

            renderLegend(null);

            return mode;

        }

        // Un verrou actif sans bornes pour ce mode capture celles de la
        // population active dans ce mode, avant de calculer la grille.
        if (locked && !saved[mode]) {
            syncBounds(mode);
        }

        const bounds = locked ? saved[mode] ?? null : null;

        const grid = gridFor(mode, bounds);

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

        if (material.uniforms.uDensityAnalytic) {
            material.uniforms.uDensityAnalytic.value = analytic ? 1.0 : 0.0;
        }

        applyBlending(analytic);

        setCurrentDensity(grid, population);

        renderLegend(grid);

        return mode;

    }

    select?.addEventListener("change", () => {

        const mode = currentMode();

        // Le mode choisi survit au rechargement. Les bornes sont celles du
        // nouveau mode : memorisees, ou capturees sur sa propre population.
        // Aucune borne n'est transferee d'une unite a l'autre.
        persistDensityMode(mode);

        syncBounds(mode);

        apply();

    });

    analyticBox?.addEventListener("change", () => {

        analytic = analyticBox.checked;

        writePreference("densityAnalytic", analytic);

        apply();

    });

    lockBox?.addEventListener("change", () => {

        locked = lockBox.checked;

        writePreference("densityScaleLock", locked);

        if (!locked) {

            // Deverrouille : echelle automatique sur la population active.
            // Les bornes memorisees sont oubliees, pour qu'un verrouillage
            // ulterieur ne ressuscite pas une ancienne echelle.
            saved.angular = null;
            saved.volumetric = null;
            persistDensityBounds("angular", null);
            persistDensityBounds("volumetric", null);
            showBounds(null);

        } else {

            // Premier verrouillage du mode courant : les bornes affichees sont
            // celles de la population active dans ce mode, donc l'image ne
            // change pas tant que l'utilisateur ne les modifie pas.
            syncBounds(currentMode());

        }

        apply();

    });

    for (const input of [minInput, maxInput]) {

        input?.addEventListener("change", () => {

            const mode = currentMode();

            if (locked && mode !== "off") {

                const parsed = boundsFromInputs(
                    minInput?.value,
                    maxInput?.value
                );

                if (parsed) {

                    saved[mode] = parsed;
                    persistDensityBounds(mode, parsed);

                } else {

                    // Saisie inutilisable : l'etat memorise n'est pas corrompu
                    // et les champs reviennent aux dernieres bornes valides.
                    showBounds(saved[mode] ?? null);

                }

            }

            apply();

        });

    }

    // Etat initial : les bornes du mode restaure sont reaffichees avant la
    // premiere image, comme le mode lui-meme.
    if (locked) {
        syncBounds(currentMode());
    }

    apply();

    return {
        apply,
        getMode: () => currentMode(),
        isAnalytic: () => analytic,
        isLocked: () => locked
    };

}
