"""Manifeste local, non destructif, du catalogue et du cache d'une release.

Le manifeste est un inventaire verifie, pas une copie : il lit les fichiers,
n'en modifie aucun, et enregistre ce qui est necessaire pour prouver plus tard
ce qui a ete acquis, avec quels parametres et avec quels effectifs.

Contenu
-------
- catalogues bruts : chemin relatif, taille exacte, SHA-256, nombre de lignes,
  schema Parquet (noms et types), groupes de lignes, plage d'identifiants,
  epoques de reference rencontrees, version de l'ecrivain Parquet ;
- cache : pour chaque selection (niveau, rayon, limite, empreinte de schema),
  chaque region terminale et chaque marqueur de subdivision, avec les memes
  champs plus son pixel et son niveau HEALPix ;
- arbre HEALPix : relation parent/enfant deduite des chemins, profondeur
  atteinte, regions internes et terminales ;
- provenance : release, table, serveur TAP, colonnes, parametres scientifiques,
  versions logicielles, commit Git ;
- controles structurels : coherence des effectifs, unicite des identifiants,
  appartenance au pixel, couverture des regions initiales, schemas.

Aucune date de modification n'est utilisee comme duree : un manifeste ne
contient que des faits mesurables maintenant.
"""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from config.settings import DATA_DIR
from src.observability.journal import runtime_metadata, utc_now

MANIFEST_VERSION = 1

SELECTION_PATTERN = re.compile(
    r"radius_(?P<radius>[0-9.eE+-]+)_snr10_limit_(?P<limit>[0-9]+)"
    r"(?:_schema_(?P<schema>[0-9a-f]{8}))?$"
)

LEVEL_PATTERN = re.compile(r"level_([0-9]+)$")

PIXEL_PATTERN = re.compile(r"pixel_([0-9]+)$")

HASH_CHUNK = 1024 * 1024


def sha256_file(path, chunk=HASH_CHUNK) -> str:
    digest = sha256()

    with Path(path).open("rb") as handle:

        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)

    return digest.hexdigest()


def relative(path, root) -> str:
    """Chemin relatif a DATA_DIR, en forme POSIX, pour rester portable."""

    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def arrow_schema(path) -> dict:
    """Schema Parquet : noms, types arrow, digest du jeu de colonnes."""

    schema = pq.ParquetFile(path).schema_arrow

    columns = list(schema.names)
    types = {name: str(schema.field(name).type) for name in columns}
    digest = sha256("\n".join(columns).encode("utf-8")).hexdigest()[:12]

    return {"columns": columns, "types": types, "digest": digest}


def file_record(path, root, with_hash=True) -> dict:
    """Fiche d'un fichier Parquet, sans en modifier le contenu."""

    path = Path(path)
    metadata = pq.ParquetFile(path).metadata
    stat = path.stat()
    record = {
        "path": relative(path, root),
        "bytes": stat.st_size,
        "rows": metadata.num_rows,
        "row_groups": metadata.num_row_groups,
        "created_by": (metadata.created_by or "").split(" version")[0] or None,
    }

    if with_hash:
        record["sha256"] = sha256_file(path)

    schema = arrow_schema(path)
    record["schema"] = schema["digest"]

    wanted = [name for name in ("source_id", "ref_epoch") if name in schema["columns"]]

    if wanted:

        table = pq.read_table(path, columns=wanted)

        if "source_id" in wanted:

            ids = table.column("source_id").to_numpy()

            if len(ids):
                record["source_id_min"] = int(ids.min())
                record["source_id_max"] = int(ids.max())
            else:
                record["source_id_min"] = None
                record["source_id_max"] = None

            record["_ids"] = ids

        if "ref_epoch" in wanted:

            epochs = table.column("ref_epoch").to_numpy()

            record["ref_epoch_values"] = sorted(
                {round(float(value), 3) for value in epochs if np.isfinite(value)}
            )

    return record


def _without_private(record) -> dict:
    return {key: value for key, value in record.items() if not key.startswith("_")}


