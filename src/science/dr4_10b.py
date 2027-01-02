"""Reusable measurements for DR4-10-B: angular maps, detection, 3-D geometry.

Every function takes arrays or small frames and returns numbers, so the
pipeline of ``tools/dr4_10b_analysis.py`` can be replayed on synthetic data and
checked by unit tests. Nothing here writes a catalogue, changes a profile or
uses the network.

Conventions fixed before the analysis (docs/dr4_10.md section 9A):

- HEALPix NESTED scheme, levels 0..12. The primary maps use the **measured**
  right ascension and declination; the cell encoded in ``source_id`` is only a
  control. Primary resolution: L5.
- A principal axis is axial: u and -u are the same axis. Heliocentric
  alignment is ``A = abs(dot(u, r_hat))``.
- Detection combines a contrast against the median of occupied cells and a
  local negative-binomial tail calibrated on synthetic populations.
- Confidence intervals use a block bootstrap over angular sectors.
"""

from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree
from scipy.stats import mannwhitneyu, nbinom, poisson

DEG = np.pi / 180.0
RAD_TO_DEG = 180.0 / np.pi
FOUR_PI = 4.0 * np.pi

LEVELS = (4, 5, 6, 7)
CONFIRMATORY_LEVEL = 5

#: ICRS -> Galactic rotation matrix (Hipparcos/Gaia convention).
ICRS_TO_GALACTIC = np.array([
    [-0.0548755604162154, -0.8734370902348850, -0.4838350155487132],
    [0.4941094278755837, -0.4448296299600112, 0.7469822444972189],
    [-0.8676661490190047, -0.1980763734312015, 0.4559837761750669]
])

#: Mean obliquity of the ecliptic at J2000.
OBLIQUITY_DEG = 23.4392911


def healpix_nside(level):
    if isinstance(level, bool) or not isinstance(level, (int, np.integer)):
        raise ValueError("Niveau HEALPix invalide.")
    if not 0 <= int(level) <= 12:
        raise ValueError("Niveau HEALPix invalide.")
    return 1 << int(level)


def healpix_pixel_area_sr(level):
    """Solid angle of one HEALPix cell: 4*pi / (12 * 4**level)."""

    healpix_nside(level)
    return FOUR_PI / (12 * 4 ** int(level))


def healpix_pixel_area_deg2(level):
    healpix_nside(level)
    return healpix_pixel_area_sr(level) * RAD_TO_DEG ** 2


def healpix_cell_count(level):
    healpix_nside(level)
    return 12 * 4 ** int(level)


def _morton(ix, iy, level, x_even=True):

    ix = np.asarray(ix, dtype=np.int64)
    iy = np.asarray(iy, dtype=np.int64)
    result = np.zeros(ix.shape, dtype=np.int64)

    for bit in range(int(level)):
        xb = (ix >> bit) & 1
        yb = (iy >> bit) & 1
        if x_even:
            result |= (xb << (2 * bit)) | (yb << (2 * bit + 1))
        else:
            result |= (yb << (2 * bit)) | (xb << (2 * bit + 1))

    return result


