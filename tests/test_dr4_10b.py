"""Tests hors ligne de DR4-10-B (src/science/dr4_10b.py et outils associes).

Toutes les donnees sont synthetiques et vivent dans tmp_path : aucun test ne
lit le catalogue reel, n'ecrit dans le dossier de donnees ni n'accede au
reseau.
"""

from pathlib import Path

import numpy as np
import pytest
from scipy.stats import mannwhitneyu

import src.science.dr4_10b as dr
from tools.dr4_10b_analysis import (
    colour_ramp,
    map_raster,
    sha256_file,
    write_png
)
from tools.dr4_10b_synthetic import calibration_grid, directions_to_radec

ROOT = Path(__file__).resolve().parents[1]


def test_healpix_areas_and_cell_counts():
    for level in (0, 4, 5, 6, 7, 12):
        area = dr.healpix_pixel_area_deg2(level)
        assert dr.healpix_cell_count(level) * area == pytest.approx(
            4.0 * np.pi * (180.0 / np.pi) ** 2, rel=1e-9
        )
    assert dr.healpix_pixel_area_sr(0) == pytest.approx(np.pi / 3.0)
    assert dr.healpix_pixel_area_sr(5) * 12288 == pytest.approx(4.0 * np.pi)
    assert dr.healpix_pixel_area_deg2(5) == pytest.approx(3.3572, abs=1e-4)
    assert dr.healpix_cell_count(4) == 3072
    assert dr.healpix_cell_count(12) == 201326592


def test_healpix_invalid_level():
    for level in (-1, 13, 1.5, True):
        with pytest.raises(ValueError):
            dr.healpix_pixel_area_deg2(level)
        with pytest.raises(ValueError):
            dr.ang2pix_nest(10.0, 20.0, level)


