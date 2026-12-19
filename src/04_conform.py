"""Step 04 - Conform: one spelling per channel and per country, missing values repaired or named "UNKNOWN" (brief 5.3).

Reads   data/staging/03_transactions.parquet, 03_merchants.parquet, config/map_channel.csv, map_country.csv
Writes  data/staging/04_transactions.parquet   same rows as step 03, with one flag per correction

    python -W ignore src/04_conform.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fraudwatch import prep  # noqa: E402
from fraudwatch.logs import get_logger  # noqa: E402

UNKNOWN = "UNKNOWN"

# country: the mapped value, else the country of the merchant (always equal in the raw data when both are filled), else UNKNOWN
CONFORM = f"""
    SELECT t.* EXCLUDE (channel, country, merchant_id), t.channel AS raw_channel, t.country AS raw_country,
           coalesce(t.merchant_id, '{UNKNOWN}') AS merchant_id, t.merchant_id IS NULL AS is_merchant_unknown,
           mc.channel AS channel, t.channel <> mc.channel AS is_channel_corrected,
           coalesce(mk.country_code, m.country_code, '{UNKNOWN}') AS country_code,
           coalesce(t.country <> mk.country_code, false) AS is_country_corrected,
           t.country IS NULL AND m.country_code IS NOT NULL AS is_country_repaired
    FROM tx t
    LEFT JOIN map_channel mc ON mc.raw_value = t.channel
    LEFT JOIN map_country mk ON mk.raw_value = t.country
    LEFT JOIN merchants m ON m.merchant_id = t.merchant_id
    ORDER BY t.source_row"""


def run_checks(con) -> list[tuple[str, bool]]:
    one = lambda sql: prep.scalar(con, sql)  # noqa: E731
    return [
        ("same rows as step 03", con.execute("SELECT count(*), count(DISTINCT source_row), sum(amount_eur) FROM done").fetchone()
         == con.execute("SELECT count(*), count(DISTINCT source_row), sum(amount_eur) FROM tx").fetchone()),
        ("every channel is in the reference list",
         one("SELECT count(*) FROM done WHERE channel IS NULL OR channel NOT IN (SELECT channel FROM map_channel)") == 0),
        ("every country is in the reference list",
         one("SELECT count(*) FROM done WHERE country_code IS NULL OR country_code NOT IN (SELECT country_code FROM ref_country)") == 0),
        ("a filled country without mapping is never hidden as UNKNOWN",
         one(f"SELECT count(*) FROM done WHERE raw_country IS NOT NULL AND (country_code = '{UNKNOWN}' OR is_country_repaired)") == 0),
        ("every merchant exists or is UNKNOWN",
         one(f"SELECT count(*) FROM done WHERE merchant_id <> '{UNKNOWN}' AND merchant_id NOT IN (SELECT merchant_id FROM merchants)") == 0),
    ]


def main() -> int:
    log = get_logger("04_conform")
    con = prep.connect()
    prep.read_staging(con, "tx", "03_transactions")
    prep.read_staging(con, "merchants", "03_merchants")
    prep.write_staging(con, CONFORM, "04_transactions")
    prep.read_staging(con, "done", "04_transactions")
    log.info("channels corrected %d | countries corrected %d | countries repaired from the merchant %d | country UNKNOWN %d | "
             "merchant UNKNOWN %d", *con.execute(f"""SELECT count(*) FILTER (WHERE is_channel_corrected),
             count(*) FILTER (WHERE is_country_corrected), count(*) FILTER (WHERE is_country_repaired),
             count(*) FILTER (WHERE country_code = '{UNKNOWN}'), count(*) FILTER (WHERE is_merchant_unknown) FROM done""").fetchone())
    return prep.report(run_checks(con), log)


if __name__ == "__main__":
    sys.exit(main())
