"""Reusable measurements for the DR4 anomaly audit.

Nothing here changes a catalogue, a profile or a served buffer: every function
takes arrays and returns numbers, so the audit can be replayed on any release
and checked by a unit test.

Three measurements carry most of the audit:

- ``healpix_cell`` / ``cell_counts`` / ``density_summary`` : angular density on
  the nested HEALPix grid the Gaia identifier already encodes;
- ``kinematic_reasons`` : why a source is fixed, split by cause instead of
  collapsed into one "unavailable" count;
- ``elongation`` : the shape of a set of points, so a radial filament can be
  told apart from a compact cluster.
"""

from __future__ import annotations

import numpy as np

#: HEALPix level encoded in the Gaia identifier (nside = 4096).
IDENTIFIER_LEVEL = 12

#: Bits below the HEALPix index in a Gaia ``source_id``.
IDENTIFIER_LOW_BITS = 35


def healpix_cell(source_id, level=5):
    """Nested HEALPix pixel at ``level``, read from the Gaia identifier.

    The identifier stores the level-12 nested pixel in bits 35-63, so a coarser
    cell is an integer shift. No coordinate is recomputed: this is the cell the
    archive assigned, not an approximation of it.
    """

    if isinstance(level, bool) or not isinstance(level, (int, np.integer)):
        raise ValueError("Niveau HEALPix invalide.")

    if not 0 <= level <= IDENTIFIER_LEVEL:
        raise ValueError("Niveau HEALPix invalide.")

    identifiers = np.asarray(source_id, dtype=np.int64)

    if identifiers.ndim != 1:
        raise ValueError("Identifiants unidimensionnels requis.")

    if (identifiers < 0).any():
        raise ValueError("Identifiant Gaia negatif.")

    pixel = identifiers >> IDENTIFIER_LOW_BITS

    return pixel >> (2 * (IDENTIFIER_LEVEL - level))


def cell_counts(cells, level=5):
    """Number of sources per cell, including the empty cells."""

    cells = np.asarray(cells, dtype=np.int64)

    if cells.ndim != 1:
        raise ValueError("Cellules unidimensionnelles requises.")

    total = 12 * 4 ** level

    if cells.size and (cells.min() < 0 or cells.max() >= total):
        raise ValueError("Cellule hors de la grille HEALPix.")

    return np.bincount(cells, minlength=total)


def density_summary(counts):
    """Contrast of a density map: how far the densest cell is from the median.

    The median is used instead of the mean because a single crowded field moves
    the mean by a factor of several, which would hide the contrast it is meant
    to measure.
    """

    counts = np.asarray(counts, dtype=float)

    if counts.size == 0:
        raise ValueError("Carte de densite vide.")

    median = float(np.median(counts))
    maximum = float(counts.max())

    return {
        "cells": int(counts.size),
        "empty": int((counts == 0).sum()),
        "mean": float(counts.mean()),
        "median": median,
        "p99": float(np.percentile(counts, 99)),
        "max": maximum,
        "contrast": (maximum / median) if median > 0 else None,
        "p99_over_median": (
            float(np.percentile(counts, 99)) / median
        ) if median > 0 else None
    }


def kinematic_reasons(frame):
    """Split the sources by the exact reason their motion is or is not usable.

    The order matters and follows ``compute_kinematics``: a source without a
    usable position has no velocity at all, a source without a proper motion
    cannot move tangentially, and a source without a radial velocity can only
    move in the tangent plane.
    """

    ra = frame["ra"].to_numpy(dtype=float)
    dec = frame["dec"].to_numpy(dtype=float)
    parallax = frame["parallax"].to_numpy(dtype=float)
    pmra = frame["pmra"].to_numpy(dtype=float)
    pmdec = frame["pmdec"].to_numpy(dtype=float)
    radial = frame["radial_velocity"].to_numpy(dtype=float)

    position = (
        np.isfinite(ra)
        & np.isfinite(dec)
        & np.isfinite(parallax)
        & (parallax > 0)
    )

    proper_motion = (
        position
        & np.isfinite(pmra)
        & np.isfinite(pmdec)
    )

    radial_velocity = np.isfinite(radial)

    complete = proper_motion & radial_velocity
    partial = proper_motion & ~radial_velocity
    unavailable = ~proper_motion

    total = len(frame)

    def share(mask):
        return round(float(mask.mean()), 6) if total else 0.0

    return {
        "total": int(total),
        "complete": int(complete.sum()),
        "partial": int(partial.sum()),
        "unavailable": int(unavailable.sum()),
        "complete_fraction": share(complete),
        "partial_fraction": share(partial),
        "unavailable_fraction": share(unavailable),
        "position_invalid": int((~position).sum()),
        "proper_motion_missing": int((position & ~proper_motion).sum()),
        "radial_velocity_missing": int((proper_motion & ~radial_velocity).sum()),
        "radial_velocity_published": int(radial_velocity.sum())
    }


def elongation(points):
    """Shape of a point cloud: radial extent against transverse extent.

    ``points`` is an (N, 3) array in parsecs. The radial extent is the 5-95 %
    span of the distance to the origin; the transverse extent is the square
    root of the smallest eigenvalue of the covariance, i.e. the thinnest
    direction of the cloud. A radial filament has a large ratio, a compact
    cluster a ratio near one.
    """

    points = np.asarray(points, dtype=float)

    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Points tridimensionnels requis.")

    if len(points) < 3:
        raise ValueError("Trois points au moins sont requis.")

    if not np.isfinite(points).all():
        raise ValueError("Points non finis.")

    radius = np.linalg.norm(points, axis=1)

    radial_low, radial_high = np.percentile(radius, [5, 95])

    centred = points - points.mean(axis=0)

    covariance = centred.T @ centred / len(points)

    eigenvalues = np.sort(np.linalg.eigvalsh(covariance))

    thinnest = float(np.sqrt(max(eigenvalues[0], 0.0)))
    widest = float(np.sqrt(max(eigenvalues[-1], 0.0)))

    radial_extent = float(radial_high - radial_low)

    # Alignment of the longest axis with the line of sight: 1 means the cloud
    # is a radial filament, 0 means it lies across the sky.
    axis = np.linalg.eigh(covariance)[1][:, -1]
    direction = points.mean(axis=0)
    norm = float(np.linalg.norm(direction))
    alignment = (
        float(abs(np.dot(axis, direction / norm)))
        if norm > 0 else None
    )

    return {
        "count": int(len(points)),
        "radial_extent_pc": radial_extent,
        "transverse_extent_pc": thinnest,
        "widest_extent_pc": widest,
        "ratio": (radial_extent / thinnest) if thinnest > 0 else None,
        "alignment": alignment,
        "median_distance_pc": float(np.median(radius))
    }
