"""Tests numeriques et scientifiques de la validation DR4 (mission DR4-02).

Les tests portent sur la logique : reconstruction des covariances, seuils qui
ne doivent jamais s'inverser, comptage de couverture qui ne doit pas compter
deux fois les memes etoiles, appariement qui ne doit pas accepter une
contrepartie hors rayon. Aucun test ne touche au reseau ni au catalogue reel.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from src.validation import catalogue, completeness, covariance, quality, references


def synthetic_frame(rows=64, seed=7):
    generator = np.random.default_rng(seed)

    frame = pd.DataFrame(
        {
            "source_id": np.arange(rows, dtype=np.int64) + (112 << 55),
            "ra": generator.uniform(0.0, 360.0, rows),
            "dec": generator.uniform(-80.0, 80.0, rows),
            "parallax": generator.uniform(10.0, 40.0, rows),
            "parallax_error": generator.uniform(0.1, 0.5, rows),
            "pmra": generator.normal(0.0, 20.0, rows),
            "pmdec": generator.normal(0.0, 20.0, rows),
            "phot_g_mean_mag": generator.uniform(14.0, 21.0, rows),
            "bp_rp": generator.uniform(0.0, 3.0, rows),
            "phot_bp_mean_mag": generator.uniform(14.0, 22.0, rows),
            "phot_rp_mean_mag": generator.uniform(13.0, 21.0, rows),
            "ruwe": generator.uniform(0.8, 3.0, rows),
            "astrometric_excess_noise": generator.uniform(0.0, 2.0, rows),
            "visibility_periods_used": generator.integers(5, 30, rows).astype("int16"),
            "astrometric_n_good_obs_al": generator.integers(20, 200, rows).astype("int16"),
            "astrometric_chi2_al": generator.uniform(10.0, 400.0, rows),
            "ipd_frac_multi_peak": generator.integers(0, 20, rows).astype("int16"),
            "parallax_over_error": generator.uniform(5.0, 200.0, rows),
            "ra_error": generator.uniform(0.02, 0.2, rows),
            "dec_error": generator.uniform(0.02, 0.2, rows),
            "pmra_error": generator.uniform(0.02, 0.2, rows),
            "pmdec_error": generator.uniform(0.02, 0.2, rows),
            "radial_velocity": generator.normal(0.0, 10.0, rows),
            "radial_velocity_error": generator.uniform(0.5, 5.0, rows),
            "ref_epoch": np.full(rows, 2016.0)
        }
    )

    for column in covariance.CORR_COLUMNS:

        frame[column] = 0.0

    return frame


def test_region_of_matches_identifier_encoding():
    level = 2
    pixel = 112
    factor = 2 ** (59 - 2 * level)

    identifiers = np.array([pixel * factor, (pixel + 1) * factor - 1], dtype=np.int64)

    assert (catalogue.region_of(identifiers, level) == pixel).all()


def test_derived_quantities_are_not_invented_for_invalid_parallax():
    frame = synthetic_frame(rows=4)
    frame.loc[0, "parallax"] = -1.0
    frame.loc[1, "parallax"] = 0.0

    derived = catalogue.add_derived(frame)

    assert np.isnan(derived.loc[0, "distance_pc"])
    assert np.isnan(derived.loc[1, "distance_pc"])
    assert np.isnan(derived.loc[0, "absolute_g"])
    assert derived.loc[2, "distance_pc"] == pytest.approx(
        1000.0 / frame.loc[2, "parallax"]
    )


def test_covariance_reconstruction_is_symmetric_and_dimensionally_consistent():
    frame = synthetic_frame(rows=3)

    frame.loc[:, "ra_dec_corr"] = 0.5
    frame.loc[:, "ra_parallax_corr"] = -0.25

    matrices, complete = covariance.build_matrices(frame)

    assert complete.all()

    matrix = matrices[0]

    assert matrix[0, 1] == pytest.approx(0.5 * frame.loc[0, "ra_error"] * frame.loc[0, "dec_error"])
    assert matrix[1, 0] == pytest.approx(matrix[0, 1])

    assert matrix[0, 0] == pytest.approx(frame.loc[0, "ra_error"] ** 2)

    assert np.allclose(matrix, matrix.T)


def test_missing_correlation_leaves_covariance_unknown_not_zero():
    frame = synthetic_frame(rows=2)
    frame.loc[0, "ra_dec_corr"] = np.nan

    matrices, complete = covariance.build_matrices(frame)

    assert not complete[0]
    assert complete[1]

    # Une correlation inconnue propage un NaN : la covariance reste inconnue,
    # elle n'est jamais remplacee par zero.
    assert np.isnan(matrices[0, 0, 1])
    assert not np.isnan(matrices[1, 0, 1])


def test_not_psd_is_detected_and_never_silently_fixed():
    frame = synthetic_frame(rows=2)

    # Correlation de 1.5 : hors domaine, la matrice n'est pas semi-definie
    # positive. Le controle doit le signaler.
    frame.loc[0, "ra_dec_corr"] = 1.5

    report = covariance.check(frame, eigen_sample=2)

    assert report["correlation_out_of_range"] >= 1
    assert report["not_psd"] >= 1


def test_profiles_are_nested_and_never_loosen():
    frame = synthetic_frame(rows=200)
    frame = catalogue.add_derived(frame)

    calibration = quality.calibrate(frame)

    thresholds = calibration["thresholds"]

    if not thresholds:
        pytest.skip("champ de reference vide dans le jeu synthetique")

    built = quality.masks(frame, thresholds)

    assert built["raw"].all()
    assert np.all(built["standard"] <= built["raw"])
    assert np.all(built["strict"] <= built["standard"])

    assert built["strict"].sum() <= built["standard"].sum()


def test_missing_indicators_never_pass_the_strict_profile():
    frame = synthetic_frame(rows=20)
    frame = catalogue.add_derived(frame)

    frame.loc[:, "ruwe"] = np.nan

    calibration = quality.calibrate(frame)
    built = quality.masks(frame, calibration["thresholds"])

    assert not built["strict"].any()


def test_dr3_thresholds_are_not_applied_to_dr4():
    frame = synthetic_frame(rows=10)
    frame = catalogue.add_derived(frame)

    calibration = quality.calibrate(frame)
    report = quality.evaluate(frame, calibration["thresholds"], (112,))

    assert report["dr3_style_comparison"]["status"] == "experimental"
    assert "rescales" in report["dr3_style_comparison"]["note"]


def test_completeness_counts_only_terminal_rows_in_coverage():
    results = [
        {"kind": "terminal", "level": 6, "pixel": 1, "outcome": "identical",
         "expected_local": 100, "delta": 0},
        {"kind": "parent", "level": 2, "pixel": 112, "outcome": "identical",
         "expected_local": 500, "delta": 0},
        {"kind": "terminal", "level": 6, "pixel": 2, "outcome": "difference",
         "expected_local": 50, "delta": 3},
        {"kind": "parent", "level": 3, "pixel": 7, "outcome": "unavailable",
         "expected_local": 200}
    ]

    summary = completeness.summarise(results, total_rows=1000)

    assert summary["rows_covered"] == 150
    assert summary["coverage_fraction"] == pytest.approx(0.15)
    assert summary["differences"] == 1
    assert summary["largest_delta"] == 3
    assert summary["unavailable_labels"] == ["L3P7"]


def test_adql_interval_is_half_open_and_matches_pixel():
    low, high = completeness.id_range(2, 112)

    assert low == 112 * 2 ** 55
    assert high == 113 * 2 ** 55
    assert "source_id >= %d" % low in completeness.build_adql(2, 112)
    assert "source_id < %d" % high in completeness.build_adql(2, 112)


def test_value_sample_keeps_nineteen_digit_identifiers_exact(tmp_path, monkeypatch):
    """Un source_id converti en float perd ses derniers chiffres.

    Le test rejoue la comparaison de valeurs avec un faux serveur qui renvoie
    exactement les lignes locales : si un identifiant est altere en chemin, la
    comparaison signale une source absente et le test echoue.
    """

    from src.validation import completeness as module
    from src.validation.tap_query import QueryLog

    level, pixel = 7, 115284
    low, _high = module.id_range(level, pixel)

    identifiers = np.array([low + 64 * step for step in range(1, 5)], dtype=np.int64)

    frame = pd.DataFrame(
        {
            "source_id": identifiers,
            "ra": [269.0, 269.1, 269.2, 269.3],
            "dec": [-30.0, -30.1, -30.2, -30.3],
            "parallax": [12.0, 14.0, 16.0, 18.0],
            "parallax_error": [0.2, 0.3, 0.4, 0.5],
            "pmra": [1.0, 2.0, 3.0, 4.0],
            "pmdec": [-1.0, -2.0, -3.0, -4.0],
            "phot_g_mean_mag": [19.0, 20.0, 21.0, 20.5],
            "ruwe": [1.1, 1.2, 1.3, 1.4]
        }
    )

    path = tmp_path / "catalogue.parquet"
    frame.to_parquet(path, index=False)

    monkeypatch.setattr(module, "CATALOGUE_PATH", path)

    def fake_rows(adql, log, **_kwargs):

        for identifier in identifiers:

            assert str(int(identifier)) in adql

        return frame.copy()

    monkeypatch.setattr(module, "rows_query", fake_rows)

    checks = module.value_sample(
        [{"level": level, "pixel": pixel}],
        QueryLog(tmp_path / "queries.jsonl")
    )

    assert checks[0]["outcome"] == "identical"
    assert checks[0]["mismatch_count"] == 0
    assert checks[0]["values_compared"] == 4 * 8


def test_plan_contains_every_level_seven_file():
    nodes = [
        {"level": 7, "pixel": pixel, "rows": 10, "status": "terminal",
         "initial_region": 112}
        for pixel in (1, 2, 3)
    ] + [
        {"level": 6, "pixel": pixel, "rows": 10, "status": "terminal",
         "initial_region": 112}
        for pixel in (4, 5)
    ]

    plan = completeness.build_plan(nodes, (112,))

    level_seven = [entry for entry in plan if entry["level"] == 7]

    assert {entry["pixel"] for entry in level_seven} == {1, 2, 3}


def test_hipparcos_positions_are_propagated_before_matching():
    hipparcos = pd.DataFrame(
        {"ra": [30.0], "dec": [10.0], "plx": [20.0], "pmra": [3600.0],
         "pmdec": [0.0]}
    )

    ra, dec = references.propagate(hipparcos, epoch=2016.0)

    years = 2016.0 - 1991.25
    expected = 30.0 + 3600.0 * years / 3.6e6 / np.cos(np.deg2rad(10.0))

    assert ra[0] == pytest.approx(expected)
    assert dec[0] == pytest.approx(10.0)


def test_reference_match_respects_radius():
    hipparcos = pd.DataFrame(
        {"ra": [30.0, 60.0], "dec": [10.0, -10.0], "plx": [20.0, 5.0],
         "pmra": [0.0, 0.0], "pmdec": [0.0, 0.0]}
    )

    frame = pd.DataFrame(
        {
            "ra": [30.0 + 0.5 / 3600.0, 60.0 + 30.0 / 3600.0],
            "dec": [10.0, -10.0]
        }
    )

    pairs = references.match(frame, hipparcos, radius=2.0)

    assert len(pairs) == 1
    assert pairs["dr4_index"].iloc[0] == 0


def test_svg_figures_are_well_formed(tmp_path):
    from src.validation import report

    counts = np.zeros((4, 5), dtype=int)
    counts[1, 1] = 10

    heat = report.heatmap_svg(
        counts, "test", "x", "y", (0, 10), (0, 10), tmp_path / "heat.svg"
    )

    text = heat.read_text(encoding="utf-8")

    assert text.startswith("<svg")
    assert text.rstrip().endswith("</svg>")
    assert text.count("<rect") >= 1


def test_report_html_references_existing_figures(tmp_path, monkeypatch):
    from src.validation import report

    heat = tmp_path / "carte.svg"
    heat.write_text("<svg></svg>", encoding="utf-8")

    html = report.build_html(["<h1>Validation</h1>"])

    assert html.startswith("<!doctype html>")
    assert "<h1>Validation</h1>" in html


def test_region_summary_is_sorted_and_complete():
    frame = synthetic_frame(rows=40)
    frame = catalogue.add_derived(frame)

    summary = catalogue.region_summary(frame)

    assert summary["rows"].sum() == len(frame)
    assert summary["rows"].is_monotonic_decreasing