def test_ang2pix_refinement_property():
    rng = np.random.default_rng(11)
    vectors = dr.uniform_sky_directions(500, rng)
    ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
    dec = np.degrees(np.arcsin(vectors[:, 2]))
    previous = dr.ang2pix_nest(ra, dec, 0)
    previous_level = 0
    assert previous.min() >= 0
    assert previous.max() < 12
    for level in (1, 2, 4, 5, 7, 9):
        cells = dr.ang2pix_nest(ra, dec, level)
        assert cells.min() >= 0
        assert cells.max() < dr.healpix_cell_count(level)
        assert np.all(cells // 4 ** (level - previous_level) == previous)
        previous = cells
        previous_level = level


def test_ang2pix_shape_and_reproducibility():
    cells = dr.ang2pix_nest(np.array([0.0, 90.0, 180.0, 270.0]),
                            np.array([0.0, -89.9, 89.9, 45.0]), 5)
    assert cells.shape == (4,)
    assert np.array_equal(cells, dr.ang2pix_nest(
        np.array([0.0, 90.0, 180.0, 270.0]),
        np.array([0.0, -89.9, 89.9, 45.0]), 5))
    with pytest.raises(ValueError):
        dr.ang2pix_nest(np.array([0.0]), np.array([0.0, 1.0]), 5)


def test_source_id_cell_control_and_disagreement():
    rng = np.random.default_rng(12)
    vectors = dr.uniform_sky_directions(200, rng)
    ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
    dec = np.degrees(np.arcsin(vectors[:, 2]))
    cell12 = dr.ang2pix_nest(ra, dec, 12)
    source_id = (cell12.astype(np.int64) << 35) + np.arange(200, dtype=np.int64)
    for level in (4, 5, 6, 7, 12):
        encoded = dr.healpix_from_source_id(source_id, level)
        measured = dr.ang2pix_nest(ra, dec, level)
        assert np.array_equal(encoded, measured)
        assert dr.compare_cells(measured, encoded)["different"] == 0
    perturbed = dr.healpix_from_source_id(source_id, 5).copy()
    perturbed[0] = (perturbed[0] + 1) % dr.healpix_cell_count(5)
    comparison = dr.compare_cells(dr.healpix_from_source_id(source_id, 5),
                                  perturbed)
    assert comparison["different"] == 1
    assert comparison["agreement"] == pytest.approx(199 / 200, abs=1e-6)
    with pytest.raises(ValueError):
        dr.compare_cells(np.zeros(3, dtype=int), np.zeros(4, dtype=int))
    with pytest.raises(ValueError):
        dr.healpix_from_source_id(np.array([-1]), 5)


def test_coordinate_transforms_galactic_equatorial_ecliptic():
    l, b = dr.icrs_to_galactic(np.array([266.4051]), np.array([-28.9362]))
    assert (l[0] + 180.0) % 360.0 - 180.0 == pytest.approx(0.0, abs=0.01)
    assert b[0] == pytest.approx(0.0, abs=0.01)
    l, b = dr.icrs_to_galactic(np.array([192.85948]), np.array([27.12825]))
    assert b[0] == pytest.approx(90.0, abs=0.01)
    rng = np.random.default_rng(13)
    vectors = dr.uniform_sky_directions(100, rng)
    l, b = dr.direction_to_galactic(vectors)
    ra, dec = dr.galactic_to_icrs(l, b)
    back = dr.unit_vectors(ra, dec)
    assert np.allclose(back, vectors, atol=1e-10)
    lon, lat = dr.direction_to_ecliptic(np.array([[1.0, 0.0, 0.0]]))
    assert lon[0] == pytest.approx(0.0, abs=1e-9)
    assert lat[0] == pytest.approx(0.0, abs=1e-9)
    lon, lat = dr.direction_to_ecliptic(np.array([[0.0, 0.0, 1.0]]))
    assert lon[0] == pytest.approx(90.0, abs=1e-6)
    assert lat[0] == pytest.approx(90.0 - dr.OBLIQUITY_DEG, abs=1e-6)


def test_angular_separation():
    separation = dr.angular_separation_deg(
        np.array([1.0, 0.0, 0.0]), np.array([[1.0, 0.0, 0.0],
                                              [0.0, 1.0, 0.0]])
    )
    assert separation[0, 0] == pytest.approx(0.0, abs=1e-6)
    assert separation[0, 1] == pytest.approx(90.0, abs=1e-6)


def test_cell_statistics_empty_and_median_distinction():
    counts = np.array([0, 0, 0, 1, 2, 80], dtype=int)
    statistics = dr.cell_statistics(counts, 1)
    assert statistics["cells"] == 6
    assert statistics["occupied_cells"] == 3
    assert statistics["empty_cells"] == 3
    assert statistics["median_all_cells"] == pytest.approx(0.5)
    assert statistics["median_occupied_cells"] == 2.0
    assert statistics["max"] == 80
    assert statistics["contrast_max_over_median_occupied"] == pytest.approx(40.0)
    assert statistics["contrast_max_over_median_all"] == pytest.approx(160.0)
    assert statistics["density_max_per_deg2"] == pytest.approx(
        80.0 / dr.healpix_pixel_area_deg2(1), abs=1e-6
    )
    empty = dr.cell_statistics(np.zeros(6, dtype=int), 1)
    assert empty["occupied_cells"] == 0
    assert empty["median_occupied_cells"] == 0.0
    assert empty["contrast_max_over_median_occupied"] is None
    with pytest.raises(ValueError):
        dr.cell_statistics(np.array([-1, 0]), 1)


def test_cell_directions_centroid():
    cells = np.array([1, 1, 2, 2, 1])
    vectors = np.array([[1.0, 0.0, 0.0], [1.0, 0.0, 0.0],
                        [0.0, 1.0, 0.0], [0.0, 1.0, 0.0],
                        [1.0, 0.0, 0.0]])
    unique, counts, directions = dr.cell_directions(cells, vectors)
    assert list(unique) == [1, 2]
    assert list(counts) == [3, 2]
    assert np.allclose(directions[0], [1.0, 0.0, 0.0])
    assert np.allclose(directions[1], [0.0, 1.0, 0.0])


def test_local_negative_binomial_detects_excess_and_excludes_self():
    rng = np.random.default_rng(14)
    vectors = dr.uniform_sky_directions(400, rng)
    counts = rng.poisson(30, size=400).astype(float)
    background = dr.local_negative_binomial(counts, vectors, k=8)
    assert background["available"].all()
    means = background["mean"]
    assert np.all(means > 0)
    # The cell itself is not part of its own neighbourhood.
    tree_index = np.argsort(vectors[:, 2])
    for position in tree_index[:5]:
        neighbours = np.argsort(
            -vectors[position] @ vectors.T
        )[:9]
        assert position not in neighbours[1:]
        assert means[position] == pytest.approx(counts[neighbours[1:]].mean())
    counts[0] = 500
    background = dr.local_negative_binomial(counts, vectors, k=8)
    assert background["pvalue"][0] < 1e-6


def test_local_negative_binomial_underdispersion_and_small_samples():
    rng = np.random.default_rng(15)
    vectors = dr.uniform_sky_directions(50, rng)
    counts = np.full(50, 10.0)
    background = dr.local_negative_binomial(counts, vectors, k=8)
    assert background["poisson_limit"].all()
    assert np.all(background["dispersion"] != background["dispersion"])  # NaN
    few = dr.local_negative_binomial(counts[:4], vectors[:4], k=8)
    assert not few["available"].any()
    assert np.isnan(few["pvalue"]).all()
    noisy = np.full(50, 10.0)
    noisy[::2] = 40.0
    background = dr.local_negative_binomial(noisy, vectors, k=8)
    assert np.nanmax(background["dispersion"]) >= 0.05


def test_benjamini_hochberg():
    pvalues = np.array([0.001, 0.01, 0.02, 0.5, np.nan])
    qvalues = dr.benjamini_hochberg(pvalues)
    assert qvalues[0] == pytest.approx(0.004)
    assert qvalues[1] == pytest.approx(0.02)
    assert qvalues[2] == pytest.approx(0.0266667, rel=1e-5)
    assert qvalues[3] == pytest.approx(0.5)
    assert np.isnan(qvalues[4])
    assert np.all(qvalues[:4] >= pvalues[:4])
    assert np.isnan(dr.benjamini_hochberg(np.array([np.nan]))).all()


def test_detect_cells_low_counts_and_empty_cells():
    counts = np.zeros(24 * 4 ** 2, dtype=int)
    counts[[0, 5, 9]] = [1, 2, 1]
    cells = np.array([0, 5, 9])
    directions = dr.uniform_sky_directions(3, np.random.default_rng(16))
    result = dr.detect_cells(counts, cells, directions, 2, q_threshold=0.05,
                             contrast=5.0, n_min=10, k=8)
    assert result["detected_cells"].size == 0
    assert result["median_occupied"] == 1.0
    assert not result["data"]["count_mask"].any()
    zero = dr.detect_cells(np.zeros(96, dtype=int), np.array([], dtype=int),
                           np.empty((0, 3)), 2)
    assert zero["detected_cells"].size == 0
    assert zero["available"] is False


def test_detect_cells_zero_median():
    counts = np.zeros(24 * 4 ** 2, dtype=int)
    counts[0] = 5
    result = dr.detect_cells(counts, np.array([0]),
                             np.array([[1.0, 0.0, 0.0]]), 2,
                             contrast=5.0, n_min=1)
    assert result["detected_cells"].size == 0
    assert result["median_occupied"] == 5.0


def test_detect_cells_injected_cluster():
    rng = np.random.default_rng(17)
    level = 5
    total_cells = dr.healpix_cell_count(level)
    vectors = dr.uniform_sky_directions(200_000, rng)
    ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
    dec = np.degrees(np.arcsin(vectors[:, 2]))
    cells = dr.ang2pix_nest(ra, dec, level)
    counts = np.bincount(cells, minlength=total_cells)
    unique, occupied_counts, directions = dr.cell_directions(cells, vectors)
    result = dr.detect_cells(counts, unique, directions, level,
                             q_threshold=0.05, contrast=5.0, n_min=10, k=8)
    assert result["detected_cells"].size == 0
    target = int(unique[np.argmax(occupied_counts)])
    counts[target] += 5000
    result = dr.detect_cells(counts, unique, directions, level,
                             q_threshold=0.05, contrast=5.0, n_min=10, k=8)
    assert target in set(int(cell) for cell in result["detected_cells"])
    assert int(result["detected_counts"][
        list(result["detected_cells"]).index(target)
    ]) >= 5000


def test_detect_cells_false_positive_rate_null():
    rng = np.random.default_rng(18)
    level = 3
    total_cells = dr.healpix_cell_count(level)
    for _ in range(6):
        vectors = dr.uniform_sky_directions(60_000, rng)
        ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
        dec = np.degrees(np.arcsin(vectors[:, 2]))
        cells = dr.ang2pix_nest(ra, dec, level)
        counts = np.bincount(cells, minlength=total_cells)
        unique, occupied_counts, directions = dr.cell_directions(cells, vectors)
        result = dr.detect_cells(counts, unique, directions, level,
                                 q_threshold=0.05, contrast=5.0, n_min=10, k=8)
        assert result["detected_cells"].size == 0


def test_connected_groups_separates_and_links():
    rng = np.random.default_rng(19)
    cells = np.array([0, 1, 2, 5000, 5001], dtype=np.int64)
    vectors = np.zeros((5, 3))
    vectors[0] = [1.0, 0.0, 0.0]
    vectors[1] = dr.unit_vectors(np.array([2.5]), np.array([0.0]))[0]
    vectors[2] = dr.unit_vectors(np.array([5.0]), np.array([0.0]))[0]
    vectors[3] = [0.0, 1.0, 0.0]
    vectors[4] = dr.unit_vectors(np.array([90.0]), np.array([2.5]))[0]
    groups = dr.connected_groups(cells, vectors, 5)
    assert len(groups) == 2
    sizes = sorted(len(group["cells"]) for group in groups)
    assert sizes == [2, 3]
    assert dr.connected_groups(np.array([], dtype=int),
                               np.empty((0, 3)), 5) == []


def test_cone_mask_and_adaptive_radius():
    vectors = np.array([
        [1.0, 0.0, 0.0],
        dr.unit_vectors(np.array([1.0]), np.array([0.0]))[0],
        dr.unit_vectors(np.array([5.0]), np.array([0.0]))[0]
    ])
    mask = dr.cone_mask(vectors, np.array([1.0, 0.0, 0.0]), 2.0)
    assert list(mask) == [True, True, False]
    assert dr.adaptive_radius(vectors, np.array([1.0, 0.0, 0.0]), 0.5) == \
        pytest.approx(0.0)
    assert dr.adaptive_radius(vectors, np.array([1.0, 0.0, 0.0]), 1.0) == \
        pytest.approx(1.0)
    assert dr.adaptive_radius(vectors, np.array([0.0, 1.0, 0.0]), 0.5,
                              max_radius_deg=1.0) == 0.0


def test_cone_geometry_mechanical_alignment():
    rng = np.random.default_rng(20)
    distances = rng.uniform(5.0, 90.0, size=800)
    centre = dr.uniform_sky_directions(1, rng)[0]
    points, axis = dr.sample_cone_points(distances, 1.0, rng, centre=centre)
    assert np.allclose(axis, centre)
    geometry = dr.pca_geometry(points)
    assert geometry["alignment_A"] > 0.99
    assert geometry["elongation"] > 5.0
    distances = np.linalg.norm(points, axis=1)
    assert distances.min() >= 5.0 - 1e-9
    transverse = rng.normal(0.0, 2.0, size=(800, 3)) + 30.0 * centre
    geometry = dr.pca_geometry(transverse)
    assert geometry["alignment_A"] < 0.99


def test_pca_covariance_and_axes():
    rng = np.random.default_rng(21)
    t = rng.uniform(-10.0, 10.0, size=500)
    points = np.column_stack([t, 0.1 * rng.normal(size=500),
                              0.1 * rng.normal(size=500)]) + [1.0, 2.0, 3.0]
    geometry = dr.pca_geometry(points)
    covariance = geometry["covariance_pc2"]
    assert np.allclose(covariance, covariance.T)
    eigenvalues = geometry["eigenvalues_pc2"]
    assert eigenvalues[0] >= eigenvalues[1] >= eigenvalues[2] >= 0
    assert np.allclose(np.linalg.eigvalsh(covariance),
                       np.sort(eigenvalues))
    axis = geometry["principal_axis"]
    assert abs(float(np.dot(axis, [1.0, 0.0, 0.0]))) > 0.99
    assert np.dot(axis, axis) == pytest.approx(1.0)
    assert geometry["axis_ratio_sqrt_lambda"] > 10
    assert geometry["elongation"] > 10
    assert geometry["radial_extent_pc"] > geometry["transverse_extent_pc"]
    assert 0.0 <= geometry["alignment_A"] <= 1.0


def test_pca_small_n_and_robust_geometry():
    with pytest.raises(ValueError):
        dr.pca_geometry(np.zeros((2, 3)) + [1.0, 2.0, 3.0])
    rng = np.random.default_rng(22)
    t = rng.uniform(5.0, 90.0, size=400)
    points = np.column_stack([np.zeros(400), np.zeros(400), t])
    points[:4] = [[0.0, 0.0, 5000.0 + index] for index in range(4)]
    robust = dr.robust_geometry(points, trim=0.02)
    assert (robust["trimmed"]["eigenvalues_pc2"][0]
            < 0.1 * robust["full"]["eigenvalues_pc2"][0])
    assert robust["trimmed"]["alignment_A"] > 0.999
    small = dr.robust_geometry(points[:5])
    assert small["trimmed"] is None


def test_axis_alignment_sign_invariant_and_frames():
    axis = np.array([0.3, -0.5, 0.8])
    axis = axis / np.linalg.norm(axis)
    centroid = np.array([1.0, 0.0, 0.0])
    first = dr.axis_angles_to_frames(axis, centroid)
    second = dr.axis_angles_to_frames(-axis, centroid)
    assert first["alignment_A"] == pytest.approx(second["alignment_A"])
    assert first["alignment_A"] == pytest.approx(abs(axis[0]))
    assert first["angle_to_line_of_sight_deg"] == pytest.approx(
        np.degrees(np.arccos(abs(axis[0])))
    )
    assert 0 <= first["galactic_lon_deg"] < 360
    assert -90 <= first["galactic_lat_deg"] <= 90
    assert 0 <= first["ecliptic_lon_deg"] < 360
    centred = dr.axis_angles_to_frames(axis, centroid,
                                       galactic_centre=centroid)
    assert "angle_to_galactic_centre_axis_deg" in centred


def test_orientation_tensor():
    axes = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0],
                     [1.0, 0.0, 0.0]])
    result = dr.orientation_tensor(axes)
    assert np.allclose(result["tensor"], np.diag([1.0, 0.0, 0.0]))
    assert np.allclose(result["eigenvalues"], [1.0, 0.0, 0.0])
    isotropic = np.vstack([np.eye(3), -np.eye(3)])
    eigenvalues = dr.orientation_tensor(isotropic)["eigenvalues"]
    assert np.allclose(eigenvalues, [1 / 3, 1 / 3, 1 / 3], atol=1e-9)


