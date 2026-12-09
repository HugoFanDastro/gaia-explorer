"""Non-regression structurelle de l'interface « Atlas de nuit ».

Ces tests lisent ``web/index.html``, ``web/atlas.css``, les modules
JavaScript et ``src/api/server.py`` sans navigateur. Ils verrouillent :

- l'identite graphique (palette, typographies locales, logo) ;
- la coquille d'interface (rail, inspecteur, frise, mode immersif) ;
- la compatibilite CSP (importmap figee, aucune ressource distante) ;
- l'absence de HTML dynamique dans les controleurs ;
- les contraintes de performance (aucun effet couteux au-dessus du canvas) ;
- les quatre retours du proprietaire (DA-R01 a DA-R04) lorsque verifiables
  statiquement.
"""

import base64
import hashlib
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

WEB = RACINE / "web"

INDEX = WEB / "index.html"

CSS = WEB / "atlas.css"

SERVER = RACINE / "src" / "api" / "server.py"

MODULES = sorted(
    path for path in WEB.glob("*.js")
)

PALETTE = {
    "void": "#05070D",
    "ink": "#0B101C",
    "slate": "#121A2B",
    "line": "#223049",
    "moon": "#E8ECF4",
    "mist": "#9AA6BC",
    "ash": "#5F6B82",
    "amber": "#F2B35E",
    "cyan": "#6FD3E8",
    "violet": "#9D8CFF",
    "aurora": "#7BE0A8",
    "coral": "#FF7A66",
    "sun": "#FFD27A",
}

TOOLS = ["star", "hr", "filters", "measures", "rank", "render", "imm"]

INSPECTOR_SECTIONS = ["star", "filters", "measures", "rank", "render"]


def _html():
    return INDEX.read_text(encoding="utf-8")


def _css():
    return CSS.read_text(encoding="utf-8")


def _js():
    return "\n".join(
        path.read_text(encoding="utf-8") for path in MODULES
    )


def _rule(css, selector):
    """Corps de la premiere regle dont le selecteur est exactement demande."""

    motif = re.escape(selector) + r"\s*\{([^{}]*)\}"

    trouve = re.search(motif, css, re.DOTALL)

    assert trouve, f"regle absente : {selector}"

    return trouve.group(1)


def test_palette_du_prototype_reprise_a_l_identique():
    css = _css()

    for nom, valeur in PALETTE.items():
        assert f"--{nom}: {valeur};" in css, nom


def test_typographies_hebergees_localement():
    css = _css()

    for famille in ("Fraunces", "Inter Tight", "JetBrains Mono"):
        assert f'font-family: "{famille}";' in css, famille

    assert css.count("@font-face") >= 4

    for fichier in re.findall(
        r'url\("\./fonts/([^"]+)"\)', css
    ):
        chemin = WEB / "fonts" / fichier

        assert chemin.is_file(), fichier
        assert chemin.stat().st_size > 8000, fichier

    html = _html()

    assert "fonts.googleapis.com" not in html
    assert "fonts.gstatic.com" not in css


def test_ressources_externes_absentes():
    """La CSP n'autorise que 'self' : aucune ressource distante."""

    for contenu in (_html(), _css()):
        assert "http://" not in contenu
        assert "https://" not in contenu


def test_importmap_figee_et_hash_csp_a_jour():
    """Le hash CSP doit correspondre exactement a l'importmap servi."""

    html = _html()

    trouve = re.search(
        r'<script type="importmap">(.*?)</script>',
        html,
        re.DOTALL,
    )

    assert trouve

    empreinte = base64.b64encode(
        hashlib.sha256(
            trouve.group(1).encode("utf-8")
        ).digest()
    ).decode("ascii")

    csp = SERVER.read_text(encoding="utf-8")

    assert f"'sha256-{empreinte}'" in csp

    assert '"three": "/vendor/three/build/three.module.js"' in html


def test_rail_expose_les_sept_outils():
    html = _html()

    rail = html[html.index('id="rail"'):]

    rail = rail[:rail.index("</nav>")]

    trouves = re.findall(r'data-tool="([a-z]+)"', rail)

    assert trouves == TOOLS


