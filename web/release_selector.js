/**
 * Release and quality-profile selector.
 *
 * The application serves one release/profile pair at a time. A change asks the
 * server to build the new pair completely, then reloads the page: the reload is
 * what makes the switch atomic on the client side. Every buffer, every tool and
 * every index is rebuilt from the new metadata, in-flight requests are dropped
 * by the navigation itself, and no stale array from the previous release can
 * survive in a closure.
 *
 * Nothing is invented when a profile cannot be evaluated: the option reports
 * why, and the counts come from the server, never from a local guess.
 */

import {
    readPreference,
    writePreference
} from "./graphics_preferences.js";

const PROFILE_LABELS = {
    raw: "Brut",
    standard: "Standard",
    strict: "Strict",
    custom: "Personnalisé",
    environment: "Source Environment (expérimental)"
};

function element(tag, className, text) {

    const node = document.createElement(tag);

    if (className) {
        node.className = className;
    }

    if (text !== undefined) {
        node.textContent = text;
    }

    return node;

}

async function readJson(response, label) {

    if (!response.ok) {

        let detail = "";

        try {
            const payload = await response.json();
            detail = payload.detail ? " : " + payload.detail : "";
        } catch {
            detail = "";
        }

        throw new Error(label + " (HTTP " + response.status + ")" + detail);

    }

    return response.json();

}

function formatInteger(value) {

    return Number(value).toLocaleString("fr-FR");

}