def ang2pix_nest(ra_deg, dec_deg, level):
    """NESTED HEALPix pixel of measured ICRS positions at ``level``.

    Standard HEALPix core projection (equatorial zone |z| <= 2/3 and polar
    caps), vectorised with NumPy.
    """

    nside = healpix_nside(level)
    ra = np.radians(np.asarray(ra_deg, dtype=float)) % (2.0 * np.pi)
    dec = np.radians(np.asarray(dec_deg, dtype=float))

    if ra.shape != dec.shape:
        raise ValueError("ra et dec doivent avoir la meme forme.")

    z = np.sin(dec)
    za = np.abs(z)
    tt = ra / (np.pi / 2.0)  # in [0, 4)

    shape = z.shape
    ra_flat = ra.ravel()
    z_flat = z.ravel()
    za_flat = za.ravel()
    tt_flat = tt.ravel()
    flat_shape = ra_flat.shape

    equatorial = za_flat <= 2.0 / 3.0

    temp1 = nside * (0.5 + tt_flat)
    temp2 = nside * 0.75 * z_flat
    jp = np.floor(temp1 - temp2).astype(np.int64)
    jm = np.floor(temp1 + temp2).astype(np.int64)
    ifp = jp // nside
    ifm = jm // nside
    face_eq = np.where(ifp == ifm, ifp | 4,
                       np.where(ifp < ifm, ifp, ifm + 8))
    ix_eq = jm % nside
    iy_eq = nside - 1 - (jp % nside)

    ntt = np.clip(np.floor(tt_flat).astype(np.int64), 0, 3)
    tp = tt_flat - ntt
    tmp = nside * np.sqrt(3.0 * (1.0 - za_flat))
    jp_p = np.clip(np.floor(tp * tmp).astype(np.int64), 0, nside - 1)
    jm_p = np.clip(np.floor((1.0 - tp) * tmp).astype(np.int64), 0, nside - 1)
    north = z_flat >= 0.0
    face_p = np.where(north, ntt, ntt + 8)
    ix_p = np.where(north, nside - jm_p - 1, jp_p)
    iy_p = np.where(north, nside - jp_p - 1, jm_p)

    face = np.where(equatorial, face_eq, face_p)
    ix = np.where(equatorial, ix_eq, ix_p)
    iy = np.where(equatorial, iy_eq, iy_p)

    nest = _morton(ix, iy, int(level), x_even=True)
    pixel = face * (nside * nside) + nest

    return pixel.reshape(shape).astype(np.int64)


def healpix_from_source_id(source_id, level):
    """NESTED cell encoded in ``source_id`` (level 12 in bits 36-63)."""

    identifiers = np.asarray(source_id, dtype=np.int64)

    if (identifiers < 0).any():
        raise ValueError("Identifiant Gaia negatif.")

    return (identifiers >> 35) >> (2 * (12 - int(level)))


def compare_cells(measured, encoded):
    """Disagreement between cells from measured coordinates and from id."""

    measured = np.asarray(measured, dtype=np.int64)
    encoded = np.asarray(encoded, dtype=np.int64)

    if measured.shape != encoded.shape:
        raise ValueError("Les deux tableaux doivent avoir la meme forme.")

    total = int(measured.size)
    different = int((measured != encoded).sum())

    return {
        "sources": total,
        "different": different,
        "agreement": round(1.0 - different / total, 6) if total else None
    }


def unit_vectors(ra_deg, dec_deg):

    ra = np.radians(np.asarray(ra_deg, dtype=float))
    dec = np.radians(np.asarray(dec_deg, dtype=float))
    cos_dec = np.cos(dec)

    return np.column_stack([
        cos_dec * np.cos(ra),
        cos_dec * np.sin(ra),
        np.sin(dec)
    ])


def icrs_to_galactic(ra_deg, dec_deg):
    vectors = unit_vectors(ra_deg, dec_deg)
    return direction_to_galactic(vectors)


def direction_to_galactic(vectors):

    vectors = np.asarray(vectors, dtype=float)
    rotated = vectors @ ICRS_TO_GALACTIC.T
    l = np.degrees(np.arctan2(rotated[:, 1], rotated[:, 0])) % 360.0
    b = np.degrees(np.arcsin(np.clip(rotated[:, 2], -1.0, 1.0)))

    return l, b


def galactic_to_icrs(l_deg, b_deg):

    l = np.radians(np.asarray(l_deg, dtype=float))
    b = np.radians(np.asarray(b_deg, dtype=float))
    galactic = np.column_stack([
        np.cos(b) * np.cos(l),
        np.cos(b) * np.sin(l),
        np.sin(b)
    ])
    icrs = galactic @ ICRS_TO_GALACTIC  # transpose of the rotation
    ra = np.degrees(np.arctan2(icrs[:, 1], icrs[:, 0])) % 360.0
    dec = np.degrees(np.arcsin(np.clip(icrs[:, 2], -1.0, 1.0)))

    return ra, dec