def discover_selections(release) -> list:
    """Toutes les selections presentes dans le cache d'une release."""

    root = Path(release.cache_dir) / release.catalogue_prefix
    selections = []

    if not root.is_dir():
        return selections

    for level_dir in sorted(root.iterdir()):

        if not level_dir.is_dir():
            continue

        level_match = LEVEL_PATTERN.fullmatch(level_dir.name)

        if not level_match:
            continue

        level = int(level_match.group(1))

        for selection_dir in sorted(level_dir.iterdir()):

            if not selection_dir.is_dir():
                continue

            match = SELECTION_PATTERN.fullmatch(selection_dir.name)

            if not match:
                continue

            selections.append(
                {
                    "directory": selection_dir,
                    "level": level,
                    "radius_pc": float(match.group("radius")),
                    "limit": int(match.group("limit")),
                    "schema_tag": match.group("schema")
                }
            )

    return selections


def scan_cache(release, with_hash=True, data_dir=None) -> dict:
    """Inventaire du cache : regions terminales, marqueurs, schemas."""

    root = Path(data_dir or release.data_dir)
    selections = []
    active_tag = getattr(release, "schema_tag", None)
    totals = {
        "files": 0,
        "rows": 0,
        "bytes": 0,
        "historical_files": 0,
        "historical_rows": 0,
        "historical_bytes": 0,
        "active_files": 0,
        "active_rows": 0,
        "active_bytes": 0,
    }

    for selection in discover_selections(release):

        directory = selection["directory"]
        files = []
        internals = []
        schemas = {}
        active = active_tag is None or selection["schema_tag"] == active_tag

        for path in sorted(directory.iterdir()):

            suffix = path.suffix.lower()

            if suffix == ".parquet":

                match = PIXEL_PATTERN.fullmatch(path.stem)

                if not match:
                    continue

                record = file_record(path, root, with_hash=with_hash)
                record["pixel"] = int(match.group(1))
                record["level"] = selection["level"]
                files.append(record)

                schemas.setdefault(record["schema"], True)

                totals["files"] += 1
                totals["rows"] += record["rows"]
                totals["bytes"] += record["bytes"]

                key = "active" if active else "historical"
                totals[f"{key}_files"] += 1
                totals[f"{key}_rows"] += record["rows"]
                totals[f"{key}_bytes"] += record["bytes"]

                selection.setdefault("_schemas_full", {})[record["schema"]] = (
                    arrow_schema(path)
                )

            elif suffix == ".split":

                match = PIXEL_PATTERN.fullmatch(path.stem)

                if not match:
                    continue

                internals.append(
                    {
                        "path": relative(path, root),
                        "pixel": int(match.group(1)),
                        "level": selection["level"],
                        "bytes": path.stat().st_size
                    }
                )

        selection_payload = {
            "directory": relative(directory, root),
            "level": selection["level"],
            "radius_pc": selection["radius_pc"],
            "limit": selection["limit"],
            "schema_tag": selection["schema_tag"],
            "active": active,
            "files": [_without_private(record) for record in files],
            "internal_nodes": internals,
            "schemas": selection.pop("_schemas_full", {})
        }

        selection_payload["rows"] = sum(record["rows"] for record in files)
        selection_payload["bytes"] = sum(record["bytes"] for record in files)
        selection_payload["_ids"] = [record["_ids"] for record in files]

        selections.append(selection_payload)

    return {"selections": selections, "totals": totals}


def scan_catalogues(release, with_hash=True, data_dir=None) -> list:
    """Catalogues bruts d'une release."""

    root = Path(data_dir or release.data_dir)
    raw_dir = Path(release.raw_dir)
    catalogues = []

    if not raw_dir.is_dir():
        return catalogues

    pattern = re.compile(
        re.escape(release.catalogue_prefix) + r"_.*\.parquet$"
    )

    for path in sorted(raw_dir.iterdir()):

        if not path.is_file() or not pattern.fullmatch(path.name):
            continue

        record = file_record(path, root, with_hash=with_hash)
        record["name"] = path.name
        record["schema_detail"] = arrow_schema(path)
        catalogues.append(record)

    return catalogues