export function setupReleaseSelector() {

    const container = document.getElementById("release-panel");

    if (!container) {
        return null;
    }

    const releaseSelect = element("select");
    releaseSelect.id = "release-select";
    releaseSelect.setAttribute("aria-label", "Release Gaia");

    const profileSelect = element("select");
    profileSelect.id = "profile-select";
    profileSelect.setAttribute("aria-label", "Profil de qualité");

    const status = element("p", "note release-status", "");
    status.id = "release-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");

    const report = element("div", "release-report");
    report.id = "release-report";

    const releaseLabel = element("label", "lab");
    releaseLabel.append(element("span", "", "Release"));
    releaseLabel.append(releaseSelect);

    const profileLabel = element("label", "lab");
    profileLabel.append(element("span", "", "Profil de qualité"));
    profileLabel.append(profileSelect);

    // En-tete repliable : le panneau occupait une grande partie de la hauteur
    // disponible et ecrasait l'inspecteur. Replie, il ne garde que cette
    // ligne, et l'espace rendu est remesure par atlas_shell.js.
    const head = element("div", "release-head");

    const headTitle = element("b", "", "Release et profil");

    const collapseButton = element("button");
    collapseButton.type = "button";
    collapseButton.id = "release-collapse";
    collapseButton.setAttribute("aria-controls", "release-body");

    const collapseIcon = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "svg"
    );

    collapseIcon.setAttribute("class", "ic");
    collapseIcon.setAttribute("aria-hidden", "true");

    const collapseUse = document.createElementNS(
        "http://www.w3.org/2000/svg",
        "use"
    );

    collapseUse.setAttribute("href", "#i-chv");

    collapseIcon.append(collapseUse);
    collapseButton.append(collapseIcon);
    head.append(headTitle, collapseButton);

    // Resume visible quand le panneau est replie : la release, le profil et,
    // s'il y en a un, l'avertissement restent lisibles sans deplier.
    const summary = element("p", "release-summary");
    summary.id = "release-summary";

    const body = element("div", "release-body");
    body.id = "release-body";
    body.append(releaseLabel, profileLabel, status, report);

    container.append(head, summary, body);

    let releases = [];
    let profiles = [];
    let switching = false;

    // Etat replie memorise : une session qui commence panneau ferme le
    // retrouve ferme, et l'inspecteur reprend la hauteur correspondante.
    let open = readPreference("releasePanelOpen");

    function applyPanelState() {

        container.classList.toggle("collapsed", !open);
        container.dataset.open = open ? "true" : "false";

        summary.hidden = open;

        collapseButton.setAttribute(
            "aria-expanded",
            open ? "true" : "false"
        );

        collapseButton.setAttribute(
            "aria-label",
            open
                ? "Replier le panneau release et profil"
                : "Déplier le panneau release et profil"
        );

        collapseButton.title = collapseButton.getAttribute("aria-label");

        document.getElementById("release-toggle")?.setAttribute(
            "aria-expanded",
            open ? "true" : "false"
        );

        writePreference("releasePanelOpen", open);

    }

    function togglePanel(next = null) {

        open = next === null ? !open : Boolean(next);

        applyPanelState();

    }

    collapseButton.addEventListener("click", () => togglePanel());

    document.getElementById("release-toggle")?.addEventListener(
        "click",
        () => togglePanel()
    );

    function currentRelease() {

        const entry = releases.find(item => item.name === releaseSelect.value);

        return entry ?? null;

    }

    function renderProfiles() {

        const release = currentRelease();

        profileSelect.replaceChildren();

        for (const profile of profiles) {

            const available = release
                ? release.profiles.includes(profile.name)
                : true;

            const option = element(
                "option",
                "",
                PROFILE_LABELS[profile.name] ?? profile.label
            );

            option.value = profile.name;

            // Un profil experimental est nomme comme tel dans la liste : il
            // n'est jamais le choix par defaut et il porte un avertissement.
            if (profile.experimental) {
                option.textContent += " · expérimental";
            }

            if (!available) {

                option.disabled = true;
                option.textContent += " (indisponible pour cette release)";

            }

            if (profile.active) {
                option.selected = true;
            }

            profileSelect.append(option);

        }

        profileSelect.disabled = switching;

    }

    function renderReport() {

        report.replaceChildren();

        const active = profiles.find(profile => profile.active);

        if (!active) {
            return;
        }

        const counts = active.counts;

        const activeLabel = PROFILE_LABELS[active.name] ?? active.name;

        if (!counts || !Number.isFinite(counts.kept)) {

            status.textContent =
                "Profil " + activeLabel +
                " : indisponible pour cette release.";

            summary.textContent =
                (releaseSelect.value || "Catalogue") + " · " + activeLabel;

            return;

        }

        const label = activeLabel;

        status.textContent =
            "Profil " + label + " actif · " +
            formatInteger(counts.kept) + " sources retenues sur " +
            formatInteger(counts.total) + ".";

        // Resume replie : la selection active et l'avertissement eventuel
        // restent visibles, sans deplier le panneau.
        summary.textContent =
            (releaseSelect.value || "Catalogue") + " · " + label +
            (active.experimental && active.warning
                ? " · avertissement"
                : "");

        const lines = [
            ["Sources totales", formatInteger(counts.total)],
            ["Sources retenues", formatInteger(counts.kept)],
            ["Sources exclues", formatInteger(counts.excluded)]
        ];

        for (const [rowLabel, value] of lines) {

            const row = element("div", "source-row");

            row.append(
                element("span", "source-label", rowLabel),
                element("span", "source-value", value)
            );

            report.append(row);

        }

        // Deux causes distinctes, repliees : un indicateur publie qui depasse
        // son seuil n'est pas un indicateur absent. Les nommer "mauvaise
        // qualite" confondrait les deux.
        const details = element("details", "release-split");

        details.append(element(
            "summary",
            "",
            "Détail du profil et des exclusions"
        ));

        const split = [
            [
                "Indicateur hors seuil",
                formatInteger(counts.excluded_quality ?? 0)
            ],
            [
                "dont indicateur non publié",
                formatInteger(counts.excluded_missing ?? 0)
            ],
            [
                "dont les deux à la fois",
                formatInteger(counts.excluded_both ?? 0)
            ]
        ];

        for (const [rowLabel, value] of split) {

            const row = element("div", "source-row");

            row.append(
                element("span", "source-label", rowLabel),
                element("span", "source-value", value)
            );

            details.append(row);

        }

        details.append(element(
            "p",
            "note",
            "Un indicateur non publié n'est pas une mauvaise qualité : " +
            "il rend le critère indécidable."
        ));

        // La lecture du profil est scientifique, donc gardee : elle est
        // seulement repliee avec le detail, pour que le panneau ne prenne pas
        // la hauteur des autres panneaux (DR4-08).
        details.append(element(
            "p",
            "note release-note",
            "Le profil Brut est une sélection par parallaxe mesurée " +
            "(≥ 10 mas et ≥ 10 fois son incertitude formelle), pas un " +
            "recensement exhaustif des étoiles à moins de 100 pc."
        ));

        report.append(details);

        // Avertissement du profil experimental : court, non intrusif, et
        // jamais masque quand le profil est actif.
        if (active.experimental && active.warning) {

            report.append(element(
                "p",
                "note release-note",
                active.warning
            ));

        }

    }

    async function load() {

        status.textContent = "Chargement des releases…";

        const [releasePayload, profilePayload] = await Promise.all([
            fetch("/api/releases", { cache: "no-store" })
                .then(response => readJson(response, "Releases indisponibles")),
            fetch("/api/profiles", { cache: "no-store" })
                .then(response => readJson(response, "Profils indisponibles"))
        ]);

        releases = releasePayload.releases;
        profiles = profilePayload.profiles;

        releaseSelect.replaceChildren();

        for (const release of releases) {

            const option = element("option", "", release.label);

            option.value = release.name;

            if (release.name === releasePayload.active?.release) {
                option.selected = true;
            }

            if (!release.available) {

                option.disabled = true;
                option.textContent += " (catalogue absent)";

            }

            releaseSelect.append(option);

        }

        releaseSelect.disabled = switching;

        renderProfiles();
        renderReport();
        applyPanelState();

    }

    async function switchState() {

        if (switching) {
            return;
        }

        switching = true;

        releaseSelect.disabled = true;
        profileSelect.disabled = true;

        status.textContent =
            "Préparation de " + releaseSelect.value + " (" +
            (PROFILE_LABELS[profileSelect.value] ?? profileSelect.value) +
            ") — environ 15 s pour DR4…";

        try {

            const payload = await readJson(
                await fetch("/api/release", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        release: releaseSelect.value,
                        profile: profileSelect.value
                    })
                }),
                "Changement de release refusé"
            );

            status.textContent = "Chargé : " + payload.release + " / " +
                (PROFILE_LABELS[payload.profile] ?? payload.profile) +
                " · " + formatInteger(payload.source_count) + " sources.";

            const url = new URL(window.location.href);
            url.searchParams.set("release", payload.release);
            url.searchParams.set("profile", payload.profile);
            window.location.replace(url.toString());

        } catch (error) {

            switching = false;

            status.textContent = "ERREUR : " + error.message;

            releaseSelect.disabled = false;

            await load().catch(() => undefined);

        }

    }

    // Choisir une release suffit : le profil courant (brut par defaut) est
    // applique tout de suite. Sans cela le selecteur changerait d'apparence
    // sans jamais changer le catalogue charge.
    releaseSelect.addEventListener("change", () => {

        renderProfiles();

        if (!profileSelect.value || profileSelect.selectedOptions[0]?.disabled) {
            profileSelect.value = "raw";
        }

        switchState();

    });

    profileSelect.addEventListener("change", switchState);

    load().catch(error => {

        status.textContent = "ERREUR : " + error.message;

    });

    return { reload: load };

}