def test_inspecteur_regroupe_les_cinq_outils():
    html = _html()

    debut = html.index('id="insp"')

    fin = html.index('id="annotation"')

    inspecteur = html[debut:fin]

    sections = re.findall(r'data-p="([a-z]+)"', inspecteur)

    assert len(sections) == len(INSPECTOR_SECTIONS)
    assert set(sections) == set(INSPECTOR_SECTIONS)

    assert 'id="hr-panel"' not in inspecteur


def test_frise_temporelle_complete():
    html = _html()

    for identifiant in (
        "time-slider",
        "time-play",
        "time-speed-group",
        "time-epoch",
        "time-relative",
        "time-partial",
        "time-reset",
        "time-direction",
        "dock-toggle",
        "time-ruler",
        "time-min-limit",
        "time-max-limit",
        "time-warning",
    ):
        assert f'id="{identifiant}"' in html, identifiant


def test_mode_immersif_present_et_sans_reapparition_au_pointeur():
    html = _html()
    css = _css()
    js = _js()

    assert 'id="immersive-hud"' in html
    assert 'id="imm-exit"' in html
    assert 'id="imm-autorotate"' in html

    assert "body.imm .ui" in css

    corps = _rule(css, "body.imm .ui")

    assert "opacity: 0" in corps
    assert "visibility: hidden" in corps

    # Aucun mecanisme de reapparition temporaire des panneaux.
    assert "peek" not in js
    assert "peek" not in html

    shell = (WEB / "atlas_shell.js").read_text(encoding="utf-8")

    assert "pointermove" not in shell


def test_reglages_de_rendu_et_retours_du_proprietaire():
    html = _html()

    for identifiant in (
        "auto-rotate",
        "distance-shells",
        "night-vision",
        "photometric-mode",
        "stellar-exposure",
        "magnitude-limit",
    ):
        assert f'id="{identifiant}"' in html, identifiant

    # La vision nocturne est annoncee comme un mode visuel.
    assert "ne représente pas les couleurs scientifiques" in html

    # Les reperes de distance sont annonces comme esthetiques.
    assert "Repères de distance" in html


def test_nouveaux_modules_pilotes_par_l_autopilote():
    js = (WEB / "camera_autopilot.js").read_text(encoding="utf-8")

    assert "stopAutoRotation" in js
    assert "cancelZoom" in js
    assert "prefers-reduced-motion" in js

    selection = (WEB / "selection.js").read_text(encoding="utf-8")

    assert "navigation.flyTo?.(selectedPosition)" in selection


def _sans_commentaires(source):

    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)

    return re.sub(r"^\s*//.*$", "", source, flags=re.MULTILINE)


def test_aucun_html_dynamique_dans_les_controleurs():
    for module in MODULES:
        contenu = _sans_commentaires(
            module.read_text(encoding="utf-8")
        )

        assert "innerHTML" not in contenu, module.name
        assert "outerHTML" not in contenu, module.name
        assert "insertAdjacentHTML" not in contenu, module.name
        assert "document.write" not in contenu, module.name


def test_aucun_effet_couteux_au_dessus_du_canvas():
    css = _sans_commentaires(_css())

    assert not re.search(r"backdrop-filter\s*:", css)
    assert not re.search(r"filter\s*:\s*blur", css)

    # Les transitions se limitent aux proprietes composites.
    assert "will-change: transform" in css


def test_aucune_escalade_de_z_index():
    html = _html()
    css = _css()

    valeurs = [
        int(valeur)
        for valeur in re.findall(
            r"z-index:\s*(\d+)", html + css
        )
    ]

    assert valeurs

    assert max(valeurs) <= 120


def test_noms_accessibles_des_controles_sans_texte_visible():
    html = _html()

    curseur = re.search(
        r'<input[^>]*id="time-slider"[^>]*>',
        html,
        re.DOTALL,
    )

    assert curseur is not None
    assert "aria-label=" in curseur.group(0)

    canevas = re.search(
        r'<canvas[^>]*id="hr-canvas"[^>]*>',
        html,
        re.DOTALL,
    )

    assert canevas is not None
    assert 'role="img"' in canevas.group(0)
    assert "aria-label=" in canevas.group(0)
    assert 'aria-describedby="hr-stats"' in canevas.group(0)

    assert 'aria-label="Mode immersif"' in html
    assert 'aria-label="Outils"' in html
    assert 'aria-label="Recherche stellaire"' in html