def test_cliffs_delta():
    first = np.array([10.0, 11.0, 12.0, np.nan])
    second = np.array([1.0, 2.0, 3.0])
    assert dr.cliffs_delta(first, second) == pytest.approx(1.0)
    assert dr.cliffs_delta(second, first) == pytest.approx(-1.0)
    assert dr.cliffs_delta(second, second) == pytest.approx(0.0)
    assert dr.cliffs_delta(np.array([np.nan]), second) is None
    statistic = mannwhitneyu(first[np.isfinite(first)], second).statistic
    assert statistic == pytest.approx(9.0)


def test_sector_blocks_and_bootstrap_geometry():
    rng = np.random.default_rng(23)
    points = rng.normal(size=(200, 3)) * [0.2, 0.2, 10.0]
    directions = points / np.linalg.norm(points, axis=1, keepdims=True)
    centre = np.array([0.0, 0.0, 1.0])
    blocks = dr.sector_blocks(directions, centre, 8)
    assert blocks.min() >= 0 and blocks.max() <= 7
    assert len(np.unique(blocks)) == 8
    first = dr.block_bootstrap_geometry(points, directions, centre,
                                        sector_count=8, iterations=20,
                                        seed=5)
    second = dr.block_bootstrap_geometry(points, directions, centre,
                                         sector_count=8, iterations=20,
                                         seed=5)
    assert first == second
    assert first["alignment_A"]["p05"] <= first["alignment_A"]["p50"]
    assert first["alignment_A"]["p95"] <= 1.0
    assert dr.block_bootstrap_geometry(points[:5], directions[:5], centre) is None


