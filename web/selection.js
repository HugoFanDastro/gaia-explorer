import {
    fetchCatalogue,
    validateApiResponse,
    formatApiError
} from "./binary_protocol.js";
import * as THREE from "three";

import {
    screenedRadius,
    worldUnitsPerCssPixel
} from "./scene_scale.js";

import { currentDensityAt } from "./density_mode.js";

import {
    PICK_DEFAULTS,
    buildScreenIndex,
    depthRelation,
    rankCandidates,
    relativeDepth,
    spritePickRadius
} from "./picking.js";

import { readPreference, writePreference } from "./graphics_preferences.js";

const SELECTION_TIMEOUT_MS = 5000;

/** Sphere de selection : rayon en pixels CSS, borne et discret (DA-R14). */
const SPHERE_TARGET_PIXELS = 6;

const SPHERE_MIN_PIXELS = 4;

const SPHERE_MAX_PIXELS = 8;

/**
 * Publie la selection pour la coque d'interface. L'evenement est un confort :
 * son absence ne doit jamais empecher une selection aboutie.
 */

function notifySelection(index) {

    if (
        typeof CustomEvent !== "function" ||
        typeof document.dispatchEvent !== "function"
    ) {
        return;
    }

    document.dispatchEvent(new CustomEvent(
        "gaia:selection",
        { detail: { index } }
    ));

}