def direction_to_ecliptic(vectors):

    vectors = np.asarray(vectors, dtype=float)
    eps = np.radians(OBLIQUITY_DEG)
    cos_e, sin_e = np.cos(eps), np.sin(eps)
    matrix = np.array([
        [1.0, 0.0, 0.0],
        [0.0, cos_e, sin_e],
        [0.0, -sin_e, cos_e]
    ])
    rotated = vectors @ matrix.T
    lon = np.degrees(np.arctan2(rotated[:, 1], rotated[:, 0])) % 360.0
    lat = np.degrees(np.arcsin(np.clip(rotated[:, 2], -1.0, 1.0)))

    return lon, lat


def angular_separation_deg(first, second):
    """Great-circle separation between unit vectors (broadcasting on rows)."""

    first = np.asarray(first, dtype=float)
    second = np.asarray(second, dtype=float)

    if first.ndim == 1:
        first = first[None, :]
    if second.ndim == 1:
        second = second[None, :]

    dots = np.clip(first @ second.T, -1.0, 1.0)

    return np.degrees(np.arccos(dots))


def cell_statistics(counts, level):
    """Count distribution of a HEALPix map, with empty cells explicit."""

    counts = np.asarray(counts, dtype=np.int64)

    if counts.ndim != 1 or counts.size == 0:
        raise ValueError("Carte HEALPix vide ou invalide.")
    if (counts < 0).any():
        raise ValueError("Effectif negatif.")

    occupied = counts[counts > 0]
    total_cells = int(counts.size)
    area = healpix_pixel_area_deg2(level)
    median_all = float(np.median(counts))
    median_occupied = float(np.median(occupied)) if occupied.size else 0.0
    max_count = int(counts.max()) if counts.size else 0

    def density(value):
        return round(float(value) / area, 6)

    return {
        "level": int(level),
        "cells": total_cells,
        "cell_area_deg2": round(float(area), 6),
        "sources": int(counts.sum()),
        "occupied_cells": int(occupied.size),
        "empty_cells": int(total_cells - occupied.size),
        "median_all_cells": median_all,
        "median_occupied_cells": median_occupied,
        "mean_occupied_cells": float(occupied.mean()) if occupied.size else None,
        "p99_all_cells": float(np.percentile(counts, 99)),
        "max": max_count,
        "contrast_max_over_median_occupied": (
            float(max_count / median_occupied) if median_occupied > 0 else None
        ),
        "contrast_max_over_median_all": (
            float(max_count / median_all) if median_all > 0 else None
        ),
        "density_max_per_deg2": density(max_count),
        "density_median_occupied_per_deg2": (
            density(median_occupied) if median_occupied > 0 else None
        ),
        "occupied_fraction": round(float(occupied.size / total_cells), 6)
    }


def cell_directions(cells, vectors):
    """Centroid direction of each occupied cell and its count.

    The direction is the normalised mean unit vector of the cell members.
    """

    cells = np.asarray(cells, dtype=np.int64)
    vectors = np.asarray(vectors, dtype=float)
    unique, inverse = np.unique(cells, return_inverse=True)
    sums = np.zeros((unique.size, 3), dtype=float)
    np.add.at(sums, inverse, vectors)
    counts = np.bincount(inverse, minlength=unique.size).astype(np.int64)
    norms = np.linalg.norm(sums, axis=1)
    norms[norms == 0] = 1.0
    directions = sums / norms[:, None]

    return unique, counts, directions