def test_description_textuelle_de_la_scene_3d():
    html = _html()

    assert 'id="scene-description"' in html
    assert "visually-hidden" in html

    js = (WEB / "explorer.js").read_text(encoding="utf-8")

    assert 'setAttribute("role", "img")' in js
    assert '"aria-label"' in js
    assert '"aria-describedby",' in js


def test_focus_visible_et_textes_reserves_aux_lecteurs_ecran():
    css = _css()

    focus = _rule(css, ":focus-visible")

    assert "outline:" in focus

    cache = _rule(css, ".visually-hidden")

    assert "position: absolute" in cache
    assert "clip-path" in cache


def test_canevas_hr_conserve_son_rapport_d_image():
    corps = _rule(_css(), "#hr-canvas")

    assert "height: auto" in corps
    assert "aspect-ratio: 640 / 440" in corps


def test_liste_blanche_des_fichiers_servis_a_jour():
    csp = SERVER.read_text(encoding="utf-8")

    for nom in (
        "atlas.css",
        "atlas_shell.js",
        "camera_autopilot.js",
        "distance_rings.js",
        "star_annotation.js",
        "fonts/fraunces-roman.woff2",
        "fonts/inter-tight.woff2",
        "fonts/jetbrains-mono.woff2",
    ):
        assert f'"{nom}"' in csp, nom


def test_favicon_reprend_le_logo_et_est_servi():
    """DA-R12 : le favicon est le trace de la marque, declare et autorise."""

    html = _html()

    assert 'rel="icon"' in html
    assert "favicon.svg" in html

    svg = (WEB / "favicon.svg").read_text(encoding="utf-8")

    # Meme arc et meme point amber que le logo de l'en-tete.
    assert "M28 16A12 5.5 0 1 1 24.49 12.11" in svg
    assert "#F2B35E" in svg
    assert 'viewBox="0 0 32 32"' in svg

    server = SERVER.read_text(encoding="utf-8")

    assert '"favicon.svg"' in server
    assert '".svg": "image/svg+xml"' in server


def test_reticule_projette_avec_la_camera_de_l_image_courante():
    """DA-R07 : plus de projection directe avec une matrice non rafraichie."""

    annotation = (WEB / "star_annotation.js").read_text(encoding="utf-8")

    assert "createScreenProjector" in annotation
    assert ".project(camera)" not in annotation

    projection = (WEB / "star_projection.js").read_text(encoding="utf-8")

    assert "camera.updateMatrixWorld()" in projection
    assert "matrixWorldInverse" in projection

    assert 'id="annotation-marker"' in _html()


def test_soleil_disque_opaque_et_halo_concentriques():
    """DA-R08 : deux billboards au meme point, corps opaque, halo additif.

    Une silhouette de sphere n'est pas centree sur la projection de son
    centre : elle se decalait donc du halo en peripherie d'ecran. Deux
    billboards au meme point partagent le meme centre a toute distance.
    """

    explorer = (WEB / "explorer.js").read_text(encoding="utf-8")

    assert "SphereGeometry" not in explorer
    assert explorer.count("THREE.Sprite(") == 2
    assert explorer.count("sunCore.position.set(0, 0, 0)") == 1
    assert explorer.count("sunHalo.position.set(0, 0, 0)") == 1

    assert "createSunCoreTexture" in explorer
    assert "createSunHaloTexture" in explorer

    # Le corps doit masquer les etoiles : test alpha, ecriture de profondeur
    # et melange normal ; le halo reste additif et transparent.
    assert "alphaTest" in explorer
    assert "blending: THREE.NormalBlending" in explorer
    assert "blending: THREE.AdditiveBlending" in explorer

    # Il s'efface a l'approche au lieu de remplir l'ecran d'un aplat opaque.
    assert "sunLayers" in explorer


def test_soleil_rayons_illustratifs_et_borne_en_pixels():
    """DA-R08 : les rayons solaires sont illustratifs et documentes."""

    scale = (WEB / "scene_scale.js").read_text(encoding="utf-8")

    assert "SUN_CORE_RADIUS_PC" in scale
    assert "SUN_HALO_RADIUS_PC" in scale

    for valeur in ("coreOpacity", "haloOpacity"):
        assert valeur in scale, valeur


