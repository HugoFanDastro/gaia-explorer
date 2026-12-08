"""What DR4-02 measured about the density excesses, read from its evidence.

The application must not show an overdensity as a settled fact. This module
returns the measurements and the caveat that goes with them, and nothing is
invented when the DR4-02 result file is missing: the answer is then
``available: false`` with the path that was looked for.
"""

from __future__ import annotations

import json
from pathlib import Path

from config.settings import DATA_DIR

RESULTS_PATH = (
    Path(DATA_DIR) / "validations" / "dr4_02" / "results" / "regions.json"
)

#: Ten initial regions the mission singled out. Their coordinates are the
#: measured medians of the sources, never the centre of the pixel.
PRIORITY_REGIONS = (112, 162, 113, 163, 114, 56, 165, 161, 168, 50)

CAVEAT = (
    "Les exces de densite sont mesures, pas expliques. Les cellules les plus "
    "denses de ces regions sont dominees par des solutions astrometriques de "
    "faible qualite (chi2 reduit eleve, fraction multi-pics elevee, "
    "mouvements propres incoherents) : c'est un indice de champ encombre, pas "
    "une preuve. L'origine reelle (amas, artefact, melange) n'est pas etablie."
    " Les longitudes et latitudes affichees sont les medianes des sources de "
    "la region, pas la transformation de ses medianes equatoriales : une "
    "mediane ne commute pas avec la rotation ICRS vers galactique, et deux "
    "regions (112, 165) chevauchent l = 0 / 360 degres. L'ecart mesure va "
    "jusqu'a 5,7 degres en l et 1,1 degre en b."
)

DISTANCE_CAVEAT = (
    "La distance affichee est deduite de la parallaxe (1000 / parallaxe), sans "
    "correction de Lutz-Kelker. Ce n'est pas une distance confirmee par une "
    "autre methode."
)


def load_overdensities(path=None) -> dict:
    """Return the measured summary for the ten priority regions."""

    source = Path(path or RESULTS_PATH)

    if not source.is_file():

        return {
            "available": False,
            "reason": "Mesures DR4-02 introuvables.",
            "expected_path": str(source),
            "regions": [],
            "caveat": CAVEAT,
            "distance_caveat": DISTANCE_CAVEAT
        }

    payload = json.loads(source.read_text(encoding="utf-8"))

    descriptions = payload.get("descriptions", {})
    regions = payload.get("regions", {})

    rows = []

    for region in PRIORITY_REGIONS:

        key = str(region)

        if key not in descriptions or not descriptions[key].get("rows"):
            continue

        description = descriptions[key]
        entry = regions.get(key, {})

        rows.append(
            {
                "region": int(region),
                "source_count": description["rows"],
                "l_deg": description["l_median"],
                "b_deg": description["b_median"],
                "l_span": description.get("l_span"),
                "b_span": description.get("b_span"),
                "distance_pc": description.get("distance_median"),
                "g_median": description.get("g_median"),
                "parallax_mas": description.get("parallax_median"),
                "densest_cell": entry.get("concentration", {}).get("max_cell"),
                "cell_deg": payload.get("cells_deg"),
                "top_one_percent_share": entry.get("concentration", {}).get(
                    "top1pct_share"
                )
            }
        )

    return {
        "available": True,
        "generated_utc": payload.get("generated_utc"),
        "evidence_path": str(source),
        "regions": rows,
        "caveat": CAVEAT,
        "distance_caveat": DISTANCE_CAVEAT
    }
