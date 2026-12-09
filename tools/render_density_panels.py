"""Reproducible density panels of the galactic-centre region (DR4-06).

Five panels, same sky box, same bin size, same colour scale: DR3, DR4 AGIS,
DR4 Source Environment, DR4 complete, and the standard profile. The point is to
compare populations, not to look good: nothing is smoothed, masked or
recoloured per panel.

The 3D renderer is not used here. It needs a browser, and this tool writes a
plain PNG from the catalogue, so the comparison can be reproduced on any
machine with the data.

    .venv/Scripts/python.exe tools/render_density_panels.py

Writes ``<DATA_DIR>/audits/dr4_filaments/panels.png`` and a JSON sidecar with
the exact parameters. No data file is modified.
"""

from __future__ import annotations

import argparse
import json
import struct
import zlib
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from astropy import units as u
from astropy.coordinates import SkyCoord

from config.releases import DR3
from config.settings import DATA_DIR
from src.api.release_runtime import catalogue_path_for
from src.science.profiles import evaluate

DEFAULT_OUTPUT = Path(DATA_DIR) / "audits" / "dr4_filaments"

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"

ENRICHMENT = Path(DATA_DIR) / "DR4" / "enrichment" / "acq02" / (
    "gaia_dr4_astrometry_origin.parquet"
)

#: Sky box, in galactic degrees. Longitude wraps through 360.
LONGITUDE = (-15.0, 15.0)
LATITUDE = (-15.0, 15.0)

#: Pixels per panel, and the panel order.
SIZE = 512

PANELS = (
    ("DR3", "Gaia DR3"),
    ("DR4 AGIS", "DR4 · AGIS"),
    ("DR4 SE", "DR4 · Source Environment"),
    ("DR4 all", "DR4 · complet"),
    ("DR4 standard", "DR4 · profil standard")
)

#: Colour ramp, from the void to the amber of the interface.
RAMP = (
    (5, 7, 13),
    (18, 26, 43),
    (52, 74, 110),
    (111, 140, 180),
    (242, 179, 94),
    (255, 226, 160)
)


def galactic(ra, dec):

    coordinate = SkyCoord(
        ra=np.asarray(ra, dtype=float) * u.deg,
        dec=np.asarray(dec, dtype=float) * u.deg,
        frame="icrs"
    ).galactic

    return coordinate.l.deg, coordinate.b.deg


def histogram(l, b) -> np.ndarray:
    """Counts in the fixed sky box, with the longitude wrap handled."""

    low, high = LONGITUDE

    wrapped = (l - low) % 360.0

    inside = (wrapped >= 0.0) & (wrapped < (high - low)) & (
        (b >= LATITUDE[0]) & (b < LATITUDE[1])
    )

    counts, _, _ = np.histogram2d(
        wrapped[inside],
        b[inside],
        bins=SIZE,
        range=[[0.0, high - low], list(LATITUDE)]
    )

    return counts


def colour(counts, ceiling) -> np.ndarray:
    """Logarithmic ramp, identical for every panel."""

    scaled = np.zeros_like(counts, dtype=float)

    positive = counts > 0

    scaled[positive] = np.log1p(counts[positive]) / np.log1p(ceiling)

    scaled = np.clip(scaled, 0.0, 1.0)

    position = scaled * (len(RAMP) - 1)

    index = np.floor(position).astype(int)

    fraction = (position - index)[..., None]

    lower = np.array(RAMP)[np.clip(index, 0, len(RAMP) - 1)]

    upper = np.array(RAMP)[np.clip(index + 1, 0, len(RAMP) - 1)]

    return (lower + (upper - lower) * fraction).astype(np.uint8)


def write_png(path: Path, image: np.ndarray) -> None:
    """Minimal PNG writer: 8-bit RGB, no filter, one zlib stream."""

    height, width, _ = image.shape

    raw = b"".join(
        b"\x00" + image[row].tobytes() for row in range(height)
    )

    def chunk(kind, payload):

        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def run(args) -> int:

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    frame = pq.read_table(
        args.catalogue, columns=["source_id", "ra", "dec", "parallax",
                                 "parallax_error", "pmra", "pmdec",
                                 "phot_g_mean_mag", "bp_rp", "ruwe",
                                 "astrometric_excess_noise",
                                 "visibility_periods_used",
                                 "ipd_frac_multi_peak", "ref_epoch",
                                 "parallax_over_error", "ra_dec_corr",
                                 "ra_parallax_corr", "ra_pmra_corr",
                                 "ra_pmdec_corr", "dec_parallax_corr",
                                 "dec_pmra_corr", "dec_pmdec_corr",
                                 "parallax_pmra_corr", "parallax_pmdec_corr",
                                 "pmra_pmdec_corr"]
    ).to_pandas()

    origin = pq.read_table(
        args.enrichment, columns=["source_id", "astrometry_origin"]
    ).to_pandas()

    frame = frame.merge(origin, on="source_id", how="left", validate="one_to_one")

    dr3 = pq.read_table(
        args.dr3, columns=["source_id", "ra", "dec"]
    ).to_pandas()

    selections = {
        "DR3": (dr3["ra"], dr3["dec"]),
        "DR4 AGIS": (
            frame.loc[frame["astrometry_origin"] == "all_source_astrometry", "ra"],
            frame.loc[frame["astrometry_origin"] == "all_source_astrometry", "dec"]
        ),
        "DR4 SE": (
            frame.loc[frame["astrometry_origin"] == "gaia_source_environment", "ra"],
            frame.loc[frame["astrometry_origin"] == "gaia_source_environment", "dec"]
        ),
        "DR4 all": (frame["ra"], frame["dec"]),
        "DR4 standard": (
            frame.loc[evaluate(frame, "standard")["mask"], "ra"],
            frame.loc[evaluate(frame, "standard")["mask"], "dec"]
        )
    }

    maps = {}

    for name, (ra, dec) in selections.items():

        l, b = galactic(ra, dec)

        maps[name] = histogram(l, b)

        print(f"{name:14s} {int(maps[name].sum()):8d} sources in the box")

    ceiling = max(float(maps[name].max()) for name in maps)

    panels = [colour(maps[name], ceiling) for name, _ in PANELS]

    image = np.concatenate(panels, axis=1)

    path = output / "panels.png"

    write_png(path, image)

    (output / "panels.json").write_text(
        json.dumps(
            {
                "box_deg": {
                    "longitude": list(LONGITUDE),
                    "latitude": list(LATITUDE)
                },
                "pixels_per_panel": SIZE,
                "panels": [name for name, _ in PANELS],
                "counts_in_box": {
                    name: int(maps[name].sum()) for name, _ in PANELS
                },
                "densest_bin": {
                    name: int(maps[name].max()) for name, _ in PANELS
                },
                "colour_ceiling": ceiling,
                "colour_scale": "log1p, identical for every panel",
                "note": (
                    "Aucun lissage, aucun masque, aucune retouche par panneau. "
                    "La 3D n'est pas utilisee : ce sont des comptages."
                )
            },
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print()
    print(f"Image  : {path}")
    print(f"Echelle: log1p, plafond {ceiling:.0f} par bin")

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