def test_duree_de_voyage_garde_une_taille_stable():
    """DA-R10 : libelle, valeur tabulaire et ligne explicative separees."""

    html = _html()

    assert 'id="travel-years"' in html
    assert 'id="travel-days"' in html
    assert 'class="big" id="distance-travel-result"' not in html

    corps = _rule(_css(), ".calc-v")

    assert "tabular-nums" in corps
    assert "vw" not in corps
    assert "vh" not in corps
    assert "overflow-wrap: anywhere" in corps


def test_designations_et_suggestions_presentes():
    """DA-R05 / DA-R09 : section de designations et suggestions explicites."""

    html = _html()

    assert 'id="designation-list"' in html
    assert 'id="designation-status"' in html
    assert 'id="designation-more"' in html
    assert 'id="designation-meta"' in html
    assert 'id="search-suggestions"' in html

    js = (WEB / "designations.js").read_text(encoding="utf-8")

    assert "innerHTML" not in js
    assert "textContent" in js
    assert "createDesignationLoader" in js

    loader = (WEB / "designations_loader.js").read_text(encoding="utf-8")

    assert "stale" in loader

    server = SERVER.read_text(encoding="utf-8")

    assert '"/api/source/{index}/designations"' in server

    for module in ("designations.js", "designations_loader.js"):
        assert f'"{module}"' in server


def test_profils_de_rendu_et_de_typographie():
    """DA-R06 / DA-R16 : quatre variantes selectionnables, un seul nuage."""

    html = _html()

    css = _css()

    assert 'id="stellar-profile"' in html
    assert 'data-profile="0"' in html
    assert 'data-profile="1"' in html
    assert 'data-profile="2"' in html
    assert 'data-profile="3"' in html

    # La reference historique reste le choix par defaut : aucun nouveau
    # rendu n'est impose avant validation (DA-R16).
    assert 'data-profile="0" title="Rendu actuel' in html
    assert "Référence" in html

    assert 'id="type-profile"' in html
    assert 'data-type-profile="c"' in html

    shader = (WEB / "stellar_material.js").read_text(encoding="utf-8")

    # Un seul shader, parametre : ni geometrie par variante, ni branche
    # dupliquee par profil dans le code JavaScript.
    assert "SphereGeometry" not in shader
    assert "stellarProfileUniforms" in shader

    for uniforme in ("uSizeGamma", "uHaloShape", "uSpikeWeight"):
        assert uniforme in shader, uniforme

    shell = (WEB / "atlas_shell.js").read_text(encoding="utf-8")

    assert "applyStellarProfileToMaterial" in shell
    assert "applyStellarProfile" in shell
    assert "applyTypeProfile" in shell

    # Le fond du ciel fait partie de la composition : il suit la variante.
    assert 'root.dataset.render' in shell
    assert 'html[data-render="3"]' in css

    profils = (WEB / "stellar_profiles.js").read_text(encoding="utf-8")

    for uniforme in (
        "uResponseSlope",
        "uSizeGamma",
        "uHaloFalloff",
        "uSpikeWeight",
        "uHaloWarmth"
    ):
        assert uniforme in profils, uniforme

    for family in (
        "Inter",
        "Space Grotesk",
        "IBM Plex Sans",
        "IBM Plex Mono"
    ):
        assert f'font-family: "{family}"' in css, family

    for profile in ("a", "b", "c"):
        assert f'html[data-type="{profile}"]' in css, profile


