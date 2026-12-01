
import {
    fetchCatalogue,
    validateApiResponse,
    formatApiError
} from "./binary_protocol.js";

const LOCAL_SEARCH_TIMEOUT_MS = 5000;
const REMOTE_SEARCH_TIMEOUT_MS = 20000;

export function setupSearch(
    selection,
    catalogueRelease
) {

    const form = document.getElementById("search-form");

    const input = document.getElementById("search-input");

    const status = document.getElementById("search-status");

    const offline = document.getElementById("search-offline");

    const button = form.querySelector("button");

    const centerButton = document.getElementById(
        "center-source"
    );

    let searching = false;

    const messages = {

        not_found:
            "Objet astronomique non trouve.",

        ["no_gaia_" + catalogueRelease.toLowerCase()]:
            "Objet connu, mais sans correspondance Gaia " +
            catalogueRelease + ".",

        ambiguous:
            "Plusieurs correspondances Gaia " +
            catalogueRelease + " possibles.",

        not_in_local_catalogue:
            "Objet absent du catalogue Gaia local.",

        offline_unavailable:
            "Correspondance non disponible hors ligne."
    };

    form.addEventListener("submit", async event => {

        event.preventDefault();

        if (searching) {
            return;
        }

        const query = input.value.trim();

        if (!query) {
            return;
        }

        const prefixedId =
            /^Gaia\s+(DR[0-9]+)\s+([0-9]+)$/i.exec(query);

        if (
            prefixedId &&
            prefixedId[1].toUpperCase() !== catalogueRelease
        ) {

            status.textContent =
                "Identifiant Gaia " +
                prefixedId[1].toUpperCase() +
                " incompatible avec le catalogue actif " +
                catalogueRelease + ".";

            return;
        }

        searching = true;
        button.disabled = true;

        status.textContent = "Recherche en cours...";

        const start = performance.now();

        try {

            const isGaiaId =
                /^[0-9]+$/.test(query) ||
                prefixedId !== null;

            let url;

            if (isGaiaId) {

                const sourceId = prefixedId
                    ? prefixedId[2]
                    : query;

                url = "/api/search?q=" +
                    encodeURIComponent(sourceId);

            } else {

                url = "/api/search/name?q=" +
                    encodeURIComponent(query) +
                    "&offline=" + offline.checked;

            }

            const timeoutMs =
                isGaiaId || offline.checked
                    ? LOCAL_SEARCH_TIMEOUT_MS
                    : REMOTE_SEARCH_TIMEOUT_MS;

            const signal = AbortSignal.timeout(timeoutMs);

            const response = await fetchCatalogue(url, {
                signal
            });

            if (response.status === 503) {

                status.textContent =
                    "SIMBAD indisponible. " +
                    "Les recherches locales restent accessibles.";

                return;

            }

            if (response.status === 404) {

                status.textContent =
                    "Source absente du catalogue local.";

                return;

            }

            validateApiResponse(response);

            const data = await response.json();

            if (!isGaiaId && data.status !== "found") {

                status.textContent =
                    messages[data.status] ||
                    "Correspondance indisponible.";

                return;

            }

            const selected = await selection.selectSource(
                data.index
            );

            if (!selected) {

                status.textContent =
                    "Selection interrompue ou impossible.";

                return;

            }

            centerButton.click();

            const elapsed = performance.now() - start;

            const origin = isGaiaId
                ? "Catalogue local"
                : data.from_cache
                    ? "Cache SIMBAD"
                    : "SIMBAD";

            status.textContent =
                "Source trouvee : " +
                query +
                " | " +
                origin +
                " | " +
                elapsed.toFixed(1) +
                " ms";

        } catch (error) {

            if (error.name === "TimeoutError") {

                status.textContent =
                    "Delai de recherche depasse. " +
                    "Reessayez ou utilisez le mode hors ligne.";

            } else {

                status.textContent =
                    "ERREUR : " + formatApiError(error);

            }

        } finally {

            searching = false;
            button.disabled = false;

        }

    });

}