export function setupSelection(

    scene,

    camera,

    renderer,

    controls,

    stars,

    navigation,

    hrDiagram = null,

        distanceTool = null,
    timeController = null,
    trajectories = null

) {

    const panel = document.getElementById("source-panel");
    const details = document.getElementById("source-details");

    const closeButton = document.getElementById("close-source");
    const centerButton = document.getElementById("center-source");

    const canvas = renderer.domElement;

    const positions = stars.geometry.attributes.position;

    // Magnitudes du catalogue : memes attributs que le shader, lus pour
    // estimer la taille apparente d'un sprite candidat (DR4-09).
    const magnitudes = stars.geometry.attributes.absoluteMagnitude;

    const magnitudeValid = stars.geometry.attributes.magnitudeValid;

    const projected = new THREE.Vector3();

    // Sphere grillagee optionnelle : maille large, trait fin, opacite faible.
    // Son rayon est borne en pixels (voir `update`), donc elle ne grossit plus
    // au zoom et ne masque plus le reticule. Elle reste desactivable depuis
    // les reglages de rendu, pour comparer « reticule seul » et
    // « reticule + sphere » sans rien supprimer.
    const marker = new THREE.Mesh(
        new THREE.SphereGeometry(1, 10, 7),
        new THREE.MeshBasicMaterial({
            color: 0xf2b35e,
            wireframe: true,
            transparent: true,
            opacity: 0.22,
            depthTest: false,
            depthWrite: false
        })
    );

    marker.visible = false;
    marker.renderOrder = 100;

    scene.add(marker);

    let selectedPosition = null;

    let selectedIndex = null;

let selectedData = null;

let sphereVisible = true;

let lastDetailsRevision = -1;

let lastDetailsUpdate = 0;
    let pointerStart = null;
    let requestVersion = 0;
    let activeController = null;


    function format(value, digits = 2, unit = "") {

        if (value === null || value === undefined) {
            return "Non disponible";
        }

        return Number(value).toLocaleString("fr-FR", {
            maximumFractionDigits: digits
        }) + (unit ? " " + unit : "");

    }


    function addRow(label, value, title) {

        const row = document.createElement("div");
        row.className = "source-row";

        const labelElement = document.createElement("span");
        labelElement.className = "source-label";
        labelElement.textContent = label;

        const valueElement = document.createElement("span");
        valueElement.className = "source-value";
        valueElement.textContent = value;

        if (title) {
            valueElement.title = title;
        }

        row.append(labelElement, valueElement);
        details.appendChild(row);

    }


    function showDetails(data) {

        details.replaceChildren();

        const scientificVisibility =
    stars.geometry.attributes.scientificVisible;

if (
    scientificVisibility &&
    scientificVisibility.getX(data.index) < 0.5
) {

    addRow(
        "Visibilite",
        "Masquee par les filtres scientifiques"
    );

}

        addRow("Identifiant Gaia", data.source_id);

if (timeController && selectedPosition) {

    const status =
        timeController.getMotionStatus(data.index);

    // Trois categories distinctes, nommees avec leur sens exact. Une source
    // non propagee n'est pas une source immobile : elle n'a pas de donnee
    // cinematique publiee, ou la politique de propagation la laisse fixe.
    const motionLabels = {

        0: "Indisponible · aucune donnée cinématique publiée",

        1: timeController.includesPartial()
            ? "Mouvement propre seul · vitesse radiale non publiée"
            : "Mouvement propre seul · maintenue fixe",

        2: "Complet · mouvement propre et vitesse radiale"

    };

    addRow(
        "Cinematique",
        motionLabels[status]
    );

    if (status === 0) {

        addRow(
            "Pourquoi fixe",
            "Aucun mouvement propre ni vitesse radiale publiés : la source " +
            "reste à sa position d'époque. Ce n'est pas une source immobile."
        );

    }

    addRow(
        "Epoque relative",
        format(
            timeController.getEpoch(),
            0,
            "ans"
        )
    );

    addRow(
        "Distance simulee au Soleil",
        format(
            selectedPosition.length(),
            4,
            "pc"
        )
    );

}

        addRow(
            "Distance",
            format(data.distance_pc, 3, "pc")
        );

        addRow(
            "Distance",
            format(data.distance_ly, 3, "a.l.")
        );

        // Qualification de la distance : elle lit les indicateurs publies et
        // ne remplace jamais la valeur. Absente pour une release qui ne les
        // publie pas.
        if (data.distance_quality) {

            addRow(
                "Qualité de la distance",
                data.distance_quality.label,
                data.distance_quality.definition
            );

        }

        // Origine astrometrique : metadonnee independante. Elle nomme le
        // module qui a produit la solution, jamais sa qualite.
        if (data.astrometry && data.astrometry.origin) {

            addRow(
                "Origine astrométrique",
                data.astrometry.label,
                data.astrometry.definition
            );

        }

        // Densite locale (DR4-08) : lue dans le mode densite actif, avec son
        // unite et sa resolution. Elle n'existe pas quand le mode est
        // desactive, et elle vaut pour la population du profil, avant filtres.
        const localDensity = currentDensityAt(data.index);

        if (localDensity) {

            addRow(
                "Densité locale",
                format(localDensity.value, 3) + " " + localDensity.unit,
                localDensity.area + " — " + localDensity.caveat
            );

        }

        if (
            timeController &&
            timeController.getMotionStatus(data.index) === 1 &&
            !timeController.includesPartial()
        ) {

            addRow(
                "Pourquoi fixe",
                "Pas de vitesse radiale : activez « Extrapolations " +
                "partielles » pour propager le mouvement propre."
            );

        }

        addRow(
            "Ascension droite",
            format(data.ra_deg, 6, "°")
        );

        addRow(
            "Declinaison",
            format(data.dec_deg, 6, "°")
        );

        addRow(
            "Parallaxe",
            format(data.parallax_mas, 4, "mas")
        );

        addRow(
            "Erreur parallaxe",
            format(data.parallax_error_mas, 4, "mas")
        );

        addRow(
            "Rapport signal/bruit",
            format(data.parallax_snr)
        );

        addRow(
            "Magnitude apparente G",
            format(data.apparent_g_mag)
        );

        addRow(
            "Magnitude absolue G",
            format(data.absolute_g_mag)
        );

        addRow(
            "Indice BP-RP",
            format(data.bp_rp, 3)
        );

        // Indicateurs DR4 : affiches avec leur indisponibilite explicite,
        // jamais remplaces par zero ni masques comme s'ils valaient zero.
        if (data.quality) {

            const quality = data.quality.values ?? {};
            const unavailable = new Set(data.quality.unavailable ?? []);
            const missingLabel = "Non publié";

            if (data.release === "DR4") {

                addRow(
                    "RUWE",
                    unavailable.has("ruwe")
                        ? missingLabel
                        : format(quality.ruwe, 3)
                );

                addRow(
                    "Excès de bruit astrométrique",
                    unavailable.has("astrometric_excess_noise")
                        ? missingLabel
                        : format(quality.astrometric_excess_noise, 3, "mas")
                );

                addRow(
                    "Périodes de visibilité",
                    unavailable.has("visibility_periods_used")
                        ? missingLabel
                        : format(quality.visibility_periods_used, 0)
                );

                addRow(
                    "Covariance 5×5",
                    data.quality.covariance_known
                        ? "10 corrélations publiées"
                        : "Inconnue"
                );

            }

            addRow(
                "Époque de référence",
                data.reference_epoch_year === null ||
                data.reference_epoch_year === undefined
                    ? "Non disponible"
                    : "J" + format(data.reference_epoch_year, 3)
            );

        }

        addRow(
            "Mouvement propre RA*",
            format(data.pmra_mas_yr, 3, "mas/an")
        );

        addRow(
            "Mouvement propre Dec",
            format(data.pmdec_mas_yr, 3, "mas/an")
        );

        addRow(
            "Vitesse radiale",
            format(data.radial_velocity_km_s, 2, "km/s")
        );

    }



    /* ===== Selection precise (DR4-09) ===== */

    /*
     * Pourquoi ce bloc remplace l'ancienne recherche.
     *
     * L'ancien code retenait l'etoile dont le **centre** projetait au pixel le
     * plus proche du curseur, avec une tolerance fixe de 8 px, et ne comparait
     * la profondeur qu'en cas d'egalite exacte de distance. Dans une region
     * dense, une etoile de fond tombait donc souvent au pixel du curseur et
     * volait la selection, alors qu'une etoile de premier plan couvrait le
     * curseur de son sprite. Mesure avant correction (DR4 brut, 1,86 M de
     * sources) : selection de fond dans les deux cas signales.
     *
     * Le nouveau chemin :
     *
     * 1. un index spatial a l'ecran, construit une fois par etat de camera et
     *    par epoque (deux parcours lineaires, ~0,1 s pour 1,86 M de sources),
     *    puis interroge en quelques mailles seulement ;
     * 2. la taille reelle du sprite de chaque candidat, calculee avec les
     *    memes uniformes que le shader (meme loi de Pogson, meme compression) ;
     * 3. `rankCandidates` (voir `picking.js`) : couverture d'abord, profondeur
     *    ensuite, ecart au bord pour finir ;
     * 4. les filtres scientifiques et la magnitude limite sont appliques au
     *    moment de la requete, donc un filtre actif retire bien sa source des
     *    candidats, sans reconstruire l'index.
     */

    const pickBuffers = {
        screenX: null,
        screenY: null,
        depth: null,
        count: 0
    };

    let pickIndex = null;

    let pickSignature = "";

    let pickBuildMs = 0;

    let lastPick = {
        target: null,
        candidates: [],
        covering: 0,
        latencyMs: 0,
        buildMs: 0
    };

    let hoverPick = null;

    let hoverTimer = null;

    let hoverSignature = "";

    let preciseMode = readPreference("precisePick") === true;

    let hoverPreview = readPreference("hoverPreview") !== false;

    /** Signature : tout ce qui deplace un point a l'ecran ou dans le temps. */
    function pickSignatureNow() {

        camera.updateMatrixWorld(true);

        const epoch = timeController && typeof timeController.getRevision === "function"
            ? timeController.getRevision()
            : -1;

        return [
            camera.position.x, camera.position.y, camera.position.z,
            camera.quaternion.x, camera.quaternion.y,
            camera.quaternion.z, camera.quaternion.w,
            camera.fov, camera.aspect,
            canvas.clientWidth, canvas.clientHeight,
            renderer.getPixelRatio(),
            epoch
        ].join("|");

    }

    function ensurePickIndex() {

        const width = canvas.clientWidth;

        const height = canvas.clientHeight;

        const count = positions.count;

        const signature = pickSignatureNow();

        if (
            pickIndex !== null &&
            signature === pickSignature &&
            pickBuffers.count === count
        ) {
            return pickIndex;
        }

        const started = performance.now();

        if (pickBuffers.count !== count) {

            pickBuffers.screenX = new Float32Array(count);
            pickBuffers.screenY = new Float32Array(count);
            pickBuffers.depth = new Float32Array(count);
            pickBuffers.count = count;

        }

        const { screenX, screenY, depth } = pickBuffers;

        const probe = new THREE.Vector3();

        for (let i = 0; i < count; i++) {

            if (timeController) {

                timeController.getPosition(i, probe);

            } else {

                probe.fromBufferAttribute(positions, i);

            }

            probe.applyMatrix4(stars.matrixWorld);

            const worldDistance = probe.distanceTo(camera.position);

            probe.project(camera);

            if (
                !Number.isFinite(probe.x) ||
                !Number.isFinite(probe.y) ||
                !Number.isFinite(probe.z) ||
                probe.z < -1 || probe.z > 1
            ) {

                screenX[i] = Number.NaN;
                screenY[i] = Number.NaN;
                depth[i] = worldDistance;

                continue;

            }

            screenX[i] = (probe.x + 1) * width / 2;
            screenY[i] = (1 - probe.y) * height / 2;
            depth[i] = worldDistance;

        }

        pickIndex = buildScreenIndex(
            { screenX, screenY },
            {
                count,
                width,
                height,
                cellSizePx: PICK_DEFAULTS.cellSizePx,
                radiusPx: 40
            }
        );

        pickSignature = signature;
        pickBuildMs = performance.now() - started;

        return pickIndex;

    }

    function clampValue(value, low, high) {
        return Math.min(high, Math.max(low, value));
    }

    /**
     * Taille du sprite a l'ecran, en pixels du tampon, exactement comme le
     * vertex shader la calcule. `null` quand la source n'est pas dessinee :
     * masquee par un filtre (l'appelant le verifie), hors magnitude limite,
     * ou sans magnitude valide affichee a 1 px.
     */
    function spriteSizeDevicePixels(index, worldDistance) {

        const uniforms = stars.material.uniforms;

        const pixelRatio = uniforms?.uPixelRatio?.value ?? renderer.getPixelRatio();

        const photometric = uniforms?.uPhotometric?.value ?? true;

        if (!photometric) {
            return 1.0 * pixelRatio;
        }

        const valid = magnitudeValid
            ? magnitudeValid.getX(index)
            : 1;

        if (valid < 0.5) {
            return 1.0 * pixelRatio;
        }

        const magnitude = magnitudes
            ? magnitudes.getX(index)
            : Number.NaN;

        if (!Number.isFinite(magnitude)) {
            return 1.0 * pixelRatio;
        }

        const apparent = magnitude +
            5 * Math.log10(Math.max(worldDistance, 0.001) / 10);

        const limit = uniforms?.uMagnitudeLimit?.value ?? 22;

        if (apparent > limit) {
            return null;
        }

        const displayed = apparent - (uniforms?.uExposure?.value ?? 0);

        const logBrightness = clampValue(
            (uniforms?.uResponseSlope?.value ?? 0.12) *
                ((uniforms?.uResponseRef?.value ?? 6) - displayed),
            uniforms?.uResponseMin?.value ?? -6,
            uniforms?.uResponseMax?.value ?? 6
        );

        const brightness = Math.pow(10, logBrightness);

        let size = clampValue(
            (uniforms?.uSizeGain?.value ?? 1.62) *
                Math.pow(brightness, uniforms?.uSizeGamma?.value ?? 1),
            uniforms?.uSizeMin?.value ?? 1,
            uniforms?.uSizeMax?.value ?? 27
        ) * pixelRatio;

        // Rendu analytique des densites : taille fixe, donc la selection lit
        // la meme valeur que le shader.
        if ((uniforms?.uDensityAnalytic?.value ?? 0) > 0.5) {
            return 3.0 * pixelRatio;
        }

        const opacity = clampValue(
            (uniforms?.uOpacityGain?.value ?? 0.72) *
                Math.pow(brightness, uniforms?.uOpacityGamma?.value ?? 1) *
                (uniforms?.uFieldGain?.value ?? 1),
            uniforms?.uAlphaMin?.value ?? 0.04,
            uniforms?.uAlphaMax?.value ?? 1
        );

        const faintAlpha = uniforms?.uFaintAlpha?.value ?? 0;

        const faintSize = uniforms?.uFaintSize?.value ?? 0;

        if (faintAlpha > 0 || faintSize > 0) {

            const faint = 1 - clampValue((opacity - 0) / 0.30, 0, 1);

            size = Math.max(
                size,
                Math.min(faintSize * faint, 1.6) * pixelRatio
            );

        }

        return size;

    }

    /**
     * Candidats autour d'un point de l'ecran, dans l'ordre de decision.
     * Aucune recherche exhaustive : l'index limite le parcours aux mailles
     * voisines du curseur.
     */
    function candidateAt(clientX, clientY) {

        const started = performance.now();

        const empty = {
            target: null,
            candidates: [],
            covering: 0,
            latencyMs: 0,
            buildMs: pickBuildMs
        };

        const rect = canvas.getBoundingClientRect();

        if (!(rect.width > 0) || !(rect.height > 0)) {
            return empty;
        }

        const x = clientX - rect.left;

        const y = clientY - rect.top;

        if (x < 0 || y < 0 || x > rect.width || y > rect.height) {
            return empty;
        }

        const index = ensurePickIndex();

        const { screenX, screenY, depth } = pickBuffers;

        const searchRadius = preciseMode ? 40 : 32;

        const nearby = index.near(x, y, searchRadius);

        const scientificVisibility =
            stars.geometry.attributes.scientificVisible;

        const pixelRatio = stars.material.uniforms?.uPixelRatio?.value ??
            renderer.getPixelRatio();

        // Premier passage : distance au curseur seulement. La taille exacte
        // d'un sprite coute un logarithme et une puissance ; dans un coeur
        // tres dense, des centaines de sources tombent dans la maille.
        const rough = [];

        for (let k = 0; k < nearby.length; k++) {

            const i = nearby[k];

            const dx = screenX[i] - x;

            const dy = screenY[i] - y;

            const pixelDistance = Math.hypot(dx, dy);

            if (!(pixelDistance <= searchRadius)) {
                continue;
            }

            if (
                scientificVisibility &&
                scientificVisibility.getX(i) < 0.5
            ) {
                continue;
            }

            rough.push({ index: i, pixelDistance });

        }

        // Deuxieme passage : taille exacte des seules sources les plus proches
        // du curseur. Le rayon maximal d'un sprite vaut 9 px CSS (taille 27 px
        // du tampon a 1,5) : une source plus loin que ce rayon ne peut pas
        // couvrir le curseur, et 96 candidats deja indiscernables a l'ecran
        // bornent le travail par clic.
        rough.sort((a, b) => a.pixelDistance - b.pixelDistance);

        const candidates = [];

        for (const item of rough.slice(0, 96)) {

            const i = item.index;

            const size = spriteSizeDevicePixels(i, depth[i]);

            if (size === null) {
                continue;
            }

            candidates.push({
                index: i,
                pixelDistance: item.pixelDistance,
                radiusPx: spritePickRadius(size, pixelRatio),
                depth: depth[i],
                visible: true
            });

        }

        const ranked = rankCandidates(
            candidates,
            {
                tolerancePx: preciseMode
                    ? PICK_DEFAULTS.preciseTolerancePx
                    : PICK_DEFAULTS.tolerancePx,
                minRadiusPx: PICK_DEFAULTS.minRadiusPx,
                maxCandidates: preciseMode ? 8 : PICK_DEFAULTS.maxCandidates
            }
        );

        lastPick = {
            target: ranked.target,
            candidates: ranked.candidates,
            covering: ranked.covering,
            latencyMs: performance.now() - started,
            buildMs: pickBuildMs
        };

        return lastPick;

    }

    /* ===== Apercu au survol ===== */

    const pickLayer = document.getElementById("pick-layer");

    const pickRing = document.getElementById("pick-ring");

    const pickHint = document.getElementById("pick-hint");

    function clearHover() {

        hoverPick = null;

        if (pickLayer) {
            pickLayer.hidden = true;
        }

    }

    function describeCandidate(index) {

        const uniforms = stars.material.uniforms;

        const worldDistance = pickBuffers.depth?.[index] ?? null;

        let apparent = null;

        if (
            magnitudes &&
            magnitudeValid &&
            magnitudeValid.getX(index) > 0.5 &&
            Number.isFinite(worldDistance)
        ) {

            apparent = magnitudes.getX(index) +
                5 * Math.log10(Math.max(worldDistance, 0.001) / 10);

        }

        return {
            index,
            apparentMagnitude: apparent,
            distancePc: Number.isFinite(worldDistance) ? worldDistance : null,
            moveable: timeController
                ? timeController.getMotionStatus(index) > 0
                : false,
            photometric: uniforms?.uPhotometric?.value ?? true
        };

    }

    function updateHoverFrom(clientX, clientY) {

        if (!hoverPreview || !pickLayer || !pickRing || !pickHint) {
            return;
        }

        if (navigation.isFlightMode() || navigation.isLooking()) {
            clearHover();
            return;
        }

        // L'index coute un parcours du catalogue : on ne le reconstruit pas
        // pendant que la camera bouge. Si elle a bouge depuis l'armement du
        // survol, l'apercu est abandonne et le prochain mouvement du curseur
        // le redemandera, camera stable.
        if (hoverSignature !== pickSignatureNow()) {
            clearHover();
            return;
        }

        const pick = candidateAt(clientX, clientY);

        if (pick.target === null) {
            clearHover();
            return;
        }

        hoverPick = {
            index: pick.target,
            candidates: pick.candidates
        };

        const info = describeCandidate(pick.target);

        pickHint.textContent = info.apparentMagnitude === null
            ? "Gaia #" + (info.index + 1)
            : "G " + info.apparentMagnitude.toLocaleString(
                "fr-FR",
                { maximumFractionDigits: 2 }
            ) + (info.distancePc === null
                ? ""
                : " · " + info.distancePc.toLocaleString(
                    "fr-FR",
                    { maximumFractionDigits: 1 }
                ) + " pc");

        pickLayer.hidden = false;

    }

    /** Place l'anneau et l'etiquette sur l'etoile visee, chaque image. */
    function updateHoverMarker() {

        if (!hoverPick || !pickLayer || !pickRing) {
            return;
        }

        const index = hoverPick.index;

        const probe = new THREE.Vector3();

        if (timeController) {
            timeController.getPosition(index, probe);
        } else {
            probe.fromBufferAttribute(positions, index);
        }

        probe.applyMatrix4(stars.matrixWorld);

        const distance = probe.distanceTo(camera.position);

        camera.updateMatrixWorld();
        probe.project(camera);

        if (
            probe.z < -1 || probe.z > 1 ||
            !Number.isFinite(probe.x) || !Number.isFinite(probe.y)
        ) {
            pickLayer.hidden = true;
            return;
        }

        const rect = canvas.getBoundingClientRect();

        const x = (probe.x + 1) * rect.width / 2;

        const y = (1 - probe.y) * rect.height / 2;

        const size = spriteSizeDevicePixels(index, distance);

        const radius = Math.max(
            7,
            spritePickRadius(size ?? 3, renderer.getPixelRatio()) + 4
        );

        pickRing.style.transform =
            "translate(" + (x - radius) + "px," + (y - radius) + "px)";

        pickRing.style.width = (radius * 2) + "px";

        pickRing.style.height = (radius * 2) + "px";

        pickHint.style.transform =
            "translate(" + (x + radius + 6) + "px," + (y - 9) + "px)";

        pickLayer.hidden = false;

    }

    /* ===== Liste de candidats ===== */

    const candidateBox = document.getElementById("pick-candidates");

    const candidateList = document.getElementById("pick-candidate-list");

    const candidateNote = document.getElementById("pick-candidate-note");

    const candidateCache = new Map();

    function candidateLabel(info) {

        const parts = [];

        if (info.apparentMagnitude !== null) {
            parts.push("G " + info.apparentMagnitude.toLocaleString(
                "fr-FR",
                { maximumFractionDigits: 2 }
            ));
        } else {
            parts.push("magnitude inconnue");
        }

        // La distance affichee est celle du catalogue, demandee a l'API
        // ci-dessous. Tant qu'elle n'est pas arrivee, la ligne garde sa
        // magnitude et son ecart au curseur : aucun chiffre invente.
        return parts.join(" · ");

    }

    function clearCandidates() {

        if (candidateBox) {
            candidateBox.hidden = true;
        }

        if (candidateList) {
            candidateList.replaceChildren();
        }

    }

    function renderCandidates(pick) {

        if (
            !candidateBox ||
            !candidateList ||
            !pick ||
            pick.candidates.length < 2
        ) {
            clearCandidates();
            return;
        }

        const targetDepth = pick.candidates[0].depth;

        candidateList.replaceChildren();

        for (const candidate of pick.candidates) {

            const info = describeCandidate(candidate.index);

            const row = document.createElement("button");

            row.type = "button";
            row.className = "pick-item";
            row.dataset.index = String(candidate.index);

            const isTarget = candidate.index === pick.target;

            row.setAttribute("aria-pressed", isTarget ? "true" : "false");

            const idElement = document.createElement("span");

            idElement.className = "pick-id";

            idElement.textContent = "#" + (candidate.index + 1);

            const metaElement = document.createElement("span");

            metaElement.className = "pick-meta";

            const delta = Math.round(candidate.pixelDistance * 10) / 10;

            const relation = candidate.index === pick.target
                ? "cible"
                : depthRelation(candidate.depth, targetDepth);

            metaElement.textContent =
                candidateLabel(info) +
                " · " + delta.toLocaleString("fr-FR") + " px" +
                " · " + relation;

            row.append(idElement, metaElement);

            row.addEventListener("click", () => {

                selectSource(candidate.index);

                renderCandidates({
                    ...pick,
                    target: candidate.index
                });

            });

            candidateList.append(row);

            // Identifiant Gaia et distance publiee, demandes a l'API pour la
            // seule poignee de candidats affiches. Une erreur laisse le
            // numero d'ordre : elle n'empeche ni la selection ni la lecture.
            const cached = candidateCache.get(candidate.index);

            if (cached) {

                idElement.textContent = cached;

            } else {

                fetchCatalogue("/api/source/" + candidate.index)
                    .then(response => validateApiResponse(response))
                    .then(response => response.json())
                    .then(data => {

                        const text = "Gaia " + data.source_id;

                        candidateCache.set(candidate.index, text);

                        idElement.textContent = text;

                        const distance = Number(data.distance_pc);

                        if (Number.isFinite(distance)) {

                            metaElement.textContent =
                                candidateLabel(info) +
                                " · " + distance.toLocaleString(
                                    "fr-FR",
                                    { maximumFractionDigits: 1 }
                                ) + " pc" +
                                " · " + delta.toLocaleString("fr-FR") + " px" +
                                " · " + relation;

                        }

                        idElement.title = text;

                    })
                    .catch(() => {
                        idElement.title = "Identifiant indisponible";
                    });

            }

        }

        if (candidateNote) {

            const hidden = pick.candidates.length;

            candidateNote.textContent =
                hidden + " étoiles sous le curseur, de la plus proche de la " +
                "caméra à la plus lointaine. Le clic a retenu la première ; " +
                "les autres restent sélectionnables ici.";

        }

        candidateBox.hidden = false;

    }

        async function selectSource(index) {

        if (
            !Number.isSafeInteger(index) ||
            index < 0 ||
            index >= positions.count
        ) {
            return false;
        }

        const version = ++requestVersion;

        if (activeController) {
            activeController.abort();
        }

        activeController = new AbortController();

        panel.hidden = false;
        centerButton.disabled = true;

        details.textContent = "Chargement...";

        marker.visible = false;
selectedPosition = null;
selectedIndex = null;
selectedData = null;

hrDiagram?.setSelectedSource(null);
distanceTool?.setSelectedSource(null);
trajectories?.setSelectedSource(null);

        try {

            const response = await fetchCatalogue(
                `/api/source/${index}`,
                {
                    signal: AbortSignal.any([
    activeController.signal,
    AbortSignal.timeout(SELECTION_TIMEOUT_MS)
])
                }
            );

            validateApiResponse(
    response,
    "Source introuvable."
);

            const data = await response.json();

            if (version !== requestVersion) {
                return;
            }

            if (data.index !== index) {
                throw new Error("Index incoherent");
            }

            selectedIndex = index;
selectedData = data;

selectedPosition = new THREE.Vector3();

if (timeController) {

    timeController.getPosition(
        index,
        selectedPosition
    );

} else {

    selectedPosition.fromBufferAttribute(
        positions,
        index
    );

}

selectedPosition.applyMatrix4(
    stars.matrixWorld
);

            marker.position.copy(selectedPosition);

            const scientificVisibility =
    stars.geometry.attributes.scientificVisible;

marker.visible =
    sphereVisible &&
    (
        !scientificVisibility ||
        scientificVisibility.getX(index) > 0.5
    );

            showDetails(data);

            hrDiagram?.setSelectedSource(index);

            distanceTool?.setSelectedSource(data);

            trajectories?.setSelectedSource(index);

            centerButton.disabled = false;

notifySelection(index);

return true;

        } catch (error) {

            if (
                error.name === "AbortError" ||
                version !== requestVersion
            ) {
                return;
            }

            if (error.name === "TimeoutError") {

    details.textContent =
        "Delai de chargement de la source depasse.";

} else {

    details.textContent =
        "ERREUR : " + formatApiError(error);

}

        }

    }


    function closeSelection() {

    requestVersion++;

    if (activeController) {

        activeController.abort();

    }

    panel.hidden = true;

    marker.visible = false;

    selectedPosition = null;

    selectedIndex = null;

    selectedData = null;

    centerButton.disabled = true;

    clearCandidates();

    notifySelection(null);

    hrDiagram?.setSelectedSource(null);

    distanceTool?.setSelectedSource(null);

    trajectories?.setSelectedSource(null);

}

    canvas.addEventListener("pointerdown", event => {

        if (
    navigation.isFlightMode() ||
    navigation.isLooking() ||
    event.altKey
) {

    pointerStart = null;

    return;

}

        if (!event.isPrimary || event.button !== 0) {
            pointerStart = null;
            return;
        }

        pointerStart = {
            id: event.pointerId,
            x: event.clientX,
            y: event.clientY
        };

    });


    canvas.addEventListener("pointercancel", () => {
        pointerStart = null;
    });

    canvas.addEventListener("pointermove", event => {

        if (!hoverPreview) {
            return;
        }

        if (
            pointerStart ||
            navigation.isFlightMode() ||
            navigation.isLooking() ||
            event.altKey
        ) {
            clearHover();
            return;
        }

        const clientX = event.clientX;
        const clientY = event.clientY;

        hoverSignature = pickSignatureNow();

        clearTimeout(hoverTimer);

        // Le survol attend l'arret du curseur : la construction de l'index
        // coute deux parcours lineaires, elle ne doit pas suivre chaque pixel.
        hoverTimer = setTimeout(() => {
            updateHoverFrom(clientX, clientY);
        }, 90);

    });

    canvas.addEventListener("pointerleave", () => {
        clearTimeout(hoverTimer);
        clearHover();
    });


    canvas.addEventListener("pointerup", event => {

        if (
    navigation.isFlightMode() ||
    navigation.isLooking() ||
    event.altKey
) {

    pointerStart = null;

    return;

}

        if (
            !pointerStart ||
            pointerStart.id !== event.pointerId
        ) {
            return;
        }

        const movement = Math.hypot(
            event.clientX - pointerStart.x,
            event.clientY - pointerStart.y
        );

        pointerStart = null;

        if (movement > 5) {
            return;
        }

        const start = performance.now();

        const pick = candidateAt(
            event.clientX,
            event.clientY
        );

        console.log(
            "Selection : " +
            pick.candidates.length +
            " candidat(s), " +
            pick.latencyMs.toFixed(2) +
            " ms (index " +
            pick.buildMs.toFixed(2) +
            " ms)"
        );

        // Verdict expose pour la validation navigateur : nombre de
        // candidats, cible, latence et cout de l'index.
        window.__gaiaPick = {
            target: pick.target,
            candidates: pick.candidates.map(
                item => ({
                    index: item.index,
                    pixelDistance: item.pixelDistance,
                    radiusPx: item.radiusPx,
                    depth: item.depth
                })
            ),
            covering: pick.covering,
            latencyMs: pick.latencyMs,
            buildMs: pick.buildMs,
            elapsedMs: performance.now() - start
        };

        clearHover();

        if (pick.target !== null && pick.target >= 0) {

            selectSource(pick.target);

            renderCandidates(pick);

        }

    });


    closeButton.addEventListener(
        "click",
        closeSelection
    );


    centerButton.addEventListener("click", () => {

        if (!selectedPosition) {
            return;
        }

        navigation.setMode("orbit");

        if (navigation.flyTo?.(selectedPosition)) {
            return;
        }

        const offset = camera.position.clone()
            .sub(controls.target);

        controls.target.copy(selectedPosition);

        camera.position.copy(selectedPosition)
            .add(offset);

        controls.update();

    });


    /* ===== Reglages de la selection (DR4-09) ===== */

    function applyPreciseMode(value) {

        preciseMode = Boolean(value);

        writePreference("precisePick", preciseMode);

        const box = document.getElementById("precise-pick");

        if (box) {
            box.checked = preciseMode;
        }

        // La tolerance change : l'apercu courant n'est plus valable.
        clearHover();

        return preciseMode;

    }

    function applyHoverPreview(value) {

        hoverPreview = Boolean(value);

        writePreference("hoverPreview", hoverPreview);

        const box = document.getElementById("hover-pick");

        if (box) {
            box.checked = hoverPreview;
        }

        if (!hoverPreview) {
            clearTimeout(hoverTimer);
            clearHover();
        }

        return hoverPreview;

    }

    const preciseBox = document.getElementById("precise-pick");

    const hoverBox = document.getElementById("hover-pick");

    if (preciseBox) {

        preciseBox.checked = preciseMode;

        preciseBox.addEventListener(
            "change",
            () => applyPreciseMode(preciseBox.checked)
        );

    }

    if (hoverBox) {

        hoverBox.checked = hoverPreview;

        hoverBox.addEventListener(
            "change",
            () => applyHoverPreview(hoverBox.checked)
        );

    }

    function update() {

    updateHoverMarker();

    if (
        selectedIndex === null ||
        selectedPosition === null
    ) {

        marker.visible = false;

        return;

    }

    const scientificVisibility =
        stars.geometry.attributes.scientificVisible;

    marker.visible =
        sphereVisible &&
        (
            !scientificVisibility ||
            scientificVisibility.getX(selectedIndex) > 0.5
        );

    if (
        timeController &&
        selectedIndex !== null &&
        selectedPosition !== null
    ) {

        timeController.getPosition(
            selectedIndex,
            selectedPosition
        );

        selectedPosition.applyMatrix4(
            stars.matrixWorld
        );

        marker.position.copy(
            selectedPosition
        );

        const revision =
            timeController.getRevision();

        const now = performance.now();

        if (
            selectedData &&
            revision !== lastDetailsRevision &&
            now - lastDetailsUpdate >= 100
        ) {

            showDetails(selectedData);

            lastDetailsRevision = revision;

            lastDetailsUpdate = now;

        }

    }

    const distance = camera.position.distanceTo(
        marker.position
    );

    // Rayon en pixels CSS : la sphere garde la meme taille apparente a toute
    // distance, reste sous le diametre du reticule et ne le masque pas.
    const radius = screenedRadius({
        pixels: SPHERE_TARGET_PIXELS,
        minPx: SPHERE_MIN_PIXELS,
        maxPx: SPHERE_MAX_PIXELS,
        worldPerPixel: worldUnitsPerCssPixel(
            camera,
            distance,
            canvas.clientHeight
        )
    });

    marker.scale.setScalar(
        radius > 0
            ? radius
            : Math.max(0.0001, distance * 0.004)
    );

}


return {
    update,
    selectSource,
    close: closeSelection,

    // La sphere grillagee est optionnelle (DA-R14) : le proprietaire compare
    // « reticule seul » et « reticule + sphere » sans recharger la page.
    setSphereVisible(value) {

        sphereVisible = Boolean(value);

        if (!sphereVisible) {
            marker.visible = false;
        }

        return sphereVisible;

    },

    getSphereVisible() {
        return sphereVisible;
    },

    // DR4-09 : selection precise et apercu au survol. Les deux reglages sont
    // des preferences d'affichage, relues au chargement suivant.
    setPreciseMode(value) {
        return applyPreciseMode(value);
    },

    getPreciseMode() {
        return preciseMode;
    },

    setHoverPreview(value) {
        return applyHoverPreview(value);
    },

    getHoverPreview() {
        return hoverPreview;
    },

    getPickReport() {
        return {
            ...lastPick,
            preciseMode,
            hoverPreview
        };
    },

    getSelected() {

        if (selectedIndex === null || selectedPosition === null) {
            return null;
        }

        const visibility =
            stars.geometry.attributes.scientificVisible;

        return {
            index: selectedIndex,
            position: selectedPosition,
            data: selectedData,
            visible: !visibility ||
                visibility.getX(selectedIndex) > 0.5
        };

    }
};

}
