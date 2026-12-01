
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

    mode.addEventListener("change", update);

    exposure.addEventListener("input", update);

    magnitude.addEventListener("input", update);

    update();

}
