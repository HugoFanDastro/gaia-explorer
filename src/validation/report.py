"""Rapport scientifique reproductible (DR4-02, sections 5, 9, 10).

Aucune dependance graphique n'est ajoutee au projet : les figures sont ecrites
en SVG a la main, a partir des tableaux conserves par les autres etapes. Un
meme jeu de resultats produit donc toujours le meme fichier, et les figures
restent lisibles dans un navigateur sans serveur.

Les cartes sont des comptages par cellule de 2 deg ; l'echelle de couleur est
logarithmique (``log10(1 + n)``) parce qu'une carte lineaire serait entierement
dominee par la region la plus dense. Une cellule vide n'est pas une absence de
source dans le ciel : elle signifie qu'aucune source du catalogue selectionne
n'y tombe, ce qui est aussi le cas pres du plan galactique du fait de
l'extinction.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from src.validation import REPORT_ROOT, RESULTS_ROOT, WORK_ROOT

WIDTH = 760
HEIGHT = 380
MAP_CELLS = 2.0


def _load(name):
    path = RESULTS_ROOT / f"{name}.json"

    if not path.exists():
        return None

    return json.loads(path.read_text(encoding="utf-8"))


def _colour(value):
    """Rampe bleu -> turquoise -> jaune -> rouge, sans dependance."""

    stops = np.array(
        [
            [0.05, 0.05, 0.20],
            [0.10, 0.30, 0.55],
            [0.10, 0.65, 0.60],
            [0.85, 0.80, 0.25],
            [0.90, 0.30, 0.20]
        ]
    )

    value = float(np.clip(value, 0.0, 1.0))
    position = value * (len(stops) - 1)
    low = int(np.floor(position))
    high = min(low + 1, len(stops) - 1)
    weight = position - low

    rgb = stops[low] * (1 - weight) + stops[high] * weight

    return "#%02x%02x%02x" % tuple(int(round(channel * 255)) for channel in rgb)


def heatmap_svg(counts, title, x_label, y_label, x_range, y_range, path):
    counts = np.asarray(counts, dtype=float)
    rows, columns = counts.shape

    scale = np.log10(1.0 + counts)
    peak = scale.max() if scale.max() > 0 else 1.0

    cell_width = WIDTH / columns
    cell_height = HEIGHT / rows

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH + 90}" '
        f'height="{HEIGHT + 70}" viewBox="0 0 {WIDTH + 90} {HEIGHT + 70}">',
        f'<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{(WIDTH + 90) / 2}" y="20" text-anchor="middle" '
        f'font-family="sans-serif" font-size="14">{title}</text>'
    ]

    for row in range(rows):

        # Les cartes equatoriales sont stockees avec dec croissant : on inverse
        # l'axe vertical pour que le nord soit en haut.
        for column in range(columns):

            value = scale[row, column]

            if value <= 0:
                continue

            parts.append(
                f'<rect x="{column * cell_width:.2f}" y="{(rows - 1 - row) * cell_height:.2f}" '
                f'width="{cell_width + 0.4:.2f}" height="{cell_height + 0.4:.2f}" '
                f'fill="{_colour(value / peak)}"/>'
            )

    parts.append(
        f'<rect x="0" y="0" width="{WIDTH}" height="{HEIGHT}" fill="none" stroke="#333"/>'
    )
    parts.append(
        f'<text x="{WIDTH / 2}" y="{HEIGHT + 40}" text-anchor="middle" '
        f'font-family="sans-serif" font-size="11">{x_label} '
        f'[{x_range[0]:.0f}, {x_range[1]:.0f}]</text>'
    )
    parts.append(
        f'<text x="-{HEIGHT / 2}" y="-40" transform="rotate(-90)" text-anchor="middle" '
        f'font-family="sans-serif" font-size="11">{y_label} '
        f'[{y_range[0]:.0f}, {y_range[1]:.0f}]</text>'
    )
    parts.append(
        f'<text x="{WIDTH + 10}" y="{HEIGHT / 2}" font-family="sans-serif" '
        f'font-size="10">pic = {counts.max():.0f} par cellule</text>'
    )
    parts.append("</svg>")

    path.write_text("\n".join(parts), encoding="utf-8")

    return path


def histogram_svg(series, edges, title, x_label, path):
    """Histogrammes superposes, normalises, pour comparer deux populations."""

    width, height = 760, 360
    edges = np.asarray(edges, dtype=float)
    bins = len(edges) - 1

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width + 80}" '
        f'height="{height + 70}" viewBox="0 0 {width + 80} {height + 70}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{(width + 80) / 2}" y="20" text-anchor="middle" '
        f'font-family="sans-serif" font-size="14">{title}</text>',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="none" stroke="#333"/>'
    ]

    colours = ("#1f77b4", "#d62728", "#2ca02c", "#9467bd")

    for index, (label, counts) in enumerate(series.items()):

        counts = np.asarray(counts, dtype=float)
        peak = counts.max() if counts.max() > 0 else 1.0
        bar_width = width / bins
        colour = colours[index % len(colours)]

        for bin_index in range(bins):

            value = counts[bin_index] / peak

            if value <= 0:
                continue

            parts.append(
                f'<rect x="{bin_index * bar_width:.2f}" '
                f'y="{height - value * height:.2f}" width="{bar_width:.2f}" '
                f'height="{value * height:.2f}" fill="{colour}" fill-opacity="0.45"/>'
            )

        parts.append(
            f'<rect x="{width - 140}" y="{12 + 16 * index}" width="10" height="10" '
            f'fill="{colour}" fill-opacity="0.8"/>'
        )
        parts.append(
            f'<text x="{width - 125}" y="{22 + 16 * index}" font-family="sans-serif" '
            f'font-size="11">{label}</text>'
        )

    parts.append(
        f'<text x="{width / 2}" y="{height + 40}" text-anchor="middle" '
        f'font-family="sans-serif" font-size="11">{x_label}</text>'
    )
    parts.append("</svg>")

    path.write_text("\n".join(parts), encoding="utf-8")

    return path


def bars_svg(items, title, path):
    width, height = 720, 260
    peak = max(value for _label, value in items) or 1
    bar_height = height / max(len(items), 1)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width + 200}" '
        f'height="{height + 60}" viewBox="0 0 {width + 200} {height + 60}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{(width + 200) / 2}" y="20" text-anchor="middle" '
        f'font-family="sans-serif" font-size="14">{title}</text>'
    ]

    for index, (label, value) in enumerate(items):

        length = width * (value / peak)
        y = index * bar_height + 4

        parts.append(
            f'<rect x="150" y="{y:.2f}" width="{length:.2f}" '
            f'height="{bar_height - 8:.2f}" fill="#2b6cb0" fill-opacity="0.7"/>'
        )
        parts.append(
            f'<text x="145" y="{y + bar_height / 2:.2f}" text-anchor="end" '
            f'font-family="sans-serif" font-size="11">{label}</text>'
        )
        parts.append(
            f'<text x="{155 + length:.2f}" y="{y + bar_height / 2:.2f}" '
            f'font-family="sans-serif" font-size="11">{value:,}</text>'
        )

    parts.append("</svg>")

    path.write_text("\n".join(parts), encoding="utf-8")

    return path


def _table(headers, rows):
    head = "".join(f"<th>{cell}</th>" for cell in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows
    )

    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def build_html(sections):
    style = """
    body { font-family: -apple-system, Segoe UI, sans-serif; margin: 32px auto;
           max-width: 1100px; color: #1a202c; line-height: 1.5; }
    h1 { font-size: 24px; } h2 { font-size: 18px; margin-top: 32px; }
    table { border-collapse: collapse; margin: 12px 0; font-size: 13px; }
    th, td { border: 1px solid #cbd5e0; padding: 4px 8px; text-align: right; }
    th { background: #edf2f7; } td:first-child, th:first-child { text-align: left; }
    figure { margin: 16px 0; } figcaption { font-size: 12px; color: #4a5568; }
    code { background: #edf2f7; padding: 1px 4px; border-radius: 3px; }
    """

    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<title>Validation scientifique Gaia DR4 - mission DR4-02</title>
<style>{style}</style></head><body>
{''.join(sections)}
</body></html>
"""


def run():
    from src.validation import ensure_directories
    from src.validation.tap_query import utc_now

    ensure_directories()
    REPORT_ROOT.mkdir(parents=True, exist_ok=True)

    regions = _load("regions")
    profiles = _load("profiles")
    completeness = _load("completeness")
    covariance = _load("covariance")
    references = _load("references")

    figures = []
    sections = ["<h1>Validation scientifique du catalogue Gaia DR4</h1>"]

    if completeness:

        summary = completeness["summary"]

        sections.append("<h2>Completude independante</h2>")
        sections.append(
            _table(
                ["controle", "valeur"],
                [
                    ["requetes COUNT", summary["queries"]],
                    ["comptages identiques", summary["identical"]],
                    ["desaccords", summary["differences"]],
                    ["indisponibles (delai)", summary["unavailable"]],
                    ["etoiles couvertes", f"{summary['rows_covered']:,}"],
                    ["couverture", f"{100 * summary['coverage_fraction']:.2f} %"],
                    ["ecart maximal", summary["largest_delta"]],
                    ["valeurs comparees", sum(
                        entry.get("values_compared", 0)
                        for entry in completeness["value_checks"]
                    )],
                    ["ecarts de valeur", completeness["value_mismatches"]]
                ]
            )
        )

    if regions:

        maps = np.load(WORK_ROOT / "density_maps.npz")

        equatorial = maps["catalogue_equatorial"]
        galactic = maps["catalogue_galactic"]
        hr = maps["catalogue_hr"]

        figure_files = [
            heatmap_svg(
                equatorial, "Densite equatoriale du catalogue (2 deg par cellule)",
                "Ascension droite", "Declinaison", (0, 360), (-90, 90),
                REPORT_ROOT / "carte_equatoriale.svg"
            ),
            heatmap_svg(
                galactic, "Densite galactique du catalogue (2 deg par cellule)",
                "Longitude galactique l", "Latitude galactique b", (0, 360), (-90, 90),
                REPORT_ROOT / "carte_galactique.svg"
            ),
            heatmap_svg(
                hr, "Diagramme HR du catalogue (G absolu non corrige)",
                "BP - RP", "M_G", (-1, 6), (-5, 15),
                REPORT_ROOT / "diagramme_hr.svg"
            )
        ]

        for region in regions["priority_regions"]:

            key = f"region_{region}_equatorial"

            if key not in maps:
                continue

            figure_files.append(
                heatmap_svg(
                    maps[key],
                    f"Region prioritaire {region} - densite equatoriale",
                    "Ascension droite", "Declinaison", (0, 360), (-90, 90),
                    REPORT_ROOT / f"region_{region}_equatoriale.svg"
                )
            )

        for name in ("parallax", "distance_pc", "phot_g_mean_mag", "ruwe"):

            series = {}
            control_region = None

            for region in regions["priority_regions"][:1]:
                controls = regions["controls"].get(str(region)) or []

                if controls:
                    control_region = controls[0]

                for label, target in (
                    (f"region {region}", region),
                    (f"temoin {control_region}", control_region)
                ):

                    if target is None:
                        continue

                    entry = regions["regions"].get(str(target))

                    if not entry:
                        continue

                    series[label] = entry["histograms"][name]["counts"]

            if len(series) < 2:
                continue

            edges = regions["regions"][str(regions["priority_regions"][0])][
                "histograms"
            ][name]["edges"]

            figure_files.append(
                histogram_svg(
                    series, edges,
                    f"{name} : region dense contre temoin", name,
                    REPORT_ROOT / f"hist_{name}.svg"
                )
            )

        sections.append("<h2>Surdensites</h2>")
        sections.append(
            _table(
                ["region", "etoiles", "l median", "b median", "G median",
                 "cellule max (0,25 deg)", "part top 1 %"],
                [
                    [
                        region,
                        f"{entry['rows']:,}",
                        description["l_median"],
                        description["b_median"],
                        description["g_median"],
                        regions["regions"][str(region)]["concentration"]["max_cell"],
                        regions["regions"][str(region)]["concentration"]["top1pct_share"]
                    ]
                    for region, description in regions["descriptions"].items()
                    if description.get("rows")
                ]
            )
        )

        for path in figure_files:

            sections.append(
                f'<figure><img src="{path.name}" alt="{path.stem}" '
                f'style="max-width:100%"><figcaption>{path.name}</figcaption></figure>'
            )

    if profiles:

        sections.append("<h2>Profils de qualite</h2>")
        sections.append(
            _table(
                ["profil", "conservees", "exclues", "part conservee"],
                [
                    [name, f"{values['kept']:,}", f"{values['excluded']:,}",
                     f"{100 * values['kept_fraction']:.2f} %"]
                    for name, values in profiles["by_profile"].items()
                ]
            )
        )

        figures.append(
            bars_svg(
                [(name, values["kept"]) for name, values in profiles["by_profile"].items()],
                "Sources conservees par profil",
                REPORT_ROOT / "profils.svg"
            )
        )

    if covariance:

        sections.append("<h2>Covariances 5x5</h2>")
        sections.append(
            _table(
                ["controle", "valeur"],
                [
                    ["lignes", f"{covariance['rows']:,}"],
                    ["covariances completes", f"{covariance['complete_rows']:,}"],
                    ["covariances incompletes", f"{covariance['incomplete_rows']:,}"],
                    ["correlations hors [-1, 1]", covariance["correlation_out_of_range"]],
                    ["sigma non positifs", covariance["non_positive_sigma"]],
                    ["asymetrie maximale", covariance["max_asymmetry"]],
                    ["non semi-definies positives", covariance["not_psd"]],
                    ["dont defaut numerique", covariance["not_psd_numerical"]],
                    ["conditionnement median", covariance["condition_number"]["median"]]
                ]
            )
        )

    if references:

        sections.append("<h2>Reference independante : Hipparcos</h2>")
        sections.append(
            _table(
                ["controle", "valeur"],
                [
                    ["appariements", references["matches"]],
                    ["utilisables pour la parallaxe", references["good_for_parallax"]],
                    ["separation mediane (arcsec)",
                     references["median_separation_arcsec"]],
                    ["delta parallaxe median (mas)",
                     references["parallax"].get("median")],
                    ["dispersion (MAD, mas)",
                     references["parallax"].get("scatter_mad")],
                    ["ecart normalise median",
                     references["normalised_parallax"].get("median")]
                ]
            )
        )

    for path in figures:

        sections.append(
            f'<figure><img src="{path.name}" alt="{path.stem}" '
            f'style="max-width:100%"><figcaption>{path.name}</figcaption></figure>'
        )

    sections.append(
        f"<p><small>Genere le {utc_now()} - donnees brutes non modifiees, "
        "catalogue jamais reecrit.</small></p>"
    )

    output = REPORT_ROOT / "dr4_02_report.html"
    output.write_text(build_html(sections), encoding="utf-8")

    print(f"rapport: {output}")
    print(f"figures: {len(figures) + 3}")

    return output
