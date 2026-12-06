import {
    fetchCatalogue,
    validateApiResponse,
    formatApiError
} from "./binary_protocol.js";

const LOCAL_SEARCH_TIMEOUT_MS = 5000;

const REMOTE_SEARCH_TIMEOUT_MS = 20000;

// Autocompletion locale : une frappe ne doit jamais declencher d'appel
// SIMBAD. Le delai evite une requete par caractere.

const SUGGEST_DEBOUNCE_MS = 170;

const SUGGEST_TIMEOUT_MS = 2500;

const SUGGEST_MIN_LENGTH = 2;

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

    let suggestTimer = null;

    let suggestToken = 0;

    let activeSuggestion = -1;

    // Dernieres suggestions locales connues : une soumission qui echoue
    // les reaffiche sans relancer de requete.
    let lastSuggestions = { query: "", data: null };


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
        suggestions.dataset.source = "";
        activeSuggestion = -1;

    }

    function describeSuggestion(candidate) {

        const origin = ORIGINS[candidate.origin] ?? "local";

        if (candidate.match === "approximate") {
            return "\u2248 " + origin;
        }

        return origin;

    }

    function setActiveSuggestion(position) {

        if (!suggestions) {
            return;
        }

        const buttons = Array.from(
            suggestions.querySelectorAll(".sugg-btn")
        );

        if (!buttons.length) {
            return;
        }

        activeSuggestion = Math.max(
            0,
            Math.min(position, buttons.length - 1)
        );

        buttons.forEach((choice, index) => {

            choice.classList.toggle(
                "is-active",
                index === activeSuggestion
            );

        });

    }

    function showSuggestions(candidates, source, notice) {

        if (
            !suggestions ||
            !Array.isArray(candidates) ||
            !candidates.length
        ) {
            return;
        }

        const buttons = candidates
            .filter(candidate => Number.isInteger(candidate.index))
            .map(candidate => {

                const choice = document.createElement("button");

                choice.type = "button";
                choice.className = "sugg-btn";

                const name = document.createElement("span");

                name.className = "sugg-name";
                name.textContent = candidate.label ??
                    ("Gaia " + catalogueRelease + " " + candidate.gaia_id);

                const meta = document.createElement("span");

                meta.className = "sugg-origin";
                meta.textContent = describeSuggestion(candidate);

                choice.append(name, meta);

                choice.setAttribute(
                    "aria-label",
                    "Sélectionner " + name.textContent +
                    " (" + meta.textContent + ")"
                );

                choice.addEventListener("click", async () => {

                    const selected = await selection.selectSource(
                        candidate.index
                    );

                    if (selected) {

                        centerButton.click();

                        status.textContent =
                            "Source sélectionnée : " +
                            name.textContent + ".";

                    }

                    clearSuggestions();

                });

                return choice;

            });

        if (!buttons.length) {
            return;
        }

        suggestions.replaceChildren(...buttons);

        // Les noms suggeres ne viennent que du cache local : le dire, pour
        // ne pas laisser croire a une couverture complete de SIMBAD.
        if (source === "local" && notice) {

            const note = document.createElement("span");

            note.className = "sugg-note";
            note.textContent = notice;

            suggestions.append(note);

        }

        suggestions.dataset.source = source ?? "api";
        suggestions.hidden = false;
        activeSuggestion = -1;

    }

    async function fetchSuggestions(query) {

        if (!suggestions) {
            return;
        }

        const token = ++suggestToken;

        try {

            const response = await fetchCatalogue(
                "/api/search/suggest?q=" + encodeURIComponent(query),
                { signal: AbortSignal.timeout(SUGGEST_TIMEOUT_MS) }
            );

            if (!response.ok) {
                return;
            }

            validateApiResponse(response);

            const data = await response.json();

            if (token !== suggestToken || input.value.trim() !== query) {
                return;
            }

            if (
                Array.isArray(data.candidates) &&
                data.candidates.length
            ) {

                lastSuggestions = { query, data };

                showSuggestions(
                    data.candidates,
                    "local",
                    data.notice
                );

                return;

            }

            if (suggestions.dataset.source === "local") {
                clearSuggestions();
            }

        } catch (error) {

            // Une suggestion manquante ne doit jamais bloquer la saisie :
            // le formulaire reste utilisable, la recherche exacte aussi.
            clearTimeout(suggestTimer);

        }

    }

    input.addEventListener("input", () => {

        const query = input.value.trim();

        clearTimeout(suggestTimer);

        if (query.length < SUGGEST_MIN_LENGTH || /^[0-9]+$/.test(query)) {
            clearSuggestions();
            return;
        }

        suggestTimer = setTimeout(
            () => fetchSuggestions(query),
            SUGGEST_DEBOUNCE_MS
        );

    });

    input.addEventListener("keydown", event => {

        if (!suggestions || suggestions.hidden) {
            return;
        }

        const buttons = Array.from(
            suggestions.querySelectorAll(".sugg-btn")
        );

        if (!buttons.length) {
            return;
        }

        if (event.key === "ArrowDown") {

            event.preventDefault();
            setActiveSuggestion(activeSuggestion + 1);

        } else if (event.key === "ArrowUp") {

            event.preventDefault();
            setActiveSuggestion(Math.max(activeSuggestion - 1, 0));

        } else if (event.key === "Escape") {

            clearSuggestions();

        } else if (event.key === "Enter" && activeSuggestion >= 0) {

            event.preventDefault();
            buttons[activeSuggestion].click();

        }

    });

    document.addEventListener("click", event => {

        if (!suggestions || suggestions.hidden) {
            return;
        }

        if (suggestions.contains(event.target) || form.contains(event.target)) {
            return;
        }

        clearSuggestions();

    });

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

        clearTimeout(suggestTimer);
        suggestToken++;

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

                showSuggestions(data.candidates, "api");

                if (
                    lastSuggestions.query === query &&
                    lastSuggestions.data
                ) {

                    showSuggestions(
                        lastSuggestions.data.candidates,
                        "local",
                        lastSuggestions.data.notice
                    );

                }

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
