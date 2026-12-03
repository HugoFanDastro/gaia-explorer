"""Normalisation des noms et des designations astronomiques.

Deux usages distincts, volontairement separes :

- la cle de cache des noms resolus reste `name_cache.normalize_name`
  (NFKC + casefold + espaces), pour ne pas invalider les caches existants ;
- la recherche d'alias et de designations utilise `fold_designation`, qui
  ignore en plus les accents, les apostrophes typographiques et un eventuel
  article initial (« l'etoile de Barnard » -> « etoile de barnard »).

Aucune chaine d'identifiant scientifique n'est reecrite : le repliage ne sert
qu'a comparer des libelles, jamais a construire un identifiant Gaia.
"""

import unicodedata

LEADING_ARTICLES = ("l'", "le ", "la ", "les ", "the ")


def fold_designation(value):
    """Replie un libelle pour comparaison tolerante aux accents et a la casse."""

    text = unicodedata.normalize("NFKD", str(value))

    text = "".join(
        character
        for character in text
        if not unicodedata.combining(character)
    )

    text = (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )

    return " ".join(text.casefold().split())


def fold_variants(value):
    """Variantes de repliage, avec et sans article initial.

    L'article n'est retire que pour la comparaison : « La Superba » et
    « Superba » sont essayes tous les deux, aucun libelle n'est modifie.
    """

    folded = fold_designation(value)

    variants = [folded]

    for article in LEADING_ARTICLES:

        if folded.startswith(article):

            stripped = folded[len(article):].strip()

            if stripped and stripped not in variants:
                variants.append(stripped)

            break

    return variants
