import unicodedata


MAX_SEARCH_LENGTH = 120

MAX_GAIA_SOURCE_ID = 2**63 - 1


def validate_search_text(value):

    if not isinstance(value, str):

        raise ValueError(
            "Requete astronomique invalide."
        )

    if len(value) > MAX_SEARCH_LENGTH:

        raise ValueError(
            "Requete astronomique trop longue."
        )

    if any(
        unicodedata.category(character) in (
            "Cc",
            "Cs",
            "Zl",
            "Zp"
        )
        for character in value
    ):

        raise ValueError(
            "Caractere de controle interdit."
        )

    value = value.strip()

    if not value:

        raise ValueError(
            "Requete astronomique vide."
        )

    return value
