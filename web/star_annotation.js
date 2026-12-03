import { createScreenProjector } from "./star_projection.js";

/**
 * Annotation stellaire : reticule et etiquette de la source selectionnee.
 *
 * Reprise du prototype (reticule a quatre branches, filet, nom en italique,
 * valeurs en monospace) sans jamais ecrire de HTML dynamique : seuls
 * `textContent` et `transform` sont utilises.
 *
 * Synchronisation (DA-R07) : la projection passe par `star_projection.js`, qui
 * rafraichit les matrices de la camera avant de projeter. L'annotation est donc
 * exactement sur la position rendue par la frame courante, avec la meme epoque
 * temporelle (la position propagee est fournie par `selection.getSelected()`).
 *
 * Cout par image : une projection de vecteur et une ecriture de style.
 * Les textes ne sont reecrits que lorsque la selection, l'epoque ou le nom
 * changent.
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

    const canvas = options.canvas ?? null;

    const projector = createScreenProjector(camera);

    let lastKey = null;

    let hidden = true;

    function hide() {

        if (hidden) {
            return;
        }

        hidden = true;
        marker.hidden = true;

    }

    function displayName(selected) {

        const custom = options.getName?.(selected);

        if (typeof custom === "string" && custom.trim() !== "") {
            return custom.trim();
        }

        const sourceId = selected?.data?.source_id;

        return release
            ? "Gaia " + release + " " + (sourceId ?? "")
            : String(sourceId ?? "Source Gaia");

    }

    function update() {

        const selected = selection?.getSelected?.() ?? null;

        if (!selected || selected.visible === false) {
            hide();
            return;
        }

        // Meme dimensions que le canvas, pas que la fenetre : les deux
        // coincident aujourd'hui, mais la projection ne doit pas en dependre.
        const width = canvas?.clientWidth || window.innerWidth;
        const height = canvas?.clientHeight || window.innerHeight;

        const point = projector.project(selected.position, width, height);

        if (
            !point.visible ||
            Math.abs(point.ndcX) > 1.2 ||
            Math.abs(point.ndcY) > 1.2
        ) {
            hide();
            return;
        }

        if (hidden) {
            hidden = false;
            marker.hidden = false;
        }

        marker.style.transform =
            "translate3d(" + point.x.toFixed(1) + "px, " +
            point.y.toFixed(1) + "px, 0)";

        const flip = point.x > width * 0.62;

        if (layer.dataset.flip !== (flip ? "1" : "0")) {
            layer.dataset.flip = flip ? "1" : "0";
        }

        const data = selected.data ?? {};

        const name = displayName(selected);

        const key = [
            selected.index,
            data.source_id,
            data.distance_pc,
            data.absolute_g_mag,
            release,
            name
        ].join("|");

        if (key === lastKey) {
            return;
        }

        lastKey = key;

        nameLabel.textContent = name;

        metaLabel.textContent =
            formatNumber(data.distance_pc, 2) + " pc · G " +
            formatNumber(data.absolute_g_mag, 1);

    }

    return {

        update,

        invalidate() {
            lastKey = null;
        }

    };

}
