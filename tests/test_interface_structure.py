"""Non-regression structurelle de l'interface statique.

Ces tests lisent ``web/index.html`` et ``web/explorer.js`` sans navigateur.
Ils verrouillent les choix de la mission G08-B :

- les panneaux colles appartiennent a deux colonnes en flux, jamais a des
  elements positionnes independamment les uns des autres ;
- aucune valeur de z-index n'a ete ajoutee pour masquer un chevauchement ;
- le diagramme HR est borne entre les colonnes et au-dessus du controle
  temporel ;
- les controles sans texte visible portent un nom accessible.
"""

import re
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

INDEX = RACINE / "web" / "index.html"
EXPLORER_JS = RACINE / "web" / "explorer.js"

PANNEAUX_GAUCHE = [
    "info",
    "hr-open",
    "scientific-panel",
    "distance-open",
    "rankings-open",
    "rankings-panel",
    "navigation-panel",
]

PANNEAUX_DROITE = [
    "source-panel",
    "distance-panel",
    "photometric-panel",
]


def _html():
    return INDEX.read_text(encoding="utf-8")


def _blocs(css):
    """Retourne les couples (selecteur normalise, corps) des regles CSS."""

    feuilles = "\n".join(
        re.findall(r"<style[^>]*>(.*?)</style>", css, re.DOTALL)
    )

    sans_commentaires = re.sub(r"/\*.*?\*/", "", feuilles, flags=re.DOTALL)

    resultat = []

    for selecteur, corps in re.findall(r"([^{}]+)\{([^{}]*)\}", sans_commentaires):
        normalise = " ".join(selecteur.split())

        resultat.append((normalise, corps))

    return resultat


def _regle(css, selecteur):
    """Retourne le corps de la derniere regle dont le selecteur est exactement
    celui demande.

    Plusieurs blocs de style se succedent dans la page : c'est la derniere
    declaration qui s'applique, donc la seule qui compte ici.
    """

    corps = [
        contenu
        for nom, contenu in _blocs(css)
        if nom == selecteur
    ]

    assert corps, f"regle absente : {selecteur}"

    return corps[-1]


def test_les_panneaux_colles_appartiennent_aux_deux_colonnes():

    html = _html()

    debut_gauche = html.index('id="hud-left"')
    debut_droite = html.index('id="hud-right"')

    assert debut_gauche < debut_droite

    for identifiant in PANNEAUX_GAUCHE:
        position = html.index(f'id="{identifiant}"')

        assert debut_gauche < position < debut_droite, identifiant

    for identifiant in PANNEAUX_DROITE:
        position = html.index(f'id="{identifiant}"')

        assert position > debut_droite, identifiant


def test_les_colonnes_sont_en_flux_et_non_en_position_fixe():

    html = _html()

    colonne = _regle(html, ".hud-dock")

    assert "display: flex" in colonne
    assert "flex-direction: column" in colonne

    gauche = _regle(html, "#hud-left")

    assert "width: 350px" in gauche
    assert "overflow-y: auto" in gauche


def test_la_regle_de_dock_neutralise_les_positions_heritees():

    html = _html()

    corps = _regle(html, "#hud-left > *, #hud-right > *")

    assert "position: static" in corps
    assert "top: auto" in corps
    assert "left: auto" in corps
    assert "transform: none" in corps


def test_aucune_escalade_de_z_index():

    html = _html()

    valeurs = [
        int(valeur)
        for valeur in re.findall(r"z-index:\s*(\d+)", html)
    ]

    assert valeurs, "aucun z-index trouve"

    # 120 etait le maximum avant la mission G08-B : la correction de
    # disposition ne doit pas dependre d'une pile d'empilement plus haute.
    assert max(valeurs) <= 120


def test_le_diagramme_hr_reste_borne_entre_les_colonnes():

    html = _html()

    corps = _regle(html, "#hr-panel")

    assert "top: 150px" in corps
    assert "bottom: 76px" in corps
    assert "width: min(" in corps

    assert "--time-dock-height" in html

    reserve = _regle(html, ":root")

    assert "time-dock-height" in reserve

    replie = _regle(html, "body:has(#time-panel[open]) #hr-panel")

    assert "bottom: var(--time-dock-height)" in replie


def test_le_canevas_hr_conserve_son_rapport_d_image():

    html = _html()

    corps = _regle(html, "#hr-canvas")

    assert "height: auto" in corps
    assert "1.4545" in corps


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


def test_description_textuelle_de_la_scene_3d():

    html = _html()

    assert 'id="scene-description"' in html
    assert "visually-hidden" in html

    js = EXPLORER_JS.read_text(encoding="utf-8")

    assert 'setAttribute("role", "img")' in js
    assert '"aria-label"' in js
    assert '"aria-describedby",' in js


def test_focus_visible_et_textes_reserves_aux_lecteurs_ecran():

    html = _html()

    focus = _regle(html, ":focus-visible")

    assert "outline:" in focus

    cache = _regle(html, ".visually-hidden")

    assert "position: absolute" in cache
    assert "clip-path" in cache