def local_negative_binomial(counts_occupied, directions, k=8, k_min=6):
    """Local background from the k nearest other occupied cells.

    Returns the neighbourhood mean, the dispersion parameter kappa (``None``
    for the Poisson limit) and the one-sided negative-binomial tail p-value
    for each occupied cell. A cell is never its own background.
    """

    counts_occupied = np.asarray(counts_occupied, dtype=float)
    directions = np.asarray(directions, dtype=float)
    n = counts_occupied.size

    if n < k_min + 1:
        return {
            "available": np.zeros(n, dtype=bool),
            "mean": np.full(n, np.nan),
            "dispersion": np.full(n, np.nan),
            "poisson_limit": np.zeros(n, dtype=bool),
            "pvalue": np.full(n, np.nan),
            "k": 0
        }

    query_k = min(int(k), n - 1)
    tree = cKDTree(directions)
    _, indices = tree.query(directions, k=query_k + 1)
    neighbours = indices[:, 1:]
    neighbour_counts = counts_occupied[neighbours]
    means = neighbour_counts.mean(axis=1)
    variances = neighbour_counts.var(axis=1, ddof=1)
    usable = means > 0

    pvalues = np.full(n, np.nan)
    kappa = np.full(n, np.nan)
    poisson_ok = np.zeros(n, dtype=bool)

    over = usable & (variances > means)
    under = usable & ~over

    if over.any():
        k_values = means[over] ** 2 / (variances[over] - means[over])
        k_values = np.maximum(k_values, 0.05)
        kappa[over] = k_values
        p_param = k_values / (k_values + means[over])
        pvalues[over] = nbinom.sf(counts_occupied[over] - 1.0,
                                  k_values, p_param)

    if under.any():
        poisson_ok[under] = True
        pvalues[under] = poisson.sf(counts_occupied[under] - 1.0,
                                    means[under])

    return {
        "available": usable,
        "mean": means,
        "dispersion": kappa,
        "poisson_limit": poisson_ok,
        "pvalue": pvalues,
        "k": query_k
    }


def benjamini_hochberg(pvalues):
    """Benjamini-Hochberg adjusted p-values (q-values), NaN ignored."""

    pvalues = np.asarray(pvalues, dtype=float)
    qvalues = np.full(pvalues.shape, np.nan)
    valid = np.isfinite(pvalues)

    if not valid.any():
        return qvalues

    values = pvalues[valid]
    order = np.argsort(values)
    ranked = values[order]
    m = ranked.size
    adjusted = ranked * m / np.arange(1, m + 1)
    adjusted = np.minimum.accumulate(adjusted[::-1])[::-1]
    adjusted = np.clip(adjusted, 0.0, 1.0)
    result = np.empty(m)
    result[order] = adjusted
    qvalues[valid] = result

    return qvalues


def detect_cells(counts, cells, directions, level, q_threshold=0.01,
                 contrast=5.0, n_min=20, k=8):
    """Primary detection rule of section 9A.2.

    An occupied cell is detected when its count reaches ``contrast`` times the
    median of occupied cells, is at least ``n_min`` and its local
    negative-binomial tail passes Benjamini-Hochberg at ``q_threshold``.
    """

    counts = np.asarray(counts, dtype=np.int64)
    occupied = counts > 0
    occupied_counts = counts[occupied]
    cells = np.asarray(cells, dtype=np.int64)
    directions = np.asarray(directions, dtype=float)
    if cells.size == counts.size:
        occupied_cells = cells[occupied]
        occupied_dirs = directions[occupied]
    elif (cells.size == occupied_counts.size
          and directions.shape[0] == occupied_counts.size
          and directions.ndim == 2):
        occupied_cells = cells
        occupied_dirs = directions
    else:
        raise ValueError(
            "cells/directions doivent suivre toutes les cellules ou les cellules occupees."
        )

    median_occupied = float(np.median(occupied_counts)) if occupied_counts.size else 0.0
    result = {
        "q_threshold": q_threshold,
        "contrast": contrast,
        "n_min": int(n_min),
        "k": int(k),
        "median_occupied": median_occupied,
        "available": False,
        "detected_cells": np.array([], dtype=np.int64),
        "detected_counts": np.array([], dtype=np.int64),
        "candidate_count": 0,
        "structure": []
    }

    if not occupied_counts.size or median_occupied <= 0:
        return result

    background = local_negative_binomial(occupied_counts, occupied_dirs, k=k)
    pvalues = background["pvalue"]
    qvalues = benjamini_hochberg(pvalues)
    contrast_mask = occupied_counts >= max(contrast * median_occupied, 1.0)
    p_mask = np.isfinite(qvalues) & (qvalues <= q_threshold)
    count_mask = occupied_counts >= n_min
    detected = contrast_mask & p_mask & count_mask

    result.update({
        "available": bool(background["available"].any()),
        "detected_cells": occupied_cells[detected],
        "detected_counts": occupied_counts[detected],
        "candidate_count": int(detected.sum()),
        "data": {
            "mean": background["mean"],
            "dispersion": background["dispersion"],
            "poisson_limit": background["poisson_limit"],
            "pvalue": pvalues,
            "qvalue": qvalues,
            "contrast_mask": contrast_mask,
            "count_mask": count_mask
        }
    })
    return result


