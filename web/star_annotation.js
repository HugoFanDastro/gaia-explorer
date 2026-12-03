import * as THREE from "three";

/**
 * Annotation stellaire : reticule et etiquette de la source selectionnee.
 *
 * Reprise fidele du prototype (reticule a quatre branches, filet, nom en
 * Fraunces italique, valeurs en JetBrains Mono) sans jamais ecrire de
 * HTML dynamique : seuls `textContent` et `transform` sont utilises.
 *
 * Cout par image : une projection de vecteur et une ecriture de style.
 * Les textes ne sont reecrits que lorsque la selection ou l'epoque change.
 */

function formatNumber(value, digits) {

    if (value === null || value === undefined) {
        return "n.d.";
    }

    const numeric = Number(value);

    if (!Number.isFinite(numeric)) {
        return "n.d.";
    }

    return numeric
        .toLocaleString("fr-FR", {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits
        })
        .replace(/-/g, "\u2212");

}

export function setupStarAnnotation(camera, selection, options = {}) {

    const layer = document.getElementById("annotation");
    const marker = document.getElementById("annotation-marker");
    const nameLabel = document.getElementById("annotation-name");
    const metaLabel = document.getElementById("annotation-meta");

    if (!layer || !marker || !nameLabel || !metaLabel) {
        return {
            update() {}
        };
    }

    const release = options.catalogueRelease ?? "";

    const projected = new THREE.Vector3();

    let lastKey = null;

    let hidden = true;

    function hide() {

        if (hidden) {
            return;
        }

        hidden = true;
        marker.hidden = true;

    }

    function update() {

        const selected = selection?.getSelected?.() ?? null;

        if (!selected || selected.visible === false) {
            hide();
            return;
        }

        const width = window.innerWidth;
        const height = window.innerHeight;

        projected.copy(selected.position).project(camera);

        if (
            projected.z < -1 ||
            projected.z > 1 ||
            Math.abs(projected.x) > 1.2 ||
            Math.abs(projected.y) > 1.2
        ) {
            hide();
            return;
        }

        const x = (projected.x + 1) * width / 2;
        const y = (1 - projected.y) * height / 2;

        if (hidden) {
            hidden = false;
            marker.hidden = false;
        }

        marker.style.transform =
            "translate3d(" + x.toFixed(1) + "px, " +
            y.toFixed(1) + "px, 0)";

        const flip = x > width * 0.62;

        if (layer.dataset.flip !== (flip ? "1" : "0")) {
            layer.dataset.flip = flip ? "1" : "0";
        }

        const data = selected.data ?? {};

        const key = [
            selected.index,
            data.source_id,
            data.distance_pc,
            data.absolute_g_mag,
            release
        ].join("|");

        if (key === lastKey) {
            return;
        }

        lastKey = key;

        nameLabel.textContent = release
            ? "Gaia " + release + " " + (data.source_id ?? "")
            : String(data.source_id ?? "Source Gaia");

        metaLabel.textContent =
            formatNumber(data.distance_pc, 2) + " pc · G " +
            formatNumber(data.absolute_g_mag, 1);

    }

    return { update };

}