def test_bootstrap_median_difference_interval():
    rng = np.random.default_rng(24)
    first = rng.normal(10.0, 1.0, size=600)
    second = rng.normal(9.0, 1.0, size=500)
    blocks_first = np.arange(600) % 8
    blocks_second = np.arange(500) % 8
    result = dr.bootstrap_median_difference(first, second, blocks_first,
                                            blocks_second, iterations=50,
                                            seed=3)
    assert result["difference"] == pytest.approx(
        np.median(first) - np.median(second)
    )
    assert result["p05"] <= result["difference"] <= result["p95"]
    assert result["p05"] > 0
    again = dr.bootstrap_median_difference(first, second, blocks_first,
                                           blocks_second, iterations=50,
                                           seed=3)
    assert again == result
    empty = dr.bootstrap_median_difference(np.array([]), second,
                                           np.array([]), blocks_second)
    assert empty["difference"] is None


def test_uniform_and_gradient_directions():
    rng = np.random.default_rng(25)
    vectors = dr.uniform_sky_directions(20_000, rng)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0)
    assert np.abs(vectors.mean(axis=0)).max() < 0.03
    gradient = dr.galactic_gradient_directions(20_000, rng, scale_deg=6.0)
    _, b_uniform = dr.direction_to_galactic(vectors)
    _, b_gradient = dr.direction_to_galactic(gradient)
    assert np.median(np.abs(b_gradient)) < np.median(np.abs(b_uniform))
    assert np.allclose(np.linalg.norm(gradient, axis=1), 1.0)


