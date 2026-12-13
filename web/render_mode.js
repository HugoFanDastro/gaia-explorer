/**
 * Mode de rendu : exploration (par defaut) ou reference photometrique.
 *
 * Le probleme mesure en DR4-08 : avec la meme exposition, les profils qui
 * retiennent peu de sources (Standard, 538 251 ; Strict, 245 316) paraissent
 * beaucoup plus sombres que le catalogue brut (1 864 797). La cause n'est pas
 * la photometrie mais le melange additif : la luminosite percue d'une region
 * est la somme des sprites qui la couvrent. Trois fois moins de points, trois
 * fois moins de lumiere.
 *
 * Le mode exploration compense par un gain d'opacite :
 *
 *     gain = clamp(sqrt(N_reference / N_servi), 1, 2)
 *
 * `N_reference` = 1 864 797, l'effectif du catalogue DR4 brut. Le gain ne
 * touche que l'opacite : ni la magnitude, ni la position, ni la taille, ni la
 * couleur. Ce n'est pas une mesure photometrique, et le libelle le dit.
 *
 * Le mode reference laisse le gain a 1 : la luminance affichee reste celle de
 * la loi de Pogson de la variante, sans compensation d'effectif.
 */

import { readPreference, writePreference } from "./graphics_preferences.js";

export const RENDER_MODES = Object.freeze(["exploration", "reference"]);

export const RENDER_MODE_LABELS = Object.freeze({
    exploration: "Exploration",
    reference: "Référence photométrique"
});

export const REFERENCE_SOURCE_COUNT = 1864797;

const NOTES = {
    exploration:
        "Gain d'opacité ajusté au nombre de sources affichées : la même " +
        "exposition reste lisible d'un profil à l'autre. Amplification " +
        "esthétique, jamais une mesure.",
    reference:
        "Aucun gain d'opacité : la luminance suit la loi de Pogson de la " +
        "variante, sans compensation d'effectif."
};

/**
 * Gain d'opacite pour un effectif servi. Fonction pure, testable seule.
 */
export function fieldGainFor(sourceCount) {

    const count = Number(sourceCount);

    if (!(count > 0) || !Number.isFinite(count)) {
        return 1;
    }

    return Math.min(2, Math.max(1, Math.sqrt(REFERENCE_SOURCE_COUNT / count)));

}

export function setupRenderMode(material, metadata, options = {}) {

    const select = document.getElementById("render-mode");

    const note = document.getElementById("render-mode-note");

    let mode = readPreference("renderMode");

    if (!RENDER_MODES.includes(mode)) {
        mode = "exploration";
    }

    function apply() {

        const gain = mode === "exploration"
            ? fieldGainFor(metadata.source_count)
            : 1;

        if (material?.uniforms?.uFieldGain) {
            material.uniforms.uFieldGain.value = gain;
        }

        if (select) {
            select.value = mode;
        }

        // DR4-09-B : le tone mapping ne s'applique qu'au rendu d'exploration.
        // Le rendu de reference garde ses conventions photometriques.
        options.onChange?.(mode);

        if (note) {
            note.textContent = NOTES[mode] +
                (mode === "exploration"
                    ? " Gain appliqué : ×" + gain.toFixed(2) + "."
                    : "");
        }

        return gain;

    }

    select?.addEventListener("change", () => {

        mode = RENDER_MODES.includes(select.value)
            ? select.value
            : "exploration";

        writePreference("renderMode", mode);

        apply();

    });

    apply();

    return {

        apply,

        getMode: () => mode,

        getGain: () => material?.uniforms?.uFieldGain?.value ?? 1

    };

}
