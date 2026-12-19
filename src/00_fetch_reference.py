"""Step 00 - Download the open reference data and record its provenance.

Run:  python src/00_fetch_reference.py
Output: data/reference/downloads/* (untouched files), data/reference/SOURCES.csv,
        data/reference/*.csv (parsed tidy tables used by the generator)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fraudwatch import reference  # noqa: E402
from fraudwatch.io_utils import make_writable  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402
from fraudwatch.paths import REFERENCE, ensure_dirs  # noqa: E402


def save(df, name, log):
    out = REFERENCE / name
    make_writable(out)
    df.to_csv(out, index=False, encoding="utf-8")
    log.info(f"wrote {name}: {len(df):,} rows")


def main(skip_download: bool = False) -> None:
    ensure_dirs()
    log = get_logger("00_fetch_reference")
    if not skip_download:
        reference.fetch_all(log)
    save(reference.parse_holidays(), "holidays_fr_metro.csv", log)
    save(reference.parse_communes(), "communes_metro.csv", log)
    save(reference.parse_population(), "population_dep_sex_age_2023.csv", log)
    save(reference.parse_income_deciles(), "income_deciles_metro_2020.csv", log)
    save(reference.parse_mcc(), "mcc_codes.csv", log)
    log.info("reference data ready")


if __name__ == "__main__":
    main(skip_download="--skip-download" in sys.argv)
