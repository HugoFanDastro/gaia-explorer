from io import BytesIO

from astropy.io.votable import parse


class TAPResponseError(RuntimeError):
    pass

class TAPQueryError(TAPResponseError):
    pass


class TAPProtocolError(TAPResponseError):
    pass

class RegionOverflowError(RuntimeError):
    pass


def parse_tap_response(content):

    try:

        document = parse(BytesIO(content))

    except Exception as error:

        raise TAPProtocolError(
            "Reponse VOTable illisible ou invalide"
        ) from error

    resources = [
        resource
        for resource in document.resources
        if resource.type == "results"
    ]

    if len(resources) != 1:
        raise TAPProtocolError(
            "Ressource TAP results absente ou ambigue"
        )

    resource = resources[0]

    statuses = [
        info
        for info in resource.infos
        if info.name == "QUERY_STATUS"
    ]

    for table in resource.tables:

        statuses.extend(
            info
            for info in table.infos
            if info.name == "QUERY_STATUS"
        )

    if not statuses:

        raise TAPProtocolError(
            "Statut QUERY_STATUS absent"
        )

    values = [
        str(info.value).strip().upper()
        for info in statuses
    ]

    for info, value in zip(statuses, values):

        if value == "ERROR":
            raise TAPQueryError(
                f"Erreur TAP : {info.content}"
            )

        if value not in ("OK", "OVERFLOW"):

            raise TAPProtocolError(
                f"Statut TAP inconnu : {value}"
            )

    if "OVERFLOW" in values:

        raise RegionOverflowError(
            "Resultat TAP tronque"
        )

    if "OK" not in values:

        raise TAPProtocolError(
            "Succes TAP non confirme"
        )

    if len(resource.tables) != 1:

        raise TAPProtocolError(
            "Table de resultats absente ou ambigue"
        )

    table = resource.tables[0].to_table()

    stars = table.to_pandas()

    if stars.empty and "source_id" in stars.columns:

        if table["source_id"].dtype.kind not in ("i", "u"):
            raise TAPProtocolError(
                "Type VOTable source_id invalide"
            )

        stars["source_id"] = (
            stars["source_id"].astype("int64")
        )

    return stars
