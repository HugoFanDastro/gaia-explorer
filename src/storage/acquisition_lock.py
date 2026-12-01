from contextlib import contextmanager
from pathlib import Path
import errno
import msvcrt

from config.settings import DATA_DIR


class AcquisitionAlreadyRunningError(RuntimeError):
    pass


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

        handle.seek(0)

        try:
            msvcrt.locking(
                handle.fileno(),
                msvcrt.LK_NBLCK,
                1
            )

        except OSError as error:

            if error.errno in (
                errno.EACCES,
                errno.EAGAIN,
                errno.EDEADLK
            ):
                raise AcquisitionAlreadyRunningError(
                    "Une autre acquisition GAIA est deja en cours."
                ) from error

            raise

        try:
            yield

        finally:
            handle.seek(0)

            msvcrt.locking(
                handle.fileno(),
                msvcrt.LK_UNLCK,
                1
            )