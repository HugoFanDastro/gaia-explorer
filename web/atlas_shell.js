import { referenceEpochLabel } from "./time_science.js";

import {
    readPreference,
    writePreference
} from "./graphics_preferences.js";

import {
    STELLAR_PROFILE_NOTES,
    applyStellarProfileToMaterial
} from "./stellar_profiles.js";

/**
 * Coque d'interface « Atlas de nuit ».
 *
 * Un seul proprietaire pour l'etat visuel : le rail d'outils, la visibilite
 * des panneaux, l'en-tete de l'inspecteur, les filtres actifs, la frise, le
 * mode immersif et les raccourcis. Les controleurs scientifiques restent
 * maitres de leur contenu ; ils recoivent ici l'ordre d'afficher ou non.
 *
 * Ce module n'ecrit jamais de HTML dynamique (`innerHTML` interdit) et ne
 * declenche aucun calcul scientifique : les animations graphiques ne
 * recalculent rien.
 */

const TOOL_HEADERS = {

    star: [
        "Étoile sélectionnée",
        "Fiche stellaire",
        "Identifiant Gaia, astrométrie et cinématique"
    ],

    filters: [
        "Filtres scientifiques",
        "Sélection des sources",
        "Appliqués à la carte, aux comptages et au HR"
    ],

    measures: [
        "Mesures interstellaires",
        "Distances et voyage",
        "Positions à l’époque simulée"
    ],

    rank: [
        "Classements cinématiques",
        "Rencontres et vitesses",
        "Estimations relatives au Soleil"
    ],

    render: [
        "Réglages",
        "Rendu stellaire",
        "Effets esthétiques distincts des données"
    ]

};

const TOOL_KEYS = {

    e: "star",
    h: "hr",
    s: "filters",
    m: "measures",
    c: "rank",
    r: "render"

};

const MOVEMENT_MODE_LABELS = {

    orbit: "Repère du catalogue",
    orbit_free: "Pivot libre · clavier pour avancer",
    flight: "Vol libre · cliquer pour capturer la souris"

};

function formatInteger(value) {

    return Number(value).toLocaleString("fr-FR");

}

function isEditableTarget(target) {

    if (!target || !(target instanceof HTMLElement)) {
        return false;
    }

    return target.matches("input, textarea, select") ||
        target.isContentEditable;

}

