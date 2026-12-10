import {
    readGraphicsPreferences,
    writePreference
} from "./graphics_preferences.js";

export function setupPhotometricControls(material, options = {}) {

    const mode = document.getElementById(
        "photometric-mode"
    );

    const exposure = document.getElementById(
        "stellar-exposure"
    );

    const exposureLabel = document.getElementById(
        "stellar-exposure-label"
    );

    const magnitude = document.getElementById(
        "magnitude-limit"
    );

    const magnitudeLabel = document.getElementById(
        "magnitude-limit-label"
    );

    // Visibilite des etoiles faibles (DR4-07) : un plancher de lisibilite qui
    // ne touche que les points deja faibles. A zero, le rendu est identique
    // au rendu historique.
    const faint = document.getElementById(
        "faint-visibility"
    );

    const faintLabel = document.getElementById(
        "faint-visibility-label"
    );

    // DA10 : les trois reglages photometriques sont relus avant la premiere
    // image. Une valeur absente, illisible ou hors plage retombe sur sa
    // valeur par defaut (mode actif, exposition 0, magnitude 18).
    const preferences = readGraphicsPreferences();

    mode.checked = preferences.photometricMode;

    exposure.value = String(preferences.exposure);

    magnitude.value = String(preferences.magnitudeLimit);

    if (faint) {
        faint.value = String(preferences.faintVisibility);
    }

    function update() {

        const enabled = mode.checked;

        material.uniforms.uPhotometric.value =
            enabled;

        material.uniforms.uExposure.value =
            Number(exposure.value);

        material.uniforms.uMagnitudeLimit.value =
            Number(magnitude.value);

        exposureLabel.textContent =
            Number(exposure.value).toFixed(1);

        magnitudeLabel.textContent =
            Number(magnitude.value).toFixed(1);

        // Le curseur va de 0 a 100 : 0 laisse le rendu inchange, 100 donne
        // l'opacite et la taille maximales aux points faibles.
        const faintValue = faint ? Number(faint.value) : 0;

        material.uniforms.uFaintAlpha.value =
            0.42 * faintValue / 100;

        material.uniforms.uFaintSize.value =
            2.4 * faintValue / 100;

        if (faintLabel) {
            faintLabel.textContent = faintValue.toFixed(0) + " %";
        }

        exposure.disabled = !enabled;

        magnitude.disabled = !enabled;

        if (faint) {
            faint.disabled = !enabled;
        }

        // DR4-08 : l'effectif dessine depend de la magnitude limite ; il est
        // recalcule ici, sans lire la carte ni deplacer la camera.
        options.onChange?.();

    }

    // Ecriture normalisee, au relachement du curseur : la valeur deja
    // reparee devient la valeur memorisee, donc un stockage ancien se
    // corrige de lui-meme sans ecrire a chaque pixel de deplacement.
    function persist() {

        writePreference("photometricMode", mode.checked);

        writePreference("exposure", exposure.value);

        writePreference("magnitudeLimit", magnitude.value);

        if (faint) {
            writePreference("faintVisibility", faint.value);
        }

    }

    mode.addEventListener("change", () => {

        update();
        persist();

    });

    exposure.addEventListener("input", update);

    magnitude.addEventListener("input", update);

    exposure.addEventListener("change", persist);

    magnitude.addEventListener("change", persist);

    faint?.addEventListener("input", update);

    faint?.addEventListener("change", persist);

    update();
    persist();

}