def connected_groups(detected_cells, detected_directions, level,
                     link_factor=1.6):
    """Connected groups of detected cells (angular separation threshold)."""

    detected_cells = np.asarray(detected_cells, dtype=np.int64)
    detected_directions = np.asarray(detected_directions, dtype=float)

    if detected_cells.size == 0:
        return []

    link_deg = link_factor * np.sqrt(healpix_pixel_area_deg2(level))
    parent = list(range(detected_cells.size))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(first, second):
        root_a, root_b = find(first), find(second)
        if root_a != root_b:
            parent[root_b] = root_a

    tree = cKDTree(detected_directions)
    for first, second in tree.query_pairs(r=2.0 * np.sin(
            np.radians(link_deg) / 2.0)):
        union(first, second)

    groups = {}
    for index in range(detected_cells.size):
        groups.setdefault(find(index), []).append(index)

    return [
        {
            "members": np.array(members, dtype=int),
            "cells": detected_cells[members],
            "directions": detected_directions[members]
        }
        for members in groups.values()
    ]


def cone_mask(directions, centre_direction, radius_deg):
    """Boolean mask of directions within ``radius_deg`` of the centre."""

    directions = np.asarray(directions, dtype=float)
    centre = np.asarray(centre_direction, dtype=float)
    centre = centre / np.linalg.norm(centre)
    cos_radius = np.cos(np.radians(float(radius_deg)))
    return (directions @ centre) >= cos_radius


def adaptive_radius(directions, centre_direction, fraction, max_radius_deg=3.0):
    """Angular radius around the centre containing ``fraction`` of the sources.

    Only sources within ``max_radius_deg`` are considered. The radius is the
    smallest distance for which the cumulative share reaches the fraction.
    """

    directions = np.asarray(directions, dtype=float)
    centre = np.asarray(centre_direction, dtype=float)
    centre = centre / np.linalg.norm(centre)
    dots = np.clip(directions @ centre, -1.0, 1.0)
    distances = np.degrees(np.arccos(dots))
    inside = distances <= max_radius_deg

    if not inside.any():
        return 0.0

    sorted_distances = np.sort(distances[inside])
    index = int(np.ceil(fraction * sorted_distances.size)) - 1
    index = min(max(index, 0), sorted_distances.size - 1)

    return float(sorted_distances[index])