def test_measured_healpix_vs_source_id_roundtrip():
    rng = np.random.default_rng(26)
    vectors = dr.uniform_sky_directions(1000, rng)
    ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
    dec = np.degrees(np.arcsin(vectors[:, 2]))
    cell12 = dr.ang2pix_nest(ra, dec, 12)
    source_id = (cell12.astype(np.int64) << 35) + np.arange(1000, dtype=np.int64)
    measured = dr.ang2pix_nest(ra, dec, 5)
    encoded = dr.healpix_from_source_id(source_id, 5)
    comparison = dr.compare_cells(measured, encoded)
    assert comparison["sources"] == 1000
    assert comparison["agreement"] == 1.0


def test_analysis_helpers_png_and_ramp(tmp_path):
    image = colour_ramp(np.array([[0, 1, 10, 100000]]), 100.0)
    assert image.shape == (1, 4, 3)
    assert image.dtype == np.uint8
    assert tuple(image[0, 0]) == (5, 7, 13)
    assert int(image[0, 3].astype(int).sum()) >= int(image[0, 1].astype(int).sum())
    path = tmp_path / "test.png"
    write_png(path, np.zeros((4, 6, 3), dtype=np.uint8))
    payload = path.read_bytes()
    assert payload[:8] == b"\x89PNG\r\n\x1a\n"
    assert payload[12:16] == b"IHDR"
    assert int.from_bytes(payload[16:20], "big") == 6
    assert int.from_bytes(payload[20:24], "big") == 4
    assert sha256_file(path) == sha256_file(path)
    counts = np.full(12, 7.0)
    raster = map_raster(counts, 0, "galactic", width=4, height=2)
    assert raster.shape == (2, 4)
    assert np.all(raster == 7.0)
    raster = map_raster(counts, 0, "equatorial", width=4, height=2)
    assert np.all(raster == 7.0)
    ra, dec = directions_to_radec(np.array([[1.0, 0.0, 0.0],
                                            [0.0, 0.0, 1.0]]))
    assert ra[0] == pytest.approx(0.0)
    assert dec[1] == pytest.approx(90.0)


def test_calibration_grid_selects_pass_and_rejects():
    def null_maps(qvalue, count):
        entry = {
            "cells": np.array([0, 1]),
            "counts": np.array([count, 12]),
            "qvalue": np.array([qvalue, 0.9]),
            "median_occupied": 10.0
        }
        return {"isotropic": [entry], "gradient": [entry]}

    grid, best = calibration_grid(null_maps(0.9, 100))
    assert best is not None
    assert best["q"] == pytest.approx(0.05)
    assert best["n_min"] == 10
    assert any(row["passes_fpr_target"] for row in grid)
    failing_grid, failed = calibration_grid(null_maps(1e-9, 100))
    assert failed is None
    assert not any(row["passes_fpr_target"] for row in failing_grid)


def test_dr4_10b_code_has_no_personal_path():
    for relative in ("tools/dr4_10b_analysis.py", "tools/dr4_10b_synthetic.py",
                     "src/science/dr4_10b.py"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        for forbidden in ("C:\\GAIA_Data", "C:/GAIA_Data", "C:\\Users",
                          "C:/Users", "OneDrive"):
            assert forbidden not in text, (relative, forbidden)
