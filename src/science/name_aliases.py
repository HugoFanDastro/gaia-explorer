"""Alias de noms d'etoiles, verifies un par un.

SIMBAD ne resout que les identifiants qu'il connait : les noms francais usuels
(« Proxima du Centaure »), certaines formes composees (« Alpha Centauri C ») et
les variantes sans accent ne sont pas tous reconnus. Cette table associe donc
un libelle replie a un nom que SIMBAD resout, sans jamais deviner.

Regles tenues ici :

- chaque entree est ecrite a la main, avec sa justification ;
- aucune correspondance par ressemblance, par distance ou par langue n'est
  fabriquee a l'execution ;
- l'alias ne remplace jamais l'identifiant Gaia renvoye par SIMBAD : il sert
  seulement a trouver un nom a interroger ;
- une entree peut etre retiree sans casser le cache existant.

Les noms scientifiques exacts ne sont pas listes : « Betelgeuse » ou
« Bételgeuse » se rejoignent par le repliage des accents.
"""

from src.science.name_normalization import fold_designation


#: libelle replie -> (nom interrogeable, justification)
NAME_ALIASES = {

    # Systeme d'Alpha du Centaure.
    "proxima du centaure":
        ("Proxima Centauri", "Nom français usuel de Proxima Centauri."),
    "proxima du centaur":
        ("Proxima Centauri", "Variante écourtée du nom français usuel."),
    "alpha du centaure":
        ("Alpha Centauri", "Nom français du système Alpha Centauri."),
    "alpha centauri c":
        ("Proxima Centauri", "Troisième composante, désignée Proxima Centauri."),
    "alpha cen c":
        ("Proxima Centauri", "Forme abrégée de Alpha Centauri C."),

    # Etoiles de l'environnement solaire.
    "etoile de barnard":
        ("Barnard's Star", "Nom français usuel de l'étoile de Barnard."),
    "etoile de van maanen":
        ("van Maanen's Star", "Nom français de la naine blanche de van Maanen."),
    "etoile de kapteyn":
        ("Kapteyn's Star", "Nom français de l'étoile de Kapteyn."),
    "etoile de teegarden":
        ("Teegarden's Star", "Nom français de l'étoile de Teegarden."),
    "etoile de luyten":
        ("Luyten's Star", "Nom français de l'étoile de Luyten."),

    # Noms traditionnels courants en francais.
    "etoile polaire":
        ("Polaris", "Nom français usuel de l'étoile polaire."),
}


ALIASES = {
    fold_designation(label): value
    for label, value in NAME_ALIASES.items()
}


def resolve_alias(text):
    """Retourne (nom interrogeable, justification) ou None."""

    folded = fold_designation(text)

    if not folded:
        return None

    return ALIASES.get(folded)