def test_reticule_ambre_fin_et_sphere_optionnelle():
    """DA11 : croix ambre discontinue, et comparaison reticule seul / + sphere."""

    css = _css()

    reticle = _rule(css, ".reticle")

    # Quatre branches de 1 px, rayons 8 px (centre degage) a 15 px.
    assert "width: 30px" in reticle
    assert "height: 30px" in reticle
    assert "left: -15px" in reticle
    assert "background-size: 30px 1px, 1px 30px" in reticle
    assert "background-position: center" in reticle

    for axe in ("90deg", "180deg"):
        assert (
            f"linear-gradient({axe}, var(--amber) 0 7px,"
            " transparent 7px 23px, var(--amber) 23px 100%)"
        ) in reticle, axe

    # Plus de cercle, de bordure, de fond, de remplissage ni de halo.
    assert "border" not in reticle
    assert "border-radius" not in reticle
    assert "box-shadow" not in reticle
    assert "clip-path" not in reticle

    # Le trait de liaison et son inversion pres de l'ecran sont preserves.
    amorce = _rule(css, ".reticle::before")

    assert "left: 30px" in amorce
    assert "width: 7px" in amorce
    assert "height: 1px" in amorce
    assert "margin-top: -0.5px" in amorce
    assert "opacity: 0.35" in amorce
    assert "right: 30px" in _rule(
        css, '#annotation[data-flip="1"] .reticle::before'
    )

    html = _html()

    assert 'id="selection-sphere"' in html

    selection = (WEB / "selection.js").read_text(encoding="utf-8")

    assert "setSphereVisible" in selection
    assert "screenedRadius" in selection
    assert "worldUnitsPerCssPixel" in selection

    # Plus de rayon monde proportionnel a la distance : la sphere garde une
    # taille apparente bornee et ne masque plus le reticule.
    assert "distance * 0.012" not in selection
    assert "SphereGeometry(1, 10, 7)" in selection

    shell = (WEB / "atlas_shell.js").read_text(encoding="utf-8")

    # DA10 : la cle et sa validation vivent dans le magasin commun ; la coque
    # ne fait plus que lire et ecrire la preference nommee.
    assert 'readPreference("selectionSphere")' in shell
    assert 'writePreference("selectionSphere", enabled)' in shell
    assert "setSphereVisible" in shell

    preferences = (WEB / "graphics_preferences.js").read_text(encoding="utf-8")

    assert "gaia.selection-sphere" in preferences


def test_pointe_du_vecteur_dimensionnee_en_pixels():
    """DA-R15 : la pointe ne peut plus devenir un polygone geant."""

    trajectories = (WEB / "trajectories.js").read_text(encoding="utf-8")

    assert "arrowHead" in trajectories
    assert "worldUnitsPerCssPixel" in trajectories

    # Les anciennes bornes, exprimees en unites monde depuis la distance
    # camera, sont la cause du defaut : elles ne doivent plus exister.
    assert "arrowDistance * 0.025" not in trajectories
    assert "arrowDistance * 0.020" not in trajectories

    scale = (WEB / "scene_scale.js").read_text(encoding="utf-8")

    # DA09 : cible de 10 px CSS (7 px etaient trop petits), plafond inchange.
    assert "ARROW_HEAD_PIXELS = 10" in scale
    assert "ARROW_HEAD_MAX_SHARE = 0.42" in scale
    assert "ARROW_HEAD_WIDTH_RATIO = 0.5" in scale


def test_inspecteur_affiche_l_origine_astrometrique():
    """L'origine est une metadonnee independante, jamais une garantie."""

    selection = (WEB / "selection.js").read_text(encoding="utf-8")

    assert "Origine astrométrique" in selection

    # La ligne n'apparait que si la release publie l'origine : DR3 n'a pas le
    # bloc, et l'inspecteur garde alors exactement sa forme precedente.
    assert "data.astrometry && data.astrometry.origin" in selection

    # Elle affiche le libelle et la definition, pas une note de qualite.
    assert "data.astrometry.label" in selection
    assert "data.astrometry.definition" in selection


def test_liste_blanche_des_fichiers_servis_couvre_tout_le_dossier_web():
    """Un module ajoute sans entree dans EXPLORER_FILES renvoie 404.

    Le defaut est silencieux cote serveur et fatal cote navigateur : le test
    compare donc la liste blanche au contenu reel de `web/`.
    """

    from src.api.server import EXPLORER_FILES

    ignores = {"tests", "node_modules"}

    servis = {
        chemin.relative_to(WEB).as_posix()
        for chemin in WEB.rglob("*")
        if chemin.is_file()
        and not ignores & set(chemin.relative_to(WEB).parts)
        and chemin.suffix in {".js", ".html", ".css", ".svg", ".woff2"}
    }

    assert servis - EXPLORER_FILES == set()
    assert EXPLORER_FILES - servis == set()