def pca_geometry(points):
    """Geometry of a 3-D point cloud in parsecs, heliocentric ICRS."""

    points = np.asarray(points, dtype=float)
    points = points[np.isfinite(points).all(axis=1)]

    if points.shape[0] < 3:
        raise ValueError("Au moins trois points finis sont requis.")

    centroid = points.mean(axis=0)
    covariance = np.cov(points, rowvar=False, ddof=1)
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    order = np.argsort(eigenvalues)[::-1]
    eigenvalues = eigenvalues[order]
    eigenvectors = eigenvectors[:, order]
    axis = eigenvectors[:, 0]
    if axis[np.argmax(np.abs(axis))] < 0:
        axis = -axis

    distances = np.linalg.norm(points, axis=1)
    radial_extent = float(np.percentile(distances, 95) - np.percentile(distances, 5))
    minor = points @ eigenvectors[:, 2]
    minor_extent = float(np.percentile(minor, 95) - np.percentile(minor, 5))
    elongation = (radial_extent / minor_extent) if minor_extent > 0 else None

    norm_centroid = np.linalg.norm(centroid)
    r_hat = centroid / norm_centroid if norm_centroid > 0 else centroid
    alignment = abs(float(np.dot(axis, r_hat)))

    return {
        "n": int(points.shape[0]),
        "centroid_pc": centroid,
        "covariance_pc2": covariance,
        "eigenvalues_pc2": eigenvalues,
        "eigenvectors": eigenvectors,
        "principal_axis": axis,
        "radial_extent_pc": radial_extent,
        "transverse_extent_pc": minor_extent,
        "elongation": elongation,
        "axis_ratio_sqrt_lambda": (
            float(np.sqrt(eigenvalues[0] / eigenvalues[2]))
            if eigenvalues[2] > 0 else None
        ),
        "alignment_A": alignment,
        "median_distance_pc": float(np.median(distances)),
        "distance_p05_pc": float(np.percentile(distances, 5)),
        "distance_p16_pc": float(np.percentile(distances, 16)),
        "distance_p84_pc": float(np.percentile(distances, 84)),
        "distance_p95_pc": float(np.percentile(distances, 95))
    }


def robust_geometry(points, trim=0.02):
    """Full and trimmed PCA (drop the extreme ``trim`` share in radius)."""

    points = np.asarray(points, dtype=float)
    points = points[np.isfinite(points).all(axis=1)]
    distances = np.linalg.norm(points, axis=1)

    if points.shape[0] < 10:
        return {"full": pca_geometry(points), "trimmed": None}

    low, high = np.percentile(distances, [100.0 * trim, 100.0 * (1.0 - trim)])
    keep = (distances >= low) & (distances <= high)
    trimmed = pca_geometry(points[keep]) if keep.sum() >= 3 else None

    return {"full": pca_geometry(points), "trimmed": trimmed}


def orientation_tensor(axes):
    """Mean outer product of axial unit vectors and its eigenvalues."""

    axes = np.asarray(axes, dtype=float)
    norms = np.linalg.norm(axes, axis=1)
    norms[norms == 0] = 1.0
    axes = axes / norms[:, None]
    tensor = (axes.T @ axes) / axes.shape[0]
    eigenvalues = np.linalg.eigvalsh(tensor)[::-1]
    return {"tensor": tensor, "eigenvalues": eigenvalues}


def axis_angles_to_frames(axis, centroid_direction, galactic_centre=None):
    """Angles of an axial principal direction in the three reference frames.

    Returns the alignment A, the angle between the axis and the line of sight
    (0..90 deg, axial), the direction of the axis in galactic and ecliptic
    coordinates, and the angle to the galactic-centre direction.
    """

    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    centroid = np.asarray(centroid_direction, dtype=float)
    centroid = centroid / np.linalg.norm(centroid)
    alignment = abs(float(np.dot(axis, centroid)))
    angle_los = np.degrees(np.arccos(np.clip(alignment, 0.0, 1.0)))

    galactic = axis @ ICRS_TO_GALACTIC.T
    glon = float(np.degrees(np.arctan2(galactic[1], galactic[0])) % 360.0)
    glat = float(np.degrees(np.arcsin(np.clip(galactic[2], -1.0, 1.0))))
    ecliptic = direction_to_ecliptic(axis[None, :])
    result = {
        "alignment_A": alignment,
        "angle_to_line_of_sight_deg": float(angle_los),
        "galactic_lon_deg": glon,
        "galactic_lat_deg": glat,
        "ecliptic_lon_deg": float(ecliptic[0][0]),
        "ecliptic_lat_deg": float(ecliptic[1][0])
    }
    if galactic_centre is not None:
        centre = np.asarray(galactic_centre, dtype=float)
        centre = centre / np.linalg.norm(centre)
        cos_angle = abs(float(np.dot(axis, centre)))
        result["angle_to_galactic_centre_axis_deg"] = float(
            np.degrees(np.arccos(np.clip(cos_angle, 0.0, 1.0)))
        )
    return result


