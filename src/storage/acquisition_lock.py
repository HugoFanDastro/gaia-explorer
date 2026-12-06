from contextlib import contextmanager
from pathlib import Path
import errno
import os

from config.settings import DATA_DIR

# Deux primitives natives, jamais importees ensemble :
# - Windows : msvcrt.locking, verrou d'octets exclusif et non bloquant ;
# - POSIX   : fcntl.flock, verrou consultatif exclusif et non bloquant.
if os.name == "nt":
    import msvcrt
else:
    import fcntl


class AcquisitionAlreadyRunningError(RuntimeError):
    pass


# Codes d'erreur signifiant « un autre detenteur est deja la ».
# EACCES vient de msvcrt et de certains systemes POSIX, EAGAIN de flock ;
# EDEADLK est conserve pour le comportement Windows historique.
LOCK_BUSY_ERRNOS = (errno.EACCES, errno.EAGAIN, errno.EDEADLK)


def _acquire(handle):

    """Pose le verrou exclusif non bloquant, ou leve."""

    handle.seek(0)

    try:

        if os.name == "nt":
            msvcrt.locking(
                handle.fileno(),
                msvcrt.LK_NBLCK,
                1
            )
        else:
            fcntl.flock(
                handle.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )

    except OSError as error:

        if error.errno in LOCK_BUSY_ERRNOS:
            raise AcquisitionAlreadyRunningError(
                "Une autre acquisition GAIA est deja en cours."
            ) from error

        raise


def _release(handle):

    """Libere le verrou detenu par ce handle, jamais celui d'un autre."""

    handle.seek(0)

    if os.name == "nt":
        msvcrt.locking(
            handle.fileno(),
            msvcrt.LK_UNLCK,
            1
        )
    else:
        fcntl.flock(
            handle.fileno(),
            fcntl.LOCK_UN
        )


@contextmanager
def acquisition_lock(lock_path=None):

    if lock_path is None:
        lock_path = DATA_DIR / "acquisition.lock"

    path = Path(lock_path)

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with path.open("a+b") as handle:

        _acquire(handle)

        try:
            yield

        finally:
            _release(handle)
