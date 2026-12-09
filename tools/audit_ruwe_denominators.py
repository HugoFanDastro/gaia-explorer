"""Residual DR4-05 correction: the 68 % RUWE statistic, recomputed."""

import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from config.settings import DATA_DIR

CATALOGUE = Path(DATA_DIR) / "DR4" / "raw" / "gaia_dr4_full_sky_100pc.parquet"

table = pq.read_table(
    CATALOGUE, columns=["ruwe", "visibility_periods_used", "parallax_over_error"]
)

ruwe = table.column("ruwe").to_numpy(zero_copy_only=False)
periods = table.column("visibility_periods_used").to_numpy(zero_copy_only=False)
snr = table.column("parallax_over_error").to_numpy(zero_copy_only=False)

total = len(ruwe)
published = np.isfinite(ruwe)
positive = np.nan_to_num(periods, nan=0.0) > 0
at_least_ten = np.nan_to_num(periods, nan=0.0) >= 10

report = {
    "rows": int(total),
    "ruwe_published": int(published.sum()),
    "ruwe_published_share": round(float(published.mean()), 6),
    "periods_positive": int(positive.sum()),
    "periods_at_least_ten": int(at_least_ten.sum()),
    "ruwe_among_periods_positive": {
        "denominator": int(positive.sum()),
        "numerator": int((published & positive).sum()),
        "share": round(float((published & positive).sum() / positive.sum()), 6)
    },
    "ruwe_among_periods_at_least_ten": {
        "denominator": int(at_least_ten.sum()),
        "numerator": int((published & at_least_ten).sum()),
        "share": round(
            float((published & at_least_ten).sum() / at_least_ten.sum()), 6
        )
    },
    "ruwe_among_snr_at_least_ten": {
        "denominator": int((snr >= 10).sum()),
        "numerator": int((published & (snr >= 10)).sum()),
        "share": round(
            float((published & (snr >= 10)).sum() / (snr >= 10).sum()), 6
        )
    },
    "ruwe_among_periods_at_least_ten_and_snr_at_least_ten": {
        "denominator": int((at_least_ten & (snr >= 10)).sum()),
        "numerator": int((published & at_least_ten & (snr >= 10)).sum()),
        "share": round(
            float(
                (published & at_least_ten & (snr >= 10)).sum()
                / (at_least_ten & (snr >= 10)).sum()
            ), 6
        )
    },
    "periods_zero_with_ruwe": int((~positive & published).sum()),
    "periods_positive_without_ruwe": int((positive & ~published).sum()),
    "periods_at_least_ten_without_ruwe": int((at_least_ten & ~published).sum())
}

print(json.dumps(report, indent=2))