def cliffs_delta(first, second):
    """Cliff's delta effect size in [-1, 1], NaNs ignored."""

    first = np.asarray(first, dtype=float)
    second = np.asarray(second, dtype=float)
    first = first[np.isfinite(first)]
    second = second[np.isfinite(second)]

    if first.size == 0 or second.size == 0:
        return None

    statistic, _ = mannwhitneyu(first, second, alternative="two-sided")
    return float(2.0 * statistic / (first.size * second.size) - 1.0)


def sector_blocks(directions, centre_direction, sector_count):
    """Angular sectors around a centre in the tangent plane (block ids)."""

    directions = np.asarray(directions, dtype=float)
    centre = np.asarray(centre_direction, dtype=float)
    centre = centre / np.linalg.norm(centre)

    # Local tangent basis at the centre.
    ra = np.arctan2(centre[1], centre[0])
    dec = np.arcsin(np.clip(centre[2], -1.0, 1.0))
    east = np.array([-np.sin(ra), np.cos(ra), 0.0])
    north = np.array([
        -np.sin(dec) * np.cos(ra), -np.sin(dec) * np.sin(ra), np.cos(dec)
    ])
    x = directions @ east
    y = directions @ north
    angle = np.arctan2(y, x)
    blocks = np.floor((angle + np.pi) / (2.0 * np.pi) * sector_count).astype(int)
    return np.clip(blocks, 0, sector_count - 1)


def block_bootstrap_geometry(points, directions, centroid_direction,
                             sector_count=8, iterations=100, seed=0):
    """Block bootstrap of A and elongation over angular sectors."""

    points = np.asarray(points, dtype=float)
    directions = np.asarray(directions, dtype=float)
    finite = np.isfinite(points).all(axis=1)
    points = points[finite]
    directions = directions[finite]
    blocks = sector_blocks(directions, centroid_direction, sector_count)
    unique_blocks = np.unique(blocks)
    members = [np.flatnonzero(blocks == block) for block in unique_blocks]

    if len(members) < 2 or points.shape[0] < 10:
        return None

    rng = np.random.default_rng(seed)
    alignments = []
    elongations = []

    for _ in range(int(iterations)):
        chosen = rng.integers(0, len(members), size=len(members))
        indices = np.concatenate([members[index] for index in chosen])
        if indices.size < 6:
            continue
        try:
            geometry = pca_geometry(points[indices])
        except ValueError:
            continue
        alignments.append(geometry["alignment_A"])
        if geometry["elongation"] is not None:
            elongations.append(geometry["elongation"])

    def interval(values):
        if not values:
            return None
        values = np.asarray(values, dtype=float)
        return {
            "p05": float(np.percentile(values, 5)),
            "p50": float(np.percentile(values, 50)),
            "p95": float(np.percentile(values, 95)),
            "iterations": int(values.size)
        }

    return {
        "sector_count": int(sector_count),
        "iterations": int(iterations),
        "alignment_A": interval(alignments),
        "elongation": interval(elongations)
    }


