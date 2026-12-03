import { fetchCatalogue } from "./binary_protocol.js";
import { createDesignationLoader } from "./designations_loader.js";

/**
 * Section « Designations et identifiants » de la fiche stellaire (DA-R05).
 *
 * Les libelles viennent exclusivement de l'API, qui ne renvoie que ce que
 * SIMBAD a rattache a l'identifiant Gaia exact. Ils sont ecrits avec
 * `textContent` : aucune donnee distante n'est interpretee comme du HTML.
 *
 * Etats distincts : chargement, liste disponible (avec ou sans cache),
 * aucune designation, service indisponible, hors ligne sans cache.
 */

const VISIBLE_DESIGNATIONS = 8;

const OFFLINE_MESSAGE =
    "Aucune designation en cache pour cette source. Le mode hors ligne " +
    "n'interroge pas SIMBAD.";

const SERVICE_MESSAGE =
    "SIMBAD est momentanement indisponible. Les identifiants deja en cache " +
    "restent consultables en mode hors ligne.";

function formatDate(iso) {

    const date = new Date(iso);

    if (Number.isNaN(date.getTime())) {
        return "";
    }

    return date.toLocaleDateString("fr-FR", {
        year: "numeric",
        month: "long",
        day: "numeric"
    });

}

export function setupDesignations(options = {}) {

    const list = document.getElementById("designation-list");
    const status = document.getElementById("designation-status");
    const more = document.getElementById("designation-more");
    const meta = document.getElementById("designation-meta");
    const offlineToggle = document.getElementById("search-offline");

    if (!list || !status) {

        return {
            getName: () => null,
            refresh() {},
            getResponse: () => null
        };

    }

    const loader = createDesignationLoader(
        async (index, settings) => {

            const url = "/api/source/" + index + "/designations" +
                (settings.offline ? "?offline=true" : "");

            const response = await fetchCatalogue(url, {
                signal: AbortSignal.timeout(15000)
            });

            if (!response.ok) {
                throw new Error("HTTP " + response.status);
            }

            return response.json();

        }
    );

    let currentIndex = null;

    let currentResponse = null;

    let items = [];

    let expanded = false;

    let commonName = null;

    function publish(name, gaiaId = null) {

        commonName = typeof name === "string" && name.trim()
            ? name.trim()
            : null;

        if (typeof CustomEvent !== "function") {
            return;
        }

        document.dispatchEvent(new CustomEvent(
            "gaia:designation-name",
            {
                detail: {
                    name: commonName,
                    gaiaId,
                    index: currentIndex
                }
            }
        ));

    }

    function setStatus(message) {

        status.textContent = message;
        status.hidden = false;

    }

    function copyRow(value, button) {

        const label = button.textContent;

        const restore = () => {
            window.setTimeout(() => {
                button.textContent = label;
            }, 1400);
        };

        const clipboard = navigator.clipboard;

        if (!clipboard || typeof clipboard.writeText !== "function") {

            button.textContent = "Copie impossible";
            restore();

            return;

        }

        clipboard.writeText(value).then(
            () => {
                button.textContent = "Copie";
                restore();
            },
            () => {
                button.textContent = "Copie impossible";
                restore();
            }
        );

    }

    function buildRow(item) {

        const row = document.createElement("li");

        row.className = "desig-row";
        row.dataset.kind = item.kind ?? "catalog";

        const value = document.createElement("span");

        value.className = "desig-v";
        value.textContent = item.value;

        const catalog = document.createElement("span");

        catalog.className = "desig-c";
        catalog.textContent = item.catalog ?? "";

        const copy = document.createElement("button");

        copy.type = "button";
        copy.className = "desig-copy";
        copy.textContent = "Copier";
        copy.setAttribute("aria-label", "Copier " + item.value);
        copy.addEventListener("click", () => copyRow(item.value, copy));

        row.append(value, catalog, copy);

        return row;

    }

    function renderItems() {

        const shown = expanded
            ? items
            : items.slice(0, VISIBLE_DESIGNATIONS);

        list.replaceChildren(...shown.map(buildRow));

        list.hidden = items.length === 0;

        if (items.length > VISIBLE_DESIGNATIONS) {

            more.hidden = false;
            more.textContent = expanded
                ? "Réduire la liste"
                : "Afficher les " + items.length + " désignations";

        } else {

            more.hidden = true;

        }

    }

    function renderMeta(response) {

        if (!response || !response.fetched_at) {

            meta.hidden = true;
            meta.textContent = "";

            return;

        }

        const origin = response.from_cache
            ? "cache local"
            : "requête SIMBAD";

        meta.hidden = false;
        meta.textContent =
            "Source : " + (response.provider ?? "SIMBAD") +
            " · " + origin +
            " · " + formatDate(response.fetched_at) +
            " · " + (response.notice ?? "");

    }

    function render(response) {

        currentResponse = response;
        currentIndex = response?.index ?? null;

        items = Array.isArray(response?.designations)
            ? response.designations
            : [];

        expanded = false;

        if (!response) {

            list.hidden = true;
            more.hidden = true;
            meta.hidden = true;
            publish(null);

            return;

        }

        publish(response.common_name ?? null, response.gaia_id ?? null);

        if (response.status === "ok" && items.length > 0) {

            status.hidden = true;
            status.textContent = "";
            renderItems();
            renderMeta(response);

            return;

        }

        list.hidden = true;
        more.hidden = true;
        renderMeta(null);

        if (response.status === "service_unavailable") {
            setStatus(SERVICE_MESSAGE);
            return;
        }

        if (response.status === "offline_unavailable") {
            setStatus(OFFLINE_MESSAGE);
            return;
        }

        if (response.status === "unverified") {
            setStatus(
                "La reponse ne confirme pas cet identifiant Gaia : " +
                "aucune designation n'est affichee."
            );
            return;
        }

        setStatus(
            "SIMBAD ne renvoie aucune designation pour cette source."
        );

    }

    async function load(index, refresh = false) {

        if (!Number.isInteger(index) || index < 0) {

            render(null);
            return;

        }

        setStatus("Chargement des désignations…");

        try {

            const outcome = await loader.load(index, {
                offline: Boolean(offlineToggle?.checked),
                refresh
            });

            if (outcome.stale || !outcome.response) {
                return;
            }

            render(outcome.response);

        } catch {

            if (currentIndex === index) {
                setStatus(
                    "Désignations indisponibles pour le moment. " +
                    "La fiche scientifique reste consultable."
                );
            }

        }

    }

    more?.addEventListener("click", () => {

        expanded = !expanded;
        renderItems();

    });

    document.addEventListener("gaia:selection", event => {

        const index = event.detail?.index;

        if (!Number.isInteger(index)) {

            loader.cancel();
            currentIndex = null;
            render(null);
            setStatus("Sélectionnez une étoile pour afficher ses désignations.");
            return;

        }

        load(index);

    });

    return {

        getName: () => commonName,

        getResponse: () => currentResponse,

        refresh() {

            if (Number.isInteger(currentIndex)) {
                load(currentIndex, true);
            }

        }

    };

}
