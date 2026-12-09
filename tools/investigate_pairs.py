"""Individual study of the DR3/DR4 pairs that stay apart at a common epoch.

Reads the local DR4 catalogue, the ACQ02 enrichment and the local DR3 extract,
re-measures the separation of every common identifier before and after moving
both positions to the DR4 reference epoch, and keeps the pairs that stay above
one arcsecond. For those pairs it prints every published astrometric field and
asks the archive for the fields the local extracts do not carry, plus the
official cross-match table (``gaiadr4.dr3_neighbourhood``).

    .venv/Scripts/python.exe tools/investigate_pairs.py

Writes ``<DATA_DIR>/audits/dr4_pairs/report.json``. No data file is modified.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from config.releases import DR3
from config.settings import DATA_DIR, GAIA_TAP_URL
from src.api.release_runtime import catalogue_path_for
from tools.audit_dr4_origin import (
    DR3_REFERENCE_EPOCH,
    propagate,
    separation_arcsec,
    unit_vectors
)

DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_pairs"

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"

ENRICHMENT = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02" / (
    "gaia_dr4_astrometry_origin.parquet"
)

#: Columns the local DR4 extract carries, and that the sheet shows.
COLUMNS = [
    "source_id", "ra", "dec", "ref_epoch", "parallax", "parallax_error",
    "parallax_over_error", "pmra", "pmdec", "pmra_error", "pmdec_error",
    "phot_g_mean_mag", "bp_rp", "ruwe", "astrometric_excess_noise",
    "visibility_periods_used", "astrometric_n_good_obs_al",
    "astrometric_chi2_al", "ipd_frac_multi_peak", "radial_velocity",
    "phot_bp_mean_mag", "phot_rp_mean_mag"
]

ORIGIN_COLUMNS = [
    "source_id", "astrometry_origin", "astrometric_params",
    "astrometric_sigma5d_max", "astrometric_gof_al"
]

#: The local DR3 extract is a ten-column selection: the rest comes from the
#: archive, for the few identifiers that need it.
DR3_COLUMNS = [
    "source_id", "ra", "dec", "parallax", "parallax_error", "pmra", "pmdec",
    "radial_velocity", "phot_g_mean_mag", "bp_rp"
]

#: The Heidelberg endpoint serves DR4 only: DR3 fields come from the ESA TAP
#: service, which still answers for ``gaiadr3.gaia_source``.
ESA_TAP_URL = "https://gea.esac.esa.int/tap-server/tap"

#: Fields the local extracts do not carry, asked for the selected identifiers.
#: ``astrometric_excess_noise_sig``, ``duplicated_source`` and
#: ``non_single_star`` are not published in the DR4 ``gaia_source`` table.
DR4_ARCHIVE = (
    "source_id, solution_id, ipd_gof_harmonic_amplitude, phot_variable_flag"
)

DR3_ARCHIVE = (
    "source_id, solution_id, ref_epoch, ruwe, visibility_periods_used, "
    "astrometric_params_solved, duplicated_source, pmra_error, pmdec_error, "
    "astrometric_excess_noise"
)

#: The official DR4 table that pairs a DR4 source with its DR3 counterpart.
NEIGHBOURHOOD = "gaiadr4.dr3_neighbourhood"

THRESHOLD_ARCSEC = 1.0


def tap(query, endpoint=GAIA_TAP_URL, timeout=180) -> list:
    """Run one ADQL query and return its rows."""

    import requests

    answer = requests.post(
        endpoint.rstrip("/") + "/sync",
        data={
            "REQUEST": "doQuery",
            "LANG": "ADQL",
            "FORMAT": "json",
            "QUERY": query
        },
        timeout=timeout
    )
    answer.raise_for_status()

    payload = answer.json()

    rows = payload["data"]

    # ESA answers with positional rows, Heidelberg with named rows.
    if rows and isinstance(rows[0], list):

        names = [column["name"] for column in payload["metadata"]]

        rows = [dict(zip(names, row)) for row in rows]

    return rows


def archive(identifiers) -> dict:
    """The fields the local extracts lack, for the selected identifiers."""

    if not identifiers:
        return {}

    listing = ", ".join(str(int(value)) for value in identifiers)

    result = {"error": None}

    try:
        result["dr4"] = {
            str(int(row["source_id"])): row
            for row in tap(
                f"SELECT {DR4_ARCHIVE} FROM gaiadr4.gaia_source "
                f"WHERE source_id IN ({listing})"
            )
        }
        result["dr3"] = {
            str(int(row["source_id"])): row
            for row in tap(
                f"SELECT {DR3_ARCHIVE} FROM gaiadr3.gaia_source "
                f"WHERE source_id IN ({listing})",
                endpoint=ESA_TAP_URL
            )
        }
        result["neighbourhood"] = {
            str(int(row["source_id"])): row
            for row in tap(
                "SELECT source_id, dr3_source_id, angular_distance, "
                "magnitude_difference, probable_match, "
                f"proper_motion_propagation FROM {NEIGHBOURHOOD} "
                f"WHERE source_id IN ({listing})"
            )
        }

    except Exception as error:  # network, schema or service: say so, do not invent
        result["error"] = f"{type(error).__name__}: {error}"

    return result


def number(value, digits=6):

    if value is None:
        return None

    try:
        value = float(value)
    except (TypeError, ValueError):
        return None

    return round(value, digits) if np.isfinite(value) else None


def sheet(identifier, dr4, dr3, origin, published, common_epoch, extra) -> dict:
    """Every published field of one pair, plus the two separations."""

    archived4 = extra.get("dr4", {}).get(str(identifier), {})
    archived3 = extra.get("dr3", {}).get(str(identifier), {})
    match = extra.get("neighbourhood", {}).get(str(identifier))

    return {
        "source_id": str(int(identifier)),
        "origin": str(origin),
        "separation_published_arcsec": number(published, 4),
        "separation_common_epoch_arcsec": number(common_epoch, 4),
        "dr4": {
            "solution_id": str(int(archived4["solution_id"]))
            if archived4.get("solution_id") is not None else None,
            "ra_deg": number(dr4["ra"], 9),
            "dec_deg": number(dr4["dec"], 9),
            "ref_epoch": number(dr4["ref_epoch"], 3),
            "parallax_mas": number(dr4["parallax"], 4),
            "parallax_error_mas": number(dr4["parallax_error"], 4),
            "parallax_over_error": number(dr4["parallax_over_error"], 3),
            "pmra_mas_per_year": number(dr4["pmra"], 4),
            "pmdec_mas_per_year": number(dr4["pmdec"], 4),
            "pmra_error": number(dr4["pmra_error"], 4),
            "pmdec_error": number(dr4["pmdec_error"], 4),
            "phot_g_mean_mag": number(dr4["phot_g_mean_mag"], 4),
            "bp_rp": number(dr4["bp_rp"], 4),
            "ruwe": number(dr4["ruwe"], 4),
            "astrometric_excess_noise": number(
                dr4["astrometric_excess_noise"], 4
            ),
            "astrometric_params": number(dr4["astrometric_params"], 0),
            "astrometric_sigma5d_max": number(
                dr4["astrometric_sigma5d_max"], 4
            ),
            "astrometric_gof_al": number(dr4["astrometric_gof_al"], 3),
            "visibility_periods_used": number(
                dr4["visibility_periods_used"], 0
            ),
            "astrometric_n_good_obs_al": number(
                dr4["astrometric_n_good_obs_al"], 0
            ),
            "astrometric_chi2_al": number(dr4["astrometric_chi2_al"], 2),
            "ipd_frac_multi_peak": number(dr4["ipd_frac_multi_peak"], 0),
            "ipd_gof_harmonic_amplitude": number(
                archived4.get("ipd_gof_harmonic_amplitude"), 3
            ),
            "radial_velocity_km_s": number(dr4["radial_velocity"], 3),
            "phot_variable_flag": archived4.get("phot_variable_flag")
        },
        "dr3": {
            "solution_id": str(int(archived3["solution_id"]))
            if archived3.get("solution_id") is not None else None,
            "ra_deg": number(dr3["ra"], 9),
            "dec_deg": number(dr3["dec"], 9),
            "ref_epoch": number(archived3.get("ref_epoch"), 3)
            if archived3.get("ref_epoch") is not None else DR3_REFERENCE_EPOCH,
            "parallax_mas": number(dr3["parallax"], 4),
            "parallax_error_mas": number(dr3["parallax_error"], 4),
            "pmra_mas_per_year": number(dr3["pmra"], 4),
            "pmdec_mas_per_year": number(dr3["pmdec"], 4),
            "pmra_error": number(archived3.get("pmra_error"), 4),
            "pmdec_error": number(archived3.get("pmdec_error"), 4),
            "phot_g_mean_mag": number(dr3["phot_g_mean_mag"], 4),
            "bp_rp": number(dr3["bp_rp"], 4),
            "ruwe": number(archived3.get("ruwe"), 4),
            "astrometric_excess_noise": number(
                archived3.get("astrometric_excess_noise"), 4
            ),
            "visibility_periods_used": number(
                archived3.get("visibility_periods_used"), 0
            ),
            "astrometric_params_solved": number(
                archived3.get("astrometric_params_solved"), 0
            ),
            "duplicated_source": archived3.get("duplicated_source")
        },
        "official_cross_match": (
            {
                "dr3_source_id": str(int(match["dr3_source_id"])),
                # The table publishes the distance in mas.
                "angular_distance_arcsec": number(
                    float(match["angular_distance"]) / 1000.0, 4
                ),
                "magnitude_difference": number(
                    match["magnitude_difference"], 4
                ),
                "probable_match": int(match["probable_match"]),
                "proper_motion_propagation": int(
                    match["proper_motion_propagation"]
                )
            }
            if match else None
        )
    }


def run(args) -> int:

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame = pq.read_table(args.catalogue, columns=COLUMNS).to_pandas()

    origin = pq.read_table(args.enrichment, columns=ORIGIN_COLUMNS).to_pandas()

    frame = frame.merge(origin, on="source_id", how="left", validate="one_to_one")

    if frame["astrometry_origin"].isna().any():
        raise SystemExit("the enrichment does not cover the catalogue")

    nominal = frame[frame["astrometry_origin"] == "all_source_astrometry"]

    dr3 = pq.read_table(args.dr3, columns=DR3_COLUMNS).to_pandas()

    common = np.intersect1d(
        nominal["source_id"].to_numpy(), dr3["source_id"].to_numpy()
    )

    four = nominal.set_index("source_id").loc[common]
    three = dr3.set_index("source_id").loc[common]

    published = separation_arcsec(
        unit_vectors(four["ra"], four["dec"]),
        unit_vectors(three["ra"], three["dec"])
    )

    moved4 = propagate(
        four["ra"], four["dec"], four["pmra"], four["pmdec"],
        four["ref_epoch"], four["ref_epoch"]
    )
    moved3 = propagate(
        three["ra"], three["dec"], three["pmra"], three["pmdec"],
        DR3_REFERENCE_EPOCH, four["ref_epoch"]
    )

    common_epoch = separation_arcsec(
        unit_vectors(*moved4), unit_vectors(*moved3)
    )

    keep = (published > THRESHOLD_ARCSEC) & (common_epoch > THRESHOLD_ARCSEC)

    identifiers = [int(value) for value in common[keep]]

    print(f"common identifiers        : {len(common)}")
    print(f"above {THRESHOLD_ARCSEC}\" published   : "
          f"{int((published > THRESHOLD_ARCSEC).sum())}")
    print(f"still above at one epoch  : {len(identifiers)}")
    print()

    extra = archive(identifiers)

    if extra.get("error"):
        print(f"archive: {extra['error']}")
        print()

    rows = []

    for identifier in identifiers:

        index = int(np.flatnonzero(common == identifier)[0])

        entry = sheet(
            identifier,
            four.iloc[index],
            three.iloc[index],
            four["astrometry_origin"].iloc[index],
            published[index],
            common_epoch[index],
            extra
        )

        rows.append(entry)

        print(f"--- {identifier}")
        print(
            f"    published {entry['separation_published_arcsec']}\" -> "
            f"common epoch {entry['separation_common_epoch_arcsec']}\""
        )
        print(
            f"    DR4 G {entry['dr4']['phot_g_mean_mag']} "
            f"plx {entry['dr4']['parallax_mas']}±"
            f"{entry['dr4']['parallax_error_mas']} "
            f"pm ({entry['dr4']['pmra_mas_per_year']}, "
            f"{entry['dr4']['pmdec_mas_per_year']}) "
            f"ruwe {entry['dr4']['ruwe']} vpu "
            f"{entry['dr4']['visibility_periods_used']} "
            f"params {entry['dr4']['astrometric_params']}"
        )
        print(
            f"    DR3 G {entry['dr3']['phot_g_mean_mag']} "
            f"plx {entry['dr3']['parallax_mas']}±"
            f"{entry['dr3']['parallax_error_mas']} "
            f"pm ({entry['dr3']['pmra_mas_per_year']}, "
            f"{entry['dr3']['pmdec_mas_per_year']}) "
            f"ruwe {entry['dr3']['ruwe']} vpu "
            f"{entry['dr3']['visibility_periods_used']} "
            f"params {entry['dr3']['astrometric_params_solved']}"
        )
        print(f"    official {entry['official_cross_match']}")

    report = {
        "threshold_arcsec": THRESHOLD_ARCSEC,
        "common": int(len(common)),
        "above_published": int((published > THRESHOLD_ARCSEC).sum()),
        "still_open": len(identifiers),
        "official_table": NEIGHBOURHOOD,
        "archive_error": extra.get("error"),
        "pairs": rows
    }

    (output / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print()
    print(f"Rapport : {output / 'report.json'}")

    return 0


def main(argv=None) -> int:

    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument("--catalogue", default=str(CATALOGUE))
    parser.add_argument("--enrichment", default=str(ENRICHMENT))
    parser.add_argument("--dr3", default=str(catalogue_path_for(DR3)))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))

    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
