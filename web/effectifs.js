/**
 * Panneau « Effectifs » : quatre nombres differents, jamais confondus.
 *
 * - **Catalogue** : ce que la release publie (`catalogue_source_count`).
 * - **Profil actif** : ce que le profil scientifique retient (`source_count`).
 * - **Apres filtres** : ce que les filtres de l'interface dessinent.
 * - **Rendues depuis le Soleil** : ce que le shader dessine reellement pour la
 *   magnitude limite courante, mesure depuis le Soleil (voir
 *   `visibility_stats.js`).
 *
 * Le dernier nombre depend de la position de la camera ; il est donc calcule a
 * une position nommee, et l'etiquette le dit. Aucun de ces quatre nombres n'est
 * presente comme un recensement.
 */

import { renderedCountFromSun } from "./visibility_stats.js";

function formatInteger(value) {

    return Number(value ?? 0).toLocaleString("fr-FR");

}

export function setupEffectifsReport(options) {

    const {
        metadata,
        magnitudes,
        magnitudeValid,
        distances,
        filters,
        magnitudeLimit
    } = options;

    const get = id => document.getElementById(id);

    const catalogueLabel = get("eff-catalogue-label");
    const catalogueValue = get("eff-catalogue");

    const profileLabel = get("eff-profile-label");
    const profileValue = get("eff-profile");

    const filteredValue = get("filter-count");

    const renderedLabel = get("eff-rendered-label");
    const renderedValue = get("eff-rendered");

    const count = metadata.source_count;

    if (catalogueLabel) {
        catalogueLabel.textContent = metadata.release ?? "";
    }

    if (catalogueValue) {
        catalogueValue.textContent = formatInteger(
            metadata.catalogue_source_count ?? count
        );
    }

    if (profileLabel) {
        profileLabel.textContent = metadata.profile_label ?? "";
    }

    if (profileValue) {
        profileValue.textContent = formatInteger(count);
    }

    function currentLimit() {

        const value = magnitudeLimit();

        return Number.isFinite(value) ? value : 22;

    }

    function refresh() {

        if (renderedLabel) {
            renderedLabel.textContent =
                "m ≤ " + currentLimit().toFixed(1);
        }

        if (!renderedValue) {
            return;
        }

        const visibility = new Float32Array(count);

        for (let i = 0; i < count; i++) {
            visibility[i] = filters.isVisible(i) ? 1 : 0;
        }

        renderedValue.textContent = formatInteger(
            renderedCountFromSun({
                magnitudes,
                magnitudeValid,
                distances,
                visibility,
                limit: currentLimit(),
                count,
                stride: 5
            })
        );

    }

    filters.subscribe(refresh);

    refresh();

    return { refresh };

}
