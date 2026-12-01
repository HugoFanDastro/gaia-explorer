
import re
from threading import BoundedSemaphore
from requests.adapters import HTTPAdapter
from datetime import datetime, timezone
from config.settings import GAIA_RELEASE
from astroquery.simbad import Simbad


SIMBAD_SERVERS = (
    "simbad.harvard.edu",
    "simbad.cds.unistra.fr"
)


class SimbadUnavailableError(RuntimeError):
    pass


def extract_gaia_ids(identifiers):

    gaia_ids = set()

    for identifier in identifiers:

        identifier = str(identifier).strip()

        match = re.fullmatch(
            rf"Gaia {re.escape(GAIA_RELEASE)} ([0-9]{{1,19}})",
            identifier
        )

        if match:

            source_id = match.group(1)

            if 0 < int(source_id) <= 2**63 - 1:

                gaia_ids.add(source_id)

    return sorted(gaia_ids, key=int)

class SimbadTimeoutAdapter(HTTPAdapter):

    def __init__(self, timeout=8):

        self.timeout = timeout

        super().__init__(max_retries=0)

    def send(self, request, **kwargs):

        if kwargs.get("timeout") is None:

            kwargs["timeout"] = (
                self.timeout,
                self.timeout
            )

        return super().send(request, **kwargs)

class SimbadResolver:

    def __init__(
            self,
            servers=SIMBAD_SERVERS,
            timeout=8,
            max_concurrent=2
    ):

        if (
                isinstance(timeout, bool)
                or not isinstance(timeout, (int, float))
                or not 0 < timeout < float("inf")
        ):
            raise ValueError("Timeout SIMBAD invalide.")

        if (
                type(max_concurrent) is not int
                or max_concurrent < 1
        ):
            raise ValueError(
                "Limite de concurrence SIMBAD invalide."
            )

        self.servers = tuple(servers)
        self.timeout = timeout

        self._slots = BoundedSemaphore(max_concurrent)

    def resolve(self, name):

        if not self._slots.acquire(blocking=False):
            raise SimbadUnavailableError(
                "Service SIMBAD temporairement sature."
            )

        try:

            return self._resolve(name)

        finally:

            self._slots.release()

    def _resolve(self, name):

        name = str(name).strip()

        if not name or len(name) > 120:

            raise ValueError(
                "Nom astronomique invalide."
            )

        errors = []

        for server in self.servers:

            try:

                simbad = Simbad()
                simbad.server = server
                simbad.timeout = self.timeout

                simbad._session.mount(
                    "https://",
                    SimbadTimeoutAdapter(self.timeout)
                )

                simbad._session.mount(
                    "http://",
                    SimbadTimeoutAdapter(self.timeout)
                )

                result = simbad.query_objectids(name)

                identifiers = []

                if result is not None:

                    identifiers = [
                        str(row["id"]).strip()
                        for row in result
                    ]

                gaia_ids = extract_gaia_ids(
                    identifiers
                )

                if not identifiers:

                    status = "not_found"

                elif not gaia_ids:

                    status = f"no_gaia_{GAIA_RELEASE.lower()}"

                elif len(gaia_ids) > 1:

                    status = "ambiguous"

                else:

                    status = "resolved"

                return {
                    "query": name,
                    "status": status,
                    "gaia_ids": gaia_ids,
                    "identifiers": identifiers,
                    "provider": "SIMBAD",
                    "gaia_release": GAIA_RELEASE,
                    "server": server,
                    "resolved_at": datetime.now(
                        timezone.utc
                    ).isoformat()
                }

            except Exception as error:

                errors.append(
                    f"{server}: "
                    f"{type(error).__name__}: {error}"
                )

        raise SimbadUnavailableError(
            "Tous les serveurs SIMBAD sont "
            "indisponibles : "
            + " | ".join(errors)
        )