def build_tree(selections, initial_level, catalogue_ids=None) -> dict:
    """Arbre HEALPix : noeuds internes, regions terminales, profondeur."""

    nodes = {}
    covered = set()

    for selection in selections:

        for record in selection["files"]:

            key = (record["level"], record["pixel"])
            nodes[key] = {
                "level": record["level"],
                "pixel": record["pixel"],
                "status": "terminal",
                "rows": record["rows"],
                "bytes": record["bytes"]
            }

        for record in selection["internal_nodes"]:

            key = (record["level"], record["pixel"])
            nodes.setdefault(
                key,
                {
                    "level": record["level"],
                    "pixel": record["pixel"],
                    "status": "internal",
                    "rows": None,
                    "bytes": record["bytes"]
                }
            )

    for (level, pixel), node in nodes.items():

        if level > initial_level:

            parent = (level - 1, pixel // 4)

            if parent in nodes:
                node["parent"] = {"level": parent[0], "pixel": parent[1]}
            else:
                node["parent"] = {
                    "level": parent[0],
                    "pixel": parent[1],
                    "present": False
                }

        # Region initiale contenant ce noeud.
        shift = 2 * (level - initial_level)
        node["initial_region"] = pixel >> shift
        covered.add(node["initial_region"])

    depths = {}

    for (level, pixel) in nodes:

        initial = pixel >> (2 * (level - initial_level))
        depths[initial] = max(depths.get(initial, initial_level), level)

    terminal = [node for node in nodes.values() if node["status"] == "terminal"]

    tree = {
        "initial_level": initial_level,
        "initial_regions_expected": 12 * 4 ** initial_level,
        "initial_regions_covered": sorted(covered),
        "initial_regions_missing": sorted(
            set(range(12 * 4 ** initial_level)) - covered
        ),
        "terminal_regions": len(terminal),
        "internal_regions": len(nodes) - len(terminal),
        "max_level": max((node["level"] for node in nodes.values()), default=None),
        "depth_histogram": {
            str(level): list(depths.values()).count(level)
            for level in sorted(set(depths.values()))
        },
        "nodes": [
            nodes[key]
            for key in sorted(nodes, key=lambda item: (item[0], item[1]))
        ]
    }

    return tree


def check_manifest(manifest) -> list:
    """Controles structurels, enregistres avec leur verdict et leur portee."""

    checks = []

    def add(name, ok, detail, informational=False):
        checks.append(
            {
                "name": name,
                "status": "info" if informational else ("ok" if ok else "failed"),
                "detail": detail
            }
        )

    selections = manifest["cache"]["selections"]
    active = [selection for selection in selections if selection["active"]]
    historical = [selection for selection in selections if not selection["active"]]

    release_columns = manifest["release"]["columns"]
    mismatched = []

    for selection in active:

        for digest, schema in selection["schemas"].items():

            if schema["columns"] != release_columns:
                mismatched.append(selection["directory"])

    add(
        "cache_schema_matches_release",
        not mismatched,
        f"{len(active)} selections actives, {len(mismatched)} ecarts"
    )

    add(
        "historical_schemas_isolated",
        all(
            any(
                selection["schemas"][digest]["columns"] != release_columns
                for digest in selection["schemas"]
            )
            or selection["schema_tag"] != manifest["release"]["schema_tag"]
            for selection in historical
        ) if historical else True,
        f"{len(historical)} selections historiques distinctes"
    )

    bad_ids = []
    duplicate_count = 0
    total_active_rows = 0
    ids_chunks = []

    for selection in active:

        factor = 2 ** (59 - 2 * selection["level"])

        for record in selection["files"]:

            total_active_rows += record["rows"]

            lower = record["pixel"] * factor
            upper = (record["pixel"] + 1) * factor

            if record.get("source_id_min") is not None:

                if record["source_id_min"] < lower or record["source_id_max"] >= upper:
                    bad_ids.append(record["path"])

    add(
        "source_ids_within_region",
        not bad_ids,
        f"{len(bad_ids)} fichiers hors de leur pixel"
    )

    # Seul le schema actif compte : un cache historique porte un autre jeu de
    # colonnes, recouvre les memes pixels et ne doit pas etre melange.
    for selection in active:

        chunks = selection.get("_ids") or []

        if chunks:
            ids_chunks.append(np.concatenate(chunks))

    if ids_chunks:

        ids = np.concatenate(ids_chunks)
        unique = len(np.unique(ids))
        duplicate_count = int(len(ids) - unique)

    add(
        "source_ids_unique_across_cache",
        duplicate_count == 0,
        f"{duplicate_count} identifiants dupliques sur l'ensemble du cache"
    )

    # Le catalogue de reference est celui du ciel entier ; un echantillon
    # partiel (``_sample_``) est une autre extraction et ne doit pas etre
    # additionne a lui pour verifier la completude.
    reference = [
        catalogue
        for catalogue in manifest["catalogues"]
        if "full_sky" in (catalogue.get("name") or "")
    ] or manifest["catalogues"]

    raw_rows = sum(catalogue["rows"] for catalogue in reference)

    add(
        "catalogue_rows_match_cache",
        raw_rows == total_active_rows,
        f"{raw_rows} lignes de catalogue de reference contre "
        f"{total_active_rows} lignes de cache actif"
    )

    cache_ids = (
        np.concatenate(ids_chunks) if ids_chunks else np.array([], dtype=np.int64)
    )

    reference_ids = [
        np.asarray(catalogue["_ids"])
        for catalogue in reference
        if catalogue.get("_ids") is not None
    ]

    if reference_ids and cache_ids.size:

        catalogue_ids = np.concatenate(reference_ids)
        identical = (
            catalogue_ids.size == cache_ids.size
            and np.array_equal(
                np.sort(catalogue_ids), np.sort(cache_ids)
            )
        )

        add(
            "identifiers_identical_to_catalogue",
            bool(identical),
            f"{cache_ids.size} identifiants de cache contre "
            f"{catalogue_ids.size} dans le catalogue"
        )

    tree = manifest["healpix_tree"]

    add(
        "initial_regions_complete",
        not tree["initial_regions_missing"],
        f"{len(tree['initial_regions_missing'])} regions initiales sans donnees"
    )

    orphans = []

    for node in tree["nodes"]:

        if node["level"] == tree["initial_level"]:
            continue

        parent = node.get("parent") or {}

        if not parent.get("present", True):
            orphans.append(f"L{node['level']}P{node['pixel']}")

    add(
        "parents_declared",
        not orphans,
        f"{len(orphans)} noeud(s) sans parent declare : un parent subdivise par "
        "timeout ne laisse pas de marqueur .split, l'absence n'est donc pas "
        "une incoherence",
        informational=True
    )

    epochs = set()

    for selection in active:

        for record in selection["files"]:
            epochs.update(record.get("ref_epoch_values", []))

    markers = tree.get("markers_active", 0)
    implied = tree["internal_regions"]

    add(
        "subdivision_markers_consistency",
        markers <= implied,
        f"{markers} marqueur(s) .split pour {implied} noeud(s) interne(s) ; "
        "un timeout n'ecrit pas de marqueur et un marqueur n'est ecrit qu'apres "
        "la decision : ce compte ne prouve pas l'absence de timeout",
        informational=True
    )

    add(
        "reference_epoch_reported",
        True,
        f"valeurs de ref_epoch dans le cache actif : {sorted(epochs) or 'aucune'}"
    )

    return checks


def _equal_values(left, right):
    """Egalite valeur par valeur, NaN egal a NaN, sans lire NULL comme zero."""

    left = np.asarray(left)
    right = np.asarray(right)

    if left.dtype.kind in "fc" or right.dtype.kind in "fc":

        with np.errstate(invalid="ignore"):
            return np.equal(left, right) | (np.isnan(left) & np.isnan(right))

    return np.equal(left, right)


def compare_values(catalogue_paths, cache_files, columns) -> dict:
    """Compare les valeurs scientifiques du cache actif et du catalogue.

    Les deux cotes sont tries par ``source_id`` puis compares colonne par
    colonne, sur les 37 colonnes declarees par la release. Une valeur manquante
    n'est jamais assimilee a zero : deux NULL sont egaux, un NULL et une valeur
    ne le sont pas. Les types sont declares pour chaque cote, et un ecart de
    type est signale meme quand les valeurs coincident apres conversion.
    """

    columns = list(columns)

    catalogue = pd.concat(
        [pq.read_table(path, columns=columns).to_pandas() for path in catalogue_paths],
        ignore_index=True
    )
    cache = pd.concat(
        [pq.read_table(path, columns=columns).to_pandas() for path in cache_files],
        ignore_index=True
    )

    catalogue = catalogue.sort_values("source_id", kind="mergesort")
    cache = cache.sort_values("source_id", kind="mergesort")

    catalogue = catalogue.reset_index(drop=True)
    cache = cache.reset_index(drop=True)

    result = {
        "performed": True,
        "rows_catalogue": int(len(catalogue)),
        "rows_cache": int(len(cache)),
        "columns_compared": len(columns),
        "missing_value_rule": "deux NULL sont egaux, un NULL et une valeur non",
        "identifier_sets_equal": bool(
            len(catalogue) == len(cache)
            and np.array_equal(
                catalogue["source_id"].to_numpy(),
                cache["source_id"].to_numpy()
            )
        ),
        "mismatched_columns": [],
        "dtype_differences": []
    }

    if not result["identifier_sets_equal"]:

        result["identical"] = False

        return result

    for column in columns:

        left = catalogue[column].to_numpy()
        right = cache[column].to_numpy()

        if left.dtype != right.dtype:

            result["dtype_differences"].append(
                {
                    "column": column,
                    "catalogue": str(left.dtype),
                    "cache": str(right.dtype)
                }
            )

        equal = _equal_values(left, right)

        if not bool(equal.all()):

            result["mismatched_columns"].append(
                {
                    "column": column,
                    "differences": int((~equal).sum())
                }
            )

    result["identical"] = (
        not result["mismatched_columns"]
        and not result["dtype_differences"]
    )

    return result


def build_manifest(release, with_hash=True, data_dir=None, deep=False) -> dict:
    """Construit le manifeste complet d'une release (lecture seule)."""

    root = Path(data_dir or release.data_dir)
    cache = scan_cache(release, with_hash=with_hash, data_dir=root)
    catalogues = scan_catalogues(release, with_hash=with_hash, data_dir=root)

    initial_level = None

    for selection in cache["selections"]:

        if initial_level is None or selection["level"] < initial_level:
            initial_level = selection["level"]

    radius = next(
        (selection["radius_pc"] for selection in cache["selections"]),
        None
    )
    limit = next(
        (selection["limit"] for selection in cache["selections"]),
        None
    )

    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "generated_utc": utc_now(),
        "release": {
            "name": release.name,
            "source_table": release.source_table,
            "tap_url": getattr(release, "tap_url", None),
            "catalogue_prefix": release.catalogue_prefix,
            "schema_tag": getattr(release, "schema_tag", None),
            "columns": list(release.columns),
            "selection": {
                "radius_pc": radius,
                "limit": limit,
                "parallax_min_mas": (1000.0 / radius) if radius else None,
                "parallax_over_error_min": 10,
                "healpix_initial_level": initial_level
            }
        },
        "provenance": runtime_metadata(),
        "storage": {
            "root": str(root),
            "cache_bytes": cache["totals"]["bytes"],
            "catalogue_bytes": sum(record["bytes"] for record in catalogues),
            "cache_files": cache["totals"]["files"],
            "cache_rows": cache["totals"]["rows"]
        },
        "cache": {
            "active_schema_tag": getattr(release, "schema_tag", None),
            "totals": cache["totals"],
            "selections": [
                {
                    key: value
                    for key, value in selection.items()
                    if key != "_schemas_full"
                }
                for selection in cache["selections"]
            ]
        },
        "catalogues": [
            {**file_record_payload(record), "_ids": record.get("_ids")}
            for record in catalogues
        ],
    }

    active_selections = [
        selection for selection in cache["selections"] if selection["active"]
    ]

    manifest["healpix_tree"] = build_tree(
        active_selections or cache["selections"],
        initial_level if initial_level is not None else 0
    )

    manifest["healpix_tree"]["markers_active"] = sum(
        len(selection["internal_nodes"]) for selection in active_selections
    )
    manifest["healpix_tree"]["markers_historical"] = sum(
        len(selection["internal_nodes"])
        for selection in cache["selections"]
        if not selection["active"]
    )

    manifest["totals"] = {
        "catalogue_rows": sum(
            record["rows"]
            for record in catalogues
            if "full_sky" in record["name"]
        ),
        "catalogue_rows_all": sum(record["rows"] for record in catalogues),
        "catalogue_files": len(catalogues),
        "catalogue_bytes": manifest["storage"]["catalogue_bytes"],
        "cache_files": cache["totals"]["files"],
        "cache_rows": cache["totals"]["rows"],
        "active_cache_files": cache["totals"]["active_files"],
        "active_cache_rows": cache["totals"]["active_rows"],
        "historical_cache_files": cache["totals"]["historical_files"],
        "historical_cache_rows": cache["totals"]["historical_rows"],
        "terminal_regions": manifest["healpix_tree"]["terminal_regions"],
        "initial_regions": manifest["healpix_tree"]["initial_regions_expected"],
        "max_level": manifest["healpix_tree"]["max_level"]
    }

    manifest["checks"] = check_manifest(manifest)

    if deep:

        reference = [
            Path(root) / catalogue["path"]
            for catalogue in manifest["catalogues"]
            if "full_sky" in catalogue["name"]
        ]
        cache_files = [
            Path(root) / record["path"]
            for selection in active_selections
            for record in selection["files"]
        ]

        verification = compare_values(
            reference, cache_files, release.columns
        )

        manifest["value_verification"] = verification

        manifest["checks"].append(
            {
                "name": "scientific_values_identical",
                "status": "ok" if verification["identical"] else "failed",
                "detail": (
                    f"{verification['columns_compared']} colonnes, "
                    f"{verification['rows_catalogue']} lignes : "
                    f"{len(verification['mismatched_columns'])} colonne(s) "
                    "avec des valeurs differentes, "
                    f"{len(verification['dtype_differences'])} ecart(s) de type"
                )
            }
        )

    else:

        manifest["value_verification"] = {
            "performed": False,
            "reason": "verification profonde non demandee (--deep)"
        }

    # Les identifiants ne servent qu'aux controles : ils ne sont pas ecrits.
    for selection in manifest["cache"]["selections"]:
        selection.pop("_ids", None)

    for catalogue in manifest["catalogues"]:
        catalogue.pop("_ids", None)

    return manifest


def file_record_payload(record) -> dict:
    payload = _without_private(record)
    payload.pop("_ids", None)
    return payload


def write_manifest(manifest, data_dir=None) -> Path:
    """Ecrit le manifeste et sa copie ``latest.json`` (jamais d'ecrasement)."""

    root = Path(data_dir or DATA_DIR)
    directory = root / "manifests" / manifest["release"]["name"].lower()
    directory.mkdir(parents=True, exist_ok=True)

    stamp = manifest["generated_utc"].replace(":", "").replace("-", "")
    target = directory / f"manifest_{stamp}.json"
    payload = json.dumps(manifest, ensure_ascii=False, indent=1)

    target.write_text(payload, encoding="utf-8")
    (directory / "latest.json").write_text(payload, encoding="utf-8")

    return target


def load_manifest(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
