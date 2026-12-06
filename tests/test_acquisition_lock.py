import os
import subprocess
import sys
import time

import pandas as pd

from src.storage.cache import (
    cleanup_acquisition_temporary_files
)
import pytest

from src.storage.acquisition_lock import (
    acquisition_lock,
    AcquisitionAlreadyRunningError
)

import src.storage.acquisition_lock as lock_module


CHILD_CODE = """
import sys
from pathlib import Path

from src.storage.acquisition_lock import (
    acquisition_lock,
    AcquisitionAlreadyRunningError
)

try:
    with acquisition_lock(Path(sys.argv[1])):
        print("LOCK_ACQUIRED", flush=True)

except AcquisitionAlreadyRunningError:
    print("LOCK_REFUSED", flush=True)
    sys.exit(1)
"""


def run_child(path):

    return subprocess.run(
        [
            sys.executable,
            "-c",
            CHILD_CODE,
            str(path)
        ],
        capture_output=True,
        text=True,
        timeout=15
    )


def test_lock_creation(tmp_path):

    path = tmp_path / "acquisition.lock"

    with acquisition_lock(path):
        assert path.is_file()


def test_lock_reusable(tmp_path):

    path = tmp_path / "acquisition.lock"

    for _ in range(3):
        with acquisition_lock(path):
            assert path.exists()


def test_concurrent_process_refused(tmp_path):

    path = tmp_path / "acquisition.lock"

    with acquisition_lock(path):

        result = run_child(path)

        assert result.returncode == 1
        assert "LOCK_REFUSED" in result.stdout


def test_process_allowed_after_release(tmp_path):

    path = tmp_path / "acquisition.lock"

    with acquisition_lock(path):
        pass

    result = run_child(path)

    assert result.returncode == 0
    assert "LOCK_ACQUIRED" in result.stdout


def test_release_after_exception(tmp_path):

    path = tmp_path / "acquisition.lock"

    with pytest.raises(RuntimeError):

        with acquisition_lock(path):
            raise RuntimeError("Erreur simulee")

    result = run_child(path)

    assert result.returncode == 0
    assert "LOCK_ACQUIRED" in result.stdout


def test_release_after_forced_termination(tmp_path):

    path = tmp_path / "acquisition.lock"
    ready_path = tmp_path / "ready"

    code = """
import sys
import time
from pathlib import Path

from src.storage.acquisition_lock import acquisition_lock

with acquisition_lock(Path(sys.argv[1])):
    Path(sys.argv[2]).touch()
    time.sleep(120)
"""

    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            code,
            str(path),
            str(ready_path)
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    try:

        wait_for_ready(process, ready_path)

        result = run_child(path)

        assert result.returncode == 1
        assert "LOCK_REFUSED" in result.stdout

        process.kill()
        process.wait(timeout=10)

        result = run_child(path)

        assert result.returncode == 0
        assert "LOCK_ACQUIRED" in result.stdout

    finally:

        if process.poll() is None:
            process.kill()

        process.communicate(timeout=10)

def wait_for_ready(process, ready_path, timeout=30):

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:

        if process.poll() is not None:
            pytest.fail(
                "Le processus enfant s'est arrete prematurement."
            )

        if ready_path.is_file():
            return

        time.sleep(0.05)

    pytest.fail(
        "Delai maximal de demarrage depasse."
    )

def test_second_handle_in_same_process_refused(tmp_path):

    path = tmp_path / "acquisition.lock"

    with acquisition_lock(path):

        with pytest.raises(AcquisitionAlreadyRunningError):

            with acquisition_lock(path):
                pass


def test_lock_file_preserved_after_release(tmp_path):

    path = tmp_path / "acquisition.lock"

    with acquisition_lock(path):
        assert path.stat().st_size == 0

    assert path.is_file()
    assert path.read_bytes() == b""


def test_refused_attempt_leaves_lock_file_untouched(tmp_path):

    path = tmp_path / "acquisition.lock"

    path.touch()

    with acquisition_lock(path):

        result = run_child(path)

        assert result.returncode == 1
        assert "LOCK_REFUSED" in result.stdout
        assert path.is_file()
        assert path.stat().st_size == 0


def test_lock_parent_directory_created(tmp_path):

    path = tmp_path / "nested" / "deeper" / "acquisition.lock"

    with acquisition_lock(path):
        assert path.is_file()


@pytest.mark.skipif(
    os.name == "nt",
    reason="Unix seulement : verifie que msvcrt n'est pas importe."
)
def test_posix_branch_uses_fcntl_without_msvcrt():

    assert hasattr(lock_module, "fcntl")
    assert not hasattr(lock_module, "msvcrt")


def test_forced_termination_during_cache_write(tmp_path):

    raw = tmp_path / "raw"
    raw.mkdir()

    cache_dir = tmp_path / "cache"

    lock_path = tmp_path / "acquisition.lock"
    ready_path = tmp_path / "ready"

    catalogue = (
        raw / "gaia_dr3_full_sky_100pc.parquet"
    )

    original = pd.DataFrame({
        "source_id": [123, 456]
    })

    original.to_parquet(catalogue, index=False)

    previous = catalogue.read_bytes()

    code = """
import sys
import time
from pathlib import Path
import pandas as pd

from src.storage import cache
from src.storage.acquisition_lock import acquisition_lock

lock_path = Path(sys.argv[1])
catalogue = Path(sys.argv[2])
ready_path = Path(sys.argv[3])

cache.check_storage = lambda *args, **kwargs: None

def interrupted_write(self, path, **kwargs):
    Path(path).write_bytes(b"PARTIAL PARQUET")
    ready_path.touch()
    time.sleep(120)

pd.DataFrame.to_parquet = interrupted_write

with acquisition_lock(lock_path):

    cache.save_cache(
        pd.DataFrame({"source_id": [999]}),
        catalogue
    )
"""

    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            code,
            str(lock_path),
            str(catalogue),
            str(ready_path)
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    try:

        wait_for_ready(process, ready_path)

        temporary_files = list(raw.glob("*.tmp"))

        assert len(temporary_files) == 1

        assert temporary_files[0].read_bytes() == (
            b"PARTIAL PARQUET"
        )

        with pytest.raises(AcquisitionAlreadyRunningError):

            with acquisition_lock(lock_path):
                pass

        process.kill()
        process.wait(timeout=10)

        assert catalogue.read_bytes() == previous
        assert temporary_files[0].exists()

        started = time.monotonic()
        deadline = started + 5.0
        attempts = 0

        while True:

            attempts += 1

            try:

                with acquisition_lock(lock_path):

                    elapsed = time.monotonic() - started

                    print(
                        f"Verrou recupere apres {elapsed:.3f} s "
                        f"({attempts} tentative(s))"
                    )

                    removed = cleanup_acquisition_temporary_files(
                        raw,
                        cache_dir
                    )

                    assert removed == 1

                break

            except AcquisitionAlreadyRunningError:

                if time.monotonic() >= deadline:
                    pytest.fail(
                        "Verrou toujours actif 5 secondes "
                        "apres la terminaison du processus."
                    )

                time.sleep(0.05)

        assert not list(raw.glob("*.tmp"))
        assert catalogue.read_bytes() == previous

        pd.testing.assert_frame_equal(
            pd.read_parquet(catalogue),
            original
        )

    finally:

        if process.poll() is None:
            process.kill()

        process.communicate(timeout=10)
