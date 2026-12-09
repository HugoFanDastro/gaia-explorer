/**
 * Controle du mode densite (DR4-07, experimental).
 *
 * Le mode ne change ni les positions, ni les tailles, ni les opacites : il
 * remplace la couleur BP-RP par une rampe de densite, et il ecrit une classe
 * par source dans l'attribut `densityClass`. Les classes sont calculees une
 * fois par mode, puis gardees en memoire.
 *
 * Deux modes, deux mesures differentes :
 *
 * - `angular` : sources par degre carre, cellules de 1 degre ;
 * - `volumetric` : sources par parsec cube, voxels de 5 pc, estimation depuis
 *   la parallaxe non corrigee.
 *
 * Une cellule dense n'est pas une structure astrophysique : le texte affiche
 * sous le controle le rappelle a chaque changement.
 */

import { densityClassesFor } from "./density_mode.js";

const NOTES = {
    off: "Couleur scientifique BP−RP. Aucune densité n'est calculée.",
    angular:
        "Densité angulaire : sources par degré carré, cellules de 1°. " +
        "Une projection ne prouve pas une structure en volume.",
    volumetric:
        "Densité volumique estimée : sources par parsec cube, voxels de 5 pc, " +
        "d'après la parallaxe non corrigée. Une concentration n'est pas une " +
        "structure astrophysique."
};

export function setupDensityControls(geometry, material, positions, count) {

    const select = document.getElementById("density-mode");

    const note = document.getElementById("density-note");

    const cache = new Map();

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

            return mode;

        }

        let classes = cache.get(mode);

        if (!classes) {

            classes = densityClassesFor(mode, positions, count);

            cache.set(mode, classes);

        }

        const attribute = geometry.attributes.densityClass;

        if (!attribute) {
            return mode;
        }

        const target = attribute.array;

        for (let i = 0; i < count; i++) {
            target[i] = classes[i] / 255;
        }

        attribute.needsUpdate = true;

        material.uniforms.uDensityMode.value = 1.0;

        return mode;

    }

    select?.addEventListener("change", apply);

    apply();

    return {
        apply,
        getMode: () => select?.value ?? "off"
    };

}
