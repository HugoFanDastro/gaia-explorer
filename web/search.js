import {
    fetchCatalogue,
    validateApiResponse,
    formatApiError
} from "./binary_protocol.js";

const LOCAL_SEARCH_TIMEOUT_MS = 5000;

const REMOTE_SEARCH_TIMEOUT_MS = 20000;

const MESSAGES = {

    not_found:
        "Objet astronomique non trouvé.",

    ambiguous:
        "Plusieurs correspondances Gaia possibles : choisissez une source.",

    not_in_local_catalogue:
        "Objet absent du catalogue Gaia local.",

    offline_unavailable:
        "Correspondance indisponible hors ligne.",

    unverified:
        "Correspondance non vérifiée : aucune sélection automatique."
};

const ORIGINS = {
    cache: "cache local",
    designations: "désignations en cache",
    alias: "alias documenté",
    simbad: "SIMBAD"
};

export function setupSearch(
    selection,
    catalogueRelease
) {

    const form = document.getElementById("search-form");

    const input = document.getElementById("search-input");

    const status = document.getElementById("search-status");

    const offline = document.getElementById("search-offline");

    const suggestions = document.getElementById("search-suggestions");

    const button = form.querySelector("button");

    const centerButton = document.getElementById(
        "center-source"
    );

    let searching = false;

    function messageFor(apiStatus) {

        if (apiStatus === "no_gaia_" + catalogueRelease.toLowerCase()) {

            return "Objet connu, mais sans correspondance Gaia " +
                catalogueRelease + ".";

        }

        return MESSAGES[apiStatus] ?? "Correspondance indisponible.";

    }

    function clearSuggestions() {

        if (!suggestions) {
            return;
        }

        suggestions.replaceChildren();
        suggestions.hidden = true;

    }

    function showSuggestions(candidates) {

        if (!suggestions || !Array.isArray(candidates) || !candidates.length) {
            return;
        }

        const buttons = candidates
            .filter(candidate => Number.isInteger(candidate.index))
            .map(candidate => {

                const choice = document.createElement("button");

                choice.type = "button";
                choice.className = "sugg-btn";
                choice.textContent =
                    "Gaia " + catalogueRelease + " " + candidate.gaia_id;

                choice.setAttribute(
                    "aria-label",
                    "Sélectionner Gaia " + catalogueRelease + " " +
                    candidate.gaia_id
                );

                choice.addEventListener("click", async () => {

                    const selected = await selection.selectSource(
                        candidate.index
                    );

                    if (selected) {
                        centerButton.click();
                        status.textContent = "Source sélectionnée : " +
                            choice.textContent + ".";
                    }

                    clearSuggestions();

                });

                return choice;

            });

        if (!buttons.length) {
            return;
        }

        suggestions.replaceChildren(...buttons);
        suggestions.hidden = false;

    }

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

        clearSuggestions();

        status.textContent = "Recherche en cours…";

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

                status.textContent = messageFor(data.status);

                showSuggestions(data.candidates);

                return;

            }

            const selected = await selection.selectSource(
                data.index
            );

            if (!selected) {

                status.textContent =
                    "Sélection interrompue ou impossible.";

                return;

            }

            centerButton.click();

            const elapsed = performance.now() - start;

            const origin = isGaiaId
                ? "Catalogue local"
                : ORIGINS[data.origin] ??
                    (data.from_cache ? "Cache SIMBAD" : "SIMBAD");

            status.textContent =
                "Source trouvée : " + query +
                " · " + origin +
                " · " + elapsed.toFixed(0) + " ms";

        } catch (error) {

            if (error.name === "TimeoutError") {

                status.textContent =
                    "Délai de recherche dépassé. " +
                    "Réessayez ou utilisez le mode hors ligne.";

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