def bootstrap_median_difference(first, second, blocks_first, blocks_second,
                                iterations=100, seed=0):
    """Block bootstrap CI of median(first) - median(second)."""

    first = np.asarray(first, dtype=float)
    second = np.asarray(second, dtype=float)
    blocks_first = np.asarray(blocks_first)
    blocks_second = np.asarray(blocks_second)

    valid_first = np.isfinite(first)
    valid_second = np.isfinite(second)
    first = first[valid_first]
    second = second[valid_second]
    blocks_first = blocks_first[valid_first]
    blocks_second = blocks_second[valid_second]

    if first.size == 0 or second.size == 0:
        return {"difference": None, "p05": None, "p95": None, "iterations": 0}

    difference = float(np.median(first) - np.median(second))
    groups_first = [np.flatnonzero(blocks_first == block)
                    for block in np.unique(blocks_first)]
    groups_second = [np.flatnonzero(blocks_second == block)
                     for block in np.unique(blocks_second)]

    if len(groups_first) < 2 or len(groups_second) < 2:
        return {"difference": difference, "p05": None, "p95": None,
                "iterations": 0}

    rng = np.random.default_rng(seed)
    samples = []
    for _ in range(int(iterations)):
        pick_first = rng.integers(0, len(groups_first), size=len(groups_first))
        pick_second = rng.integers(0, len(groups_second), size=len(groups_second))
        values_first = np.concatenate([groups_first[i] for i in pick_first])
        values_second = np.concatenate([groups_second[i] for i in pick_second])
        samples.append(float(np.median(first[values_first])
                             - np.median(second[values_second])))

    samples = np.asarray(samples)
    return {
        "difference": difference,
        "p05": float(np.percentile(samples, 5)),
        "p95": float(np.percentile(samples, 95)),
        "iterations": int(samples.size)
    }


def uniform_sky_directions(count, rng):
    """Isotropic directions on the sphere; returns unit vectors and ra/dec."""

    z = rng.uniform(-1.0, 1.0, size=int(count))
    phi = rng.uniform(0.0, 2.0 * np.pi, size=int(count))
    radial = np.sqrt(np.maximum(0.0, 1.0 - z * z))
    vectors = np.column_stack([radial * np.cos(phi), radial * np.sin(phi), z])

    return vectors


def galactic_gradient_directions(count, rng, scale_deg=6.0):
    """Isotropic proposal weighted by exp(-|b| / scale) in galactic latitude."""

    accepted = []
    total = 0
    while sum(len(block) for block in accepted) < count:
        proposal = uniform_sky_directions(max(count, 10000), rng)
        _, b = direction_to_galactic(proposal)
        probability = np.exp(-np.abs(b) / scale_deg)
        keep = rng.uniform(0.0, 1.0, size=proposal.shape[0]) < probability
        accepted.append(proposal[keep])
        total += proposal.shape[0]
        if total > 50 * count:
            break
    vectors = np.concatenate(accepted)[:count]
    return vectors


def sample_cone_points(distance_samples, radius_deg, rng, centre=None):
    """Points inside a spherical cap with sampled distances.

    If ``centre`` is None the cone axis is the +z direction. Returns the 3-D
    heliocentric positions and the unit direction of the centre.
    """

    distances = np.asarray(distance_samples, dtype=float)
    distances = distances[np.isfinite(distances)]
    if distances.size == 0:
        raise ValueError("Echantillon de distances vide.")

    if centre is None:
        centre = np.array([0.0, 0.0, 1.0])
    centre = np.asarray(centre, dtype=float)
    centre = centre / np.linalg.norm(centre)

    count = distances.size
    cos_max = np.cos(np.radians(float(radius_deg)))
    cos_theta = rng.uniform(cos_max, 1.0, size=count)
    sin_theta = np.sqrt(np.maximum(0.0, 1.0 - cos_theta ** 2))
    azimuth = rng.uniform(0.0, 2.0 * np.pi, size=count)
    local = np.column_stack([
        sin_theta * np.cos(azimuth),
        sin_theta * np.sin(azimuth),
        cos_theta
    ])

    # Rotation taking the +z axis onto the centre direction.
    z_axis = np.array([0.0, 0.0, 1.0])
    if np.allclose(centre, z_axis):
        rotation = np.eye(3)
    elif np.allclose(centre, -z_axis):
        rotation = np.diag([1.0, -1.0, -1.0])
    else:
        v = np.cross(z_axis, centre)
        c = float(np.dot(z_axis, centre))
        s = float(np.linalg.norm(v))
        vx = np.array([
            [0.0, -v[2], v[1]],
            [v[2], 0.0, -v[0]],
            [-v[1], v[0], 0.0]
        ])
        rotation = np.eye(3) + vx + vx @ vx * ((1.0 - c) / (s * s))

    directions = local @ rotation.T
    positions = directions * distances[:, None]

    return positions, centre
