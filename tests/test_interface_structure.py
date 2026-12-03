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
