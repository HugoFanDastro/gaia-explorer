import {
    readGraphicsPreferences,
    writePreference
} from "./graphics_preferences.js";

export function setupPhotometricControls(material) {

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

    // DA10 : les trois reglages photometriques sont relus avant la premiere
    // image. Une valeur absente, illisible ou hors plage retombe sur sa
    // valeur par defaut (mode actif, exposition 0, magnitude 18).
    const preferences = readGraphicsPreferences();

    mode.checked = preferences.photometricMode;

    exposure.value = String(preferences.exposure);

    magnitude.value = String(preferences.magnitudeLimit);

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

        exposure.disabled = !enabled;

        magnitude.disabled = !enabled;

    }

    // Ecriture normalisee, au relachement du curseur : la valeur deja
    // reparee devient la valeur memorisee, donc un stockage ancien se
    // corrige de lui-meme sans ecrire a chaque pixel de deplacement.
    function persist() {

        writePreference("photometricMode", mode.checked);

        writePreference("exposure", exposure.value);

        writePreference("magnitudeLimit", magnitude.value);

    }

    mode.addEventListener("change", () => {

        update();
        persist();

    });

    exposure.addEventListener("input", update);

    magnitude.addEventListener("input", update);

    exposure.addEventListener("change", persist);

    magnitude.addEventListener("change", persist);

    update();
    persist();

}