/**
 * Measured density excesses, shown only for DR4 and only on request.
 *
 * Nothing here asserts an origin: the text repeats the DR4-02 caveat and the
 * table shows measured medians. A missing evidence file yields an explicit
 * "indisponible" instead of an empty table.
 */

export async function loadOverdensityNote(release) {

    const body = document.getElementById("overdensity-body");

    if (!body) {
        return;
    }

    if (release !== "DR4") {

        body.textContent =
            "Les mesures de surdensité ont été faites sur Gaia DR4.";

        return;

    }

    body.replaceChildren();

    body.append(element("p", "note", "Chargement des mesures…"));

    try {

        const payload = await readJson(
            await fetch("/api/overdensities", { cache: "no-store" }),
            "Mesures de surdensité indisponibles"
        );

        body.replaceChildren();

        if (!payload.available) {

            body.append(element(
                "p",
                "note",
                "Mesures indisponibles : " + (payload.reason ?? "")
            ));

            return;

        }

        const table = element("table", "overdensity-table");

        const head = element("tr");

        for (const label of ["Région", "Sources", "l", "b", "Cellule max"]) {

            head.append(element("th", "", label));

        }

        table.append(head);

        for (const region of payload.regions) {

            const row = element("tr");

            row.append(
                element("td", "", String(region.region)),
                element("td", "", formatInteger(region.source_count)),
                element("td", "", String(region.l_deg)),
                element("td", "", String(region.b_deg)),
                element("td", "", region.densest_cell === null
                    ? "—"
                    : formatInteger(region.densest_cell))
            );

            table.append(row);

        }

        body.append(table);
        body.append(element("p", "note", payload.caveat));
        body.append(element("p", "note", payload.distance_caveat));

    } catch (error) {

        body.replaceChildren();
        body.append(element("p", "note", "ERREUR : " + error.message));

    }

}
