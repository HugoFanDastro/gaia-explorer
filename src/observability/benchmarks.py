"""Magasin de benchmarks reutilisable (OBS01).

Chaque mesure enregistree porte son protocole et son environnement : une valeur
sans methode n'est pas une mesure. Le fichier vit hors du depot, dans
``<DATA_DIR>/benchmarks/<kind>.jsonl``.

Distinctions imposees
---------------------
- ``fps_raf`` : cadence des callbacks ``requestAnimationFrame``. Ce n'est pas
  un debit d'images presentees : un onglet en arriere-plan la suspend, et le
  navigateur peut coalescer.
- ``fps_presented`` : images effectivement presentees, quand l'API de mesure le
  permet (par exemple ``requestVideoFrameCallback`` ou une trace GPU).
- ``gpu_time`` : temps GPU mesure par requete de compteur (``EXT_disjoint_timer_query``
  ou trace DevTools), jamais deduit d'un intervalle entre images.

Une mesure dont la methode n'est pas declaree est refusee : c'est le seul
moyen d'empecher qu'un chiffre change de sens en changeant d'etiquette.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from hashlib import sha256
from importlib import metadata
from pathlib import Path

from config.settings import DATA_DIR

BENCHMARK_VERSION = 1

METHODS = {
    "fps_raf": "cadence des callbacks requestAnimationFrame",
    "fps_presented": "images effectivement presentees",
    "gpu_time": "temps GPU par requete de compteur",
    "wall_clock": "horloge murale (perf_counter)",
    "monotonic": "horloge monotone (perf_counter)",
    "cpu_time": "temps CPU du processus",
    "peak_memory": "memoire residente maximale",
    "bytes": "octets mesures sur le fichier ou le flux",
    "count": "comptage exact",
}


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def package_version(name):
    try:
        return metadata.version(name)
    except Exception:
        return None


def git_commit():
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            timeout=5,
            check=False
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except Exception:
        return None


def memory_bytes():
    """RAM totale, sans dependance supplementaire."""

    try:

        if os.name == "nt":

            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong),
                    ("memory_load", ctypes.c_ulong),
                    ("total_phys", ctypes.c_ulonglong),
                    ("avail_phys", ctypes.c_ulonglong),
                    ("total_page_file", ctypes.c_ulonglong),
                    ("avail_page_file", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong),
                    ("avail_virtual", ctypes.c_ulonglong),
                    ("avail_extended_virtual", ctypes.c_ulonglong)
                ]

            status = MemoryStatus()
            status.length = ctypes.sizeof(MemoryStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return int(status.total_phys)

        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")

    except Exception:
        return None


def machine_profile() -> dict:
    """Machine et versions logicielles, identifiant d'hote hache."""

    cpu = (
        os.environ.get("PROCESSOR_IDENTIFIER")
        or platform.processor()
        or platform.machine()
    )

    return {
        "machine_id": sha256(platform.node().encode("utf-8")).hexdigest()[:12],
        "os": platform.platform(),
        "cpu": cpu,
        "cpu_count": os.cpu_count(),
        "ram_bytes": memory_bytes(),
        "python": sys.version.split()[0],
        "pandas": package_version("pandas"),
        "numpy": package_version("numpy"),
        "pyarrow": package_version("pyarrow"),
        "astropy": package_version("astropy"),
        "git_commit": git_commit()
    }


def validate_measurements(measurements: dict) -> dict:
    """Chaque mesure doit porter une unite et une methode connue."""

    if not isinstance(measurements, dict) or not measurements:
        raise ValueError("Mesure vide : rien a enregistrer")

    cleaned = {}

    for name, payload in measurements.items():

        if not isinstance(payload, dict):
            raise ValueError(f"Mesure '{name}' : objet attendu")

        for field in ("value", "unit", "method"):
            if field not in payload:
                raise ValueError(f"Mesure '{name}' : champ '{field}' manquant")

        if payload["method"] not in METHODS:
            raise ValueError(
                f"Mesure '{name}' : methode inconnue '{payload['method']}'"
            )

        value = payload["value"]

        if value is not None and not isinstance(value, (int, float)):
            raise ValueError(f"Mesure '{name}' : valeur numerique attendue")

        cleaned[name] = {
            "value": value,
            "unit": payload["unit"],
            "method": payload["method"]
        }

        for extra in ("note", "valid", "samples"):
            if extra in payload:
                cleaned[name][extra] = payload[extra]

    return cleaned


def benchmark_path(kind, data_dir=None) -> Path:
    return Path(data_dir or DATA_DIR) / "benchmarks" / f"{kind}.jsonl"


def record_benchmark(
    kind,
    measurements,
    protocol=None,
    dataset=None,
    notes=None,
    environment_extra=None,
    data_dir=None
) -> Path:
    """Ajoute une mesure au magasin, sans jamais reecrire l'existant."""

    record = {
        "v": BENCHMARK_VERSION,
        "kind": str(kind),
        "recorded_utc": utc_now(),
        "environment": machine_profile(),
        "protocol": protocol or {
            "name": None,
            "description": None,
            "warmup": None,
            "repetitions": None
        },
        "dataset": dataset,
        "measurements": validate_measurements(measurements),
        "notes": notes
    }

    if environment_extra:
        record["environment"].update(environment_extra)

    path = benchmark_path(kind, data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())

    return path


def read_benchmarks(kind=None, data_dir=None) -> list:
    root = Path(data_dir or DATA_DIR) / "benchmarks"

    if not root.is_dir():
        return []

    paths = [root / f"{kind}.jsonl"] if kind else sorted(root.glob("*.jsonl"))
    records = []

    for path in paths:

        if not path.is_file():
            continue

        with path.open("r", encoding="utf-8") as handle:

            for line in handle:

                line = line.strip()

                if not line:
                    continue

                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    return records
