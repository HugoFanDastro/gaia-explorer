from time import sleep

from config.settings import (
    MAX_CONSECUTIVE_FAILURES,
    CIRCUIT_COOLDOWN
)


class ServerUnavailableError(RuntimeError):
    pass


class CircuitBreaker:

    def __init__(
        self,
        max_failures=MAX_CONSECUTIVE_FAILURES,
        cooldown=CIRCUIT_COOLDOWN
    ):

        self.max_failures = max_failures
        self.cooldown = cooldown

        self.failures = 0
        self.state = "CLOSED"

    def before_request(self):

        if self.state == "STOPPED":

            raise ServerUnavailableError(
                "Serveur indisponible. "
                "Telechargement suspendu."
            )

        if self.state == "OPEN":

            print(
                f"Serveur potentiellement indisponible. "
                f"Pause de {self.cooldown}s...",
                flush=True
            )

            sleep(self.cooldown)

            self.state = "HALF_OPEN"

            print(
                "Verification de la disponibilite...",
                flush=True
            )

    def record_success(self):

        self.failures = 0
        self.state = "CLOSED"

    def record_failure(self):

        self.failures += 1

        if self.state == "HALF_OPEN":

            self.state = "STOPPED"

            raise ServerUnavailableError(
                "Serveur toujours indisponible. "
                "Les donnees en cache sont conservees."
            )

        if self.failures >= self.max_failures:

            self.state = "OPEN"

class RequestBudgetExceededError(RuntimeError):
    pass


class RequestBudget:

    def __init__(self, maximum):

        if (
            isinstance(maximum, bool)
            or not isinstance(maximum, int)
            or maximum <= 0
        ):
            raise ValueError(
                "Budget de requetes invalide"
            )

        self.maximum = maximum
        self.used = 0

    @property
    def remaining(self):
        return self.maximum - self.used

    def ensure_available(self):

        if self.remaining <= 0:

            raise RequestBudgetExceededError(
                f"Budget HTTP atteint : "
                f"{self.used}/{self.maximum} tentatives. "
                "Les regions validees sont conservees."
            )

    def consume(self):

        self.ensure_available()
        self.used += 1

class ResponseTooLargeError(RuntimeError):
    pass


def read_limited_response(
    response,
    maximum_bytes,
    chunk_bytes
):

    content = bytearray()

    for chunk in response.iter_content(
        chunk_size=chunk_bytes
    ):

        if not chunk:
            continue

        if len(content) + len(chunk) > maximum_bytes:

            raise ResponseTooLargeError(
                f"Reponse HTTP trop volumineuse : "
                f"limite de {maximum_bytes} octets. "
                "Les donnees validees sont conservees."
            )

        content.extend(chunk)

    return bytes(content)