export function setupAtlasShell(options) {

    const {
        navigation,
        autopilot,
        hrDiagram = null,
        distanceTool = null,
        rankings = null,
        filters = null,
        timeController = null,
        distanceRings = null,
        material = null,
        selection = null,
        catalogue = {}
    } = options;

    const get = id => document.getElementById(id);

    const root = document.documentElement;

    const body = document.body;

    const hrPanel = get("hr-panel");
    const inspector = get("insp");
    const sourcePanel = get("source-panel");
    const sourceEmpty = get("source-empty");
    const rail = get("rail");
    const dock = get("dock");
    const dockToggle = get("dock-toggle");
    const slider = get("time-slider");
    const ruler = get("time-ruler");
    const speedSelect = get("time-speed");
    const speedGroup = get("time-speed-group");
    const playButton = get("time-play");
    const immEpoch = get("imm-epoch");
    const immHint = get("imm-hint");
    const immRotate = get("imm-autorotate");
    const autoRotateToggle = get("auto-rotate");
    const distanceShells = get("distance-shells");
    const nightVision = get("night-vision");
    const stellarProfileGroup = get("stellar-profile");
    const selectionSphere = get("selection-sphere");
    const stellarProfileNote = get("stellar-profile-note");
    const typeProfileGroup = get("type-profile");
    const badge = get("badge-catalogue");
    const speedRow = get("spd");
    const hint = get("navigation-hint");
    const chips = get("chips");
    const searchInput = get("search-input");

    const panelSections = inspector
        ? Array.from(inspector.querySelectorAll("[data-p]"))
        : [];

    const state = {
        tool: null,
        hr: false,
        immersive: false,
        dockCollapsed: false,
        saved: null
    };

    let lastEpochRevision = -1;

    let lastShownEpoch = "";

    // Nom usuel et identifiant Gaia publies par la fiche stellaire (DA-R05).
    let starName = null;

    let starGaiaId = null;

    /* ===== INDICATEURS DU CATALOGUE ===== */

    function renderCatalogue() {

        if (!badge) {
            return;
        }

        const parts = [];

        if (catalogue.release) {
            parts.push("Gaia " + catalogue.release);
        }

        if (Number.isFinite(catalogue.sourceCount)) {
            parts.push(formatInteger(catalogue.sourceCount) + " sources");
        }

        // Le profil de qualite fait partie de l'etat scientifique : il est
        // affiche des qu'il n'est pas le profil brut, pour qu'aucun chiffre
        // ne puisse etre attribue au catalogue complet par erreur.
        if (catalogue.profile && catalogue.profileKey !== "raw") {
            parts.push("profil " + catalogue.profile.toLowerCase());
        }

        if (catalogue.epoch) {
            parts.push(catalogue.epoch);
        }

        badge.textContent = parts.length
            ? parts.join(" · ")
            : "Catalogue local";

    }

    /* ===== RAIL, PANNEAUX, EN-TETE ===== */

    function syncRail() {

        if (!rail) {
            return;
        }

        for (const button of rail.querySelectorAll("[data-tool]")) {

            const name = button.dataset.tool;

            const pressed = name === "imm"
                ? state.immersive
                : name === "hr"
                    ? state.hr
                    : state.tool === name;

            button.setAttribute(
                "aria-pressed",
                pressed ? "true" : "false"
            );

        }

    }

    function syncHeader() {

        const header = TOOL_HEADERS[state.tool];

        if (!header) {
            return;
        }

        const eyebrow = get("phe");
        const title = get("pht");
        const subtitle = get("phs");

        const namedStar = state.tool === "star" && starName !== null;

        eyebrow.textContent = header[0];
        title.textContent = namedStar ? starName : header[1];
        subtitle.textContent =
            namedStar && starGaiaId
                ? "Gaia " + (catalogue.release ?? "DR3") +
                    " " + starGaiaId
                : namedStar
                    ? "Nom usuel · identifiant Gaia ci-dessous"
                    : header[2];

        title.style.fontFamily =
            state.tool === "star" ? "" : "var(--f-ui)";

    }

    function apply() {

        if (hrPanel) {

            hrPanel.hidden = !state.hr;
            hrPanel.classList.toggle("off", !state.hr);

        }

        if (state.hr) {
            hrDiagram?.setVisible?.(true);
        }

        inspector?.classList.toggle(
            "off",
            state.tool === null
        );

        for (const section of panelSections) {

            section.hidden = section.dataset.p !== state.tool;

        }

        distanceTool?.setVisible?.(state.tool === "measures");

        rankings?.setVisible?.(state.tool === "rank");

        if (sourceEmpty) {
            sourceEmpty.hidden = state.tool !== "star" ||
                sourcePanel?.dataset.selected === "1";
        }

        syncHeader();
        syncRail();

    }

    function closeInspector() {

        state.tool = null;
        apply();

    }

    function openTool(name) {

        if (name === "imm") {
            toggleImmersive();
            return;
        }

        if (name === "hr") {

            state.hr = !state.hr;

        } else if (state.tool === name) {

            state.tool = null;

        } else {

            state.tool = name;

            if (state.hr && window.innerWidth <= 760) {
                state.hr = false;
            }

        }

        apply();

    }

    /* ===== FILTRES ACTIFS ===== */

    function removeFilter(element) {

        if (!element) {
            return;
        }

        element.checked = false;
        element.dispatchEvent(new Event("change", {
            bubbles: true
        }));

    }

    function filterChips() {

        const list = [];

        const distance = get("filter-distance-enabled");
        const magnitude = get("filter-magnitude-enabled");
        const color = get("filter-color-enabled");
        const snr = get("filter-snr-enabled");

        if (distance?.checked) {
            list.push([
                "d ≤ " + get("filter-distance").value + " pc",
                distance
            ]);
        }

        if (magnitude?.checked) {

            const min = get("filter-magnitude-min").value;
            const max = get("filter-magnitude-max").value;

            list.push([
                "M_G " + min + " … " + max,
                magnitude
            ]);

        }

        if (color?.checked) {

            const min = get("filter-color-min").value;
            const max = get("filter-color-max").value;

            list.push([
                "BP−RP " + min + " … " + max,
                color
            ]);

        }

        if (snr?.checked) {
            list.push([
                "S/B ≥ " + get("filter-snr").value,
                snr
            ]);
        }

        for (const [id, label] of [
            ["filter-rv", "Vitesse radiale"],
            ["filter-pm", "Mouvements propres"],
            ["filter-color-available", "Indice BP−RP"]
        ]) {

            const element = get(id);

            if (element?.checked) {
                list.push([label, element]);
            }

        }

        return list;

    }

    function renderChips() {

        if (!chips) {
            return;
        }

        const active = filterChips();

        chips.replaceChildren();

        for (const [label, element] of active) {

            const button = document.createElement("button");

            button.type = "button";
            button.setAttribute(
                "aria-label",
                "Retirer le filtre : " + label
            );

            const text = document.createElement("span");
            text.textContent = label;

            const icon = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "svg"
            );

            icon.setAttribute("class", "ic");
            icon.setAttribute("aria-hidden", "true");

            const use = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "use"
            );

            use.setAttribute("href", "#i-x");

            icon.appendChild(use);
            button.append(text, icon);

            button.addEventListener("click", () => {
                removeFilter(element);
            });

            chips.appendChild(button);

        }

    }

    /* ===== FRISE ===== */

    function renderRuler() {

        if (!ruler || !slider) {
            return;
        }

        const min = Number(slider.min);
        const max = Number(slider.max);

        if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) {
            return;
        }

        const span = max - min;

        const toPercent = value =>
            ((value - min) / span * 100).toFixed(3) + "%";

        ruler.replaceChildren();

        const steps = 10;

        for (let i = 0; i <= steps; i++) {

            const value = min + span * i / steps;

            const major = i % (steps / 2) === 0;

            const line = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "line"
            );

            line.setAttribute("x1", toPercent(value));
            line.setAttribute("x2", toPercent(value));
            line.setAttribute("y1", major ? "6" : "12");
            line.setAttribute("y2", "22");
            line.style.stroke = major ? "var(--mist)" : "var(--ash)";

            ruler.appendChild(line);

            if (!major) {
                continue;
            }

            const text = document.createElementNS(
                "http://www.w3.org/2000/svg",
                "text"
            );

            text.setAttribute("x", toPercent(value));
            text.setAttribute("y", "38");
            text.setAttribute(
                "text-anchor",
                i === 0 ? "start" : i === steps ? "end" : "middle"
            );

            text.style.fill = "var(--mist)";
            text.style.font = "10px var(--f-mono)";

            text.textContent = value === 0
                ? referenceEpochLabel()
                : (value > 0 ? "+" : "\u2212") +
                    formatInteger(Math.abs(value));

            ruler.appendChild(text);

        }

        const marker = document.createElementNS(
            "http://www.w3.org/2000/svg",
            "circle"
        );

        marker.setAttribute("cx", "50%");
        marker.setAttribute("cy", "7");
        marker.setAttribute("r", "3");
        marker.style.fill = "var(--amber)";

        ruler.appendChild(marker);

    }

    function syncDock() {

        if (!dock) {
            return;
        }

        dock.classList.toggle("col", state.dockCollapsed);

        dockToggle?.setAttribute(
            "aria-expanded",
            state.dockCollapsed ? "false" : "true"
        );

        dockToggle?.setAttribute(
            "aria-label",
            state.dockCollapsed
                ? "Déplier la frise temporelle"
                : "Réduire la frise temporelle"
        );

    }

    /* ===== ROTATION AUTOMATIQUE ===== */

    function syncAutoRotate(next) {

        const active = Boolean(next?.autoRotate);

        if (autoRotateToggle) {
            autoRotateToggle.checked = active;
        }

        immRotate?.setAttribute(
            "aria-pressed",
            active ? "true" : "false"
        );

        immRotate?.classList.toggle("pri", active);

    }

    function syncRotationAvailability() {

        const orbital = navigation.getMode() === "orbit";

        const locked = autopilot.isReducedMotion();

        if (autoRotateToggle) {

            autoRotateToggle.disabled = !orbital || locked;

            autoRotateToggle.title = locked
                ? "Désactivée : animations réduites demandées par le système"
                : orbital
                    ? "Rotation contemplative autour de la cible"
                    : "Disponible en navigation orbitale uniquement";

        }

        if (!orbital && autopilot.isAutoRotating()) {
            autopilot.stopAutoRotation("mode");
        }

        if (immRotate) {
            immRotate.hidden = !state.immersive || !orbital;
            immRotate.disabled = locked;
        }

    }

    /* ===== MODE IMMERSIF ===== */

    function syncImmersiveNavigation() {

        const orbitals = document.querySelectorAll("[data-imm-nav]");

        for (const button of orbitals) {

            button.setAttribute(
                "aria-checked",
                button.dataset.immNav === navigation.getMode()
                    ? "true"
                    : "false"
            );

        }

        syncRotationAvailability();

    }

    function immersiveHint() {

        if (!immHint) {
            return;
        }

        if (navigation.getMode() === "orbit") {
            immHint.textContent = autopilot.isAutoRotating()
                ? "Rotation contemplative · Échap pour quitter"
                : "Glisser pour orbiter · Échap pour quitter";
            return;
        }

        immHint.textContent = document.pointerLockElement
            ? "Souris pour regarder · ZQSD/WASD pour avancer · Échap pour quitter"
            : "Cliquer dans la carte pour capturer la souris · glisser pour regarder";

    }

    function enterImmersive() {

        if (state.immersive) {
            return;
        }

        state.saved = {
            mode: navigation.getMode(),
            tool: state.tool,
            hr: state.hr
        };

        state.immersive = true;

        body.classList.add("imm");

        autopilot.setAutoRotate(false);

        navigation.setMode("flight");

        syncImmersiveNavigation();
        immersiveHint();
        syncRail();

        navigation.requestPointerLock?.();

    }

    function exitImmersive() {

        if (!state.immersive) {
            return;
        }

        state.immersive = false;

        body.classList.remove("imm");
        body.removeAttribute("data-aiming");

        if (document.pointerLockElement) {
            document.exitPointerLock();
        }

        const saved = state.saved ?? {
            mode: "orbit",
            tool: null,
            hr: false
        };

        navigation.setMode(saved.mode);

        state.tool = saved.tool;
        state.hr = saved.hr;

        autopilot.setAutoRotate(false);

        state.saved = null;

        apply();
        syncImmersiveNavigation();
        immersiveHint();
        syncRail();

    }

    function toggleImmersive() {

        if (state.immersive) {
            exitImmersive();
        } else {
            enterImmersive();
        }

    }

    /* ===== INITIALISATION DES ECOUTEURS ===== */

    rail?.addEventListener("click", event => {

        const button = event.target.closest("[data-tool]");

        if (!button) {
            return;
        }

        openTool(button.dataset.tool);

    });

    get("hr-close")?.addEventListener("click", () => {

        state.hr = false;
        apply();

    });

    get("close-source")?.addEventListener("click", closeInspector);

    for (const tab of document.querySelectorAll(".tabs [data-tab]")) {

        tab.addEventListener("click", () => {

            for (const other of document.querySelectorAll(
                ".tabs [data-tab]"
            )) {

                other.setAttribute(
                    "aria-selected",
                    other === tab ? "true" : "false"
                );

            }

            for (const panel of document.querySelectorAll("[data-tp]")) {

                panel.hidden = panel.dataset.tp !== tab.dataset.tab;

            }

            if (tab.dataset.tab === "traj") {
                autopilot.stopAutoRotation("trajectory");
            }

        });

    }

    get("trajectory-enabled")?.addEventListener("change", () => {

        if (get("trajectory-enabled").checked) {
            autopilot.stopAutoRotation("trajectory");
        }

    });

    document.addEventListener("gaia:selection", event => {

        const index = event.detail?.index ?? null;

        if (sourcePanel) {
            sourcePanel.dataset.selected =
                index === null ? "0" : "1";
        }

        if (sourceEmpty) {
            sourceEmpty.hidden = index !== null;
        }

        if (index === null) {

            if (state.tool === "star") {
                closeInspector();
            }

            return;

        }

        autopilot.stopAutoRotation("selection");

        if (state.tool !== "star") {
            state.tool = "star";
            apply();
        }

    });

    dockToggle?.addEventListener("click", () => {

        state.dockCollapsed = !state.dockCollapsed;
        syncDock();

    });

    // La vitesse memorisee peut differer de celle ecrite dans la coque : les
    // boutons suivent le select, jamais l'inverse (DR4-09-B).
    if (speedGroup && speedSelect) {

        for (const button of speedGroup.querySelectorAll("[data-speed]")) {

            button.setAttribute(
                "aria-checked",
                button.dataset.speed === speedSelect.value
                    ? "true"
                    : "false"
            );

        }

    }

    speedGroup?.addEventListener("click", event => {

        const button = event.target.closest("[data-speed]");

        if (!button) {
            return;
        }

        for (const other of speedGroup.querySelectorAll("[data-speed]")) {
            other.setAttribute(
                "aria-checked",
                other === button ? "true" : "false"
            );
        }

        if (speedSelect) {
            speedSelect.value = button.dataset.speed;
        }

    });

    get("return-sun")?.addEventListener("click", () => {

        autopilot.flyTo({ x: 0, y: 0, z: 0 }, {
            distance: 2.5
        });

    });

    get("global-view")?.addEventListener("click", () => {

        autopilot.flyTo({ x: 0, y: 0, z: 0 }, {
            distance: 220
        });

    });

    for (const button of document.querySelectorAll("[data-nav]")) {

        button.addEventListener("click", () => {

            navigation.setMode(button.dataset.nav);

        });

    }

    for (const button of document.querySelectorAll("[data-imm-nav]")) {

        button.addEventListener("click", () => {

            navigation.setMode(button.dataset.immNav);

            if (button.dataset.immNav !== "orbit") {
                autopilot.setAutoRotate(false);
            }

            syncImmersiveNavigation();
            immersiveHint();

        });

    }

    get("imm-exit")?.addEventListener("click", exitImmersive);

    immRotate?.addEventListener("click", () => {

        autopilot.setAutoRotate(!autopilot.isAutoRotating());

        immersiveHint();

    });

    autoRotateToggle?.addEventListener("change", () => {

        const applied = autopilot.setAutoRotate(
            autoRotateToggle.checked
        );

        autoRotateToggle.checked = applied;

        if (autoRotateToggle.checked) {
            immersiveHint();
        }

    });

    function applyDistanceShells(value) {

        const visible = Boolean(value);

        if (distanceShells) {
            distanceShells.checked = visible;
        }

        distanceRings?.setVisible?.(visible);

        writePreference("distanceShells", visible);

    }

    function applyNightVision(value) {

        const night = Boolean(value);

        if (nightVision) {
            nightVision.checked = night;
        }

        root.dataset.theme = night ? "night" : "atlas";
        body.dataset.theme = night ? "night" : "atlas";

        if (material?.uniforms?.uNightVision) {
            material.uniforms.uNightVision.value = night;
        }

        writePreference("nightVision", night);

    }

    distanceShells?.addEventListener("change", () => {

        applyDistanceShells(distanceShells.checked);

    });

    nightVision?.addEventListener("change", () => {

        applyNightVision(nightVision.checked);

    });

    /* ===== PROFILS DE RENDU ET DE TYPOGRAPHIE (DA-R06, DA-R11) ===== */

    const TYPE_PROFILES = ["a", "b", "c"];

    // Quatre variantes : la reference historique reste le choix par defaut,
    // aucun nouveau rendu n'est impose avant validation (DA-R16). Toutes les
    // preferences graphiques passent par `graphics_preferences.js` (DA10) :
    // cle unique, validation et repli sur la valeur par defaut.

    function applyStellarProfile(value) {

        const index = applyStellarProfileToMaterial(material, value);

        // Le fond du ciel fait partie de la composition : il change avec la
        // variante, sans aucun cout par image (degrade statique en CSS).
        root.dataset.render = String(index);

        for (
            const button of
            stellarProfileGroup?.querySelectorAll("[data-profile]") ?? []
        ) {
            button.setAttribute(
                "aria-checked",
                Number(button.dataset.profile) === index
                    ? "true"
                    : "false"
            );
        }

        if (stellarProfileNote) {
            stellarProfileNote.textContent =
                STELLAR_PROFILE_NOTES[index];
        }

        writePreference("stellarProfile", index);

    }

    function applySelectionSphere(value) {

        const enabled = Boolean(value);

        if (selectionSphere) {
            selectionSphere.checked = enabled;
        }

        selection?.setSphereVisible?.(enabled);

        writePreference("selectionSphere", enabled);

    }

    function applyTypeProfile(value) {

        const profile = TYPE_PROFILES.includes(value) ? value : "a";

        root.dataset.type = profile;

        for (
            const button of
            typeProfileGroup?.querySelectorAll("[data-type-profile]") ?? []
        ) {
            button.setAttribute(
                "aria-checked",
                button.dataset.typeProfile === profile
                    ? "true"
                    : "false"
            );
        }

        writePreference("typeProfile", profile);

    }

    for (
        const button of
        stellarProfileGroup?.querySelectorAll("[data-profile]") ?? []
    ) {

        button.addEventListener("click", () => {
            applyStellarProfile(button.dataset.profile);
        });

    }

    for (
        const button of
        typeProfileGroup?.querySelectorAll("[data-type-profile]") ?? []
    ) {

        button.addEventListener("click", () => {
            applyTypeProfile(button.dataset.typeProfile);
        });

    }

    selectionSphere?.addEventListener("change", () => {
        applySelectionSphere(selectionSphere.checked);
    });

    applyStellarProfile(readPreference("stellarProfile"));
    applyTypeProfile(readPreference("typeProfile"));

    // Par defaut la sphere reste affichee, comme avant, mais desormais
    // discrete et bornee : rien n'est retire sans decision du proprietaire.
    applySelectionSphere(readPreference("selectionSphere"));

    // Memes regles pour l'ambiance et les reperes : etat du controle, effet
    // graphique et valeur memorisee sont restaures ensemble au chargement.
    applyNightVision(readPreference("nightVision"));
    applyDistanceShells(readPreference("distanceShells"));

    document.addEventListener("gaia:designation-name", event => {

        starName = event.detail?.name ?? null;
        starGaiaId = event.detail?.gaiaId ?? null;

        syncHeader();

    });

    document.addEventListener("pointerlockchange", () => {

        body.toggleAttribute(
            "data-aiming",
            Boolean(document.pointerLockElement)
        );

        immersiveHint();

    });

    navigation.onModeChange?.(mode => {

        for (const button of document.querySelectorAll("[data-nav]")) {

            button.setAttribute(
                "aria-checked",
                button.dataset.nav === mode ? "true" : "false"
            );

        }

        if (speedRow) {
            speedRow.hidden = mode !== "flight";
        }

        if (hint) {
            hint.textContent = MOVEMENT_MODE_LABELS[mode] ?? "";
        }

        syncRotationAvailability();
        syncImmersiveNavigation();

    });

    autopilot.subscribe(next => {

        syncAutoRotate(next);

        if (next.reducedMotion && !next.autoRotate) {
            autoRotateToggle?.setAttribute(
                "aria-disabled",
                "true"
            );
        }

    });

    filters?.subscribe(renderChips);

    document.addEventListener("keydown", event => {

        if (event.key === "Escape") {

            if (state.immersive) {
                event.preventDefault();
                exitImmersive();
                return;
            }

            if (state.tool !== null || state.hr) {
                closeInspector();
                state.hr = false;
                apply();
            }

            return;

        }

        if (isEditableTarget(event.target)) {
            return;
        }

        if (event.ctrlKey || event.metaKey || event.altKey) {
            return;
        }

        if (event.key === "/") {
            event.preventDefault();
            searchInput?.focus();
            return;
        }

        const key = event.key.toLowerCase();

        if (key === "f") {
            event.preventDefault();
            toggleImmersive();
            return;
        }

        // En vol libre ou en pivot libre, les lettres et l'espace pilotent
        // la camera : aucun raccourci d'outil ne leur est pris (DA-R03).
        if (navigation.getMode() !== "orbit") {
            return;
        }

        if (key === "t") {
            state.dockCollapsed = !state.dockCollapsed;
            syncDock();
            return;
        }

        if (event.key === " ") {

            if (event.target instanceof HTMLElement &&
                event.target.closest("button, input, select")) {
                return;
            }

            event.preventDefault();
            playButton?.click();
            return;

        }

        const tool = TOOL_KEYS[key];

        if (tool) {
            event.preventDefault();
            openTool(tool);
        }

    });

    /* ===== MISE A JOUR PAR IMAGE (sans recalcul) ===== */

    function update() {

        const revision = timeController
            ? timeController.getRevision()
            : -1;

        if (revision === lastEpochRevision) {
            return;
        }

        lastEpochRevision = revision;

        const epochLabel = get("time-epoch");

        const epoch = epochLabel ? epochLabel.textContent : "";

        if (epoch === lastShownEpoch) {
            return;
        }

        lastShownEpoch = epoch;

        if (immEpoch) {
            immEpoch.textContent = epoch;
        }

    }

    if (sourcePanel) {
        sourcePanel.dataset.selected = "0";
    }

    renderCatalogue();
    renderChips();
    renderRuler();
    syncDock();
    apply();
    syncImmersiveNavigation();
    immersiveHint();

    if (autoRotateToggle) {
        autoRotateToggle.checked = false;
    }

    if (typeof ResizeObserver === "function" && get("search")) {

        // La carte de recherche grandit quand un statut ou des filtres actifs
        // apparaissent : la colonne de gauche se decale d'autant.
        const search = get("search");

        const syncSearch = () => {

            const rect = search.getBoundingClientRect();

            if (rect.height > 0) {
                root.style.setProperty(
                    "--search-bottom",
                    Math.ceil(rect.bottom) + "px"
                );
            }

        };

        syncSearch();

        new ResizeObserver(syncSearch).observe(search);

    }

    if (typeof ResizeObserver === "function" && get("release-panel")) {

        // Le panneau release et profil occupe le coin superieur droit. La
        // colonne de droite (inspecteur) commence sous lui : les deux cartes
        // ne se superposent jamais, quelle que soit la hauteur du rapport.
        const releasePanel = get("release-panel");

        const syncRelease = () => {

            const rect = releasePanel.getBoundingClientRect();

            if (rect.height > 0) {
                root.style.setProperty(
                    "--release-bottom",
                    Math.ceil(rect.bottom) + "px"
                );
            }

        };

        syncRelease();

        new ResizeObserver(syncRelease).observe(releasePanel);

    }

    const bottomBar = get("bottom");

    const syncDockHeight = () => {

        const rect = bottomBar?.getBoundingClientRect();

        if (rect && rect.height > 0) {
            root.style.setProperty(
                "--bh",
                Math.ceil(rect.height) + 16 + "px"
            );
        }

    };

    // Mesure immediate : les panneaux doivent connaitre la hauteur reelle de
    // la barre basse des le premier rendu, pas seulement a son premier
    // changement de taille.
    syncDockHeight();

    if (typeof ResizeObserver === "function" && bottomBar) {
        new ResizeObserver(syncDockHeight).observe(bottomBar);
    }

    return {

        update,

        openTool,

        closeInspector,

        enterImmersive,

        exitImmersive,

        isImmersive: () => state.immersive,

        getTool: () => state.tool,

        refreshChips: renderChips

    };

}
