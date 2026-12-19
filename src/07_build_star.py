"""Step 07 - Build the star schema in DuckDB (brief 5.2).

Reads   data/clean/*.parquet, config/ref_country.csv, data/reference/holidays_fr_metro.csv
Writes  data/delivery/fraudwatch.duckdb

    python -W ignore src/07_build_star.py
"""
import os
from pathlib import Path

import duckdb

os.chdir(Path(__file__).resolve().parents[1])          # always work from the project folder
os.makedirs("data/delivery", exist_ok=True)
con = duckdb.connect("data/delivery/fraudwatch.duckdb")

# ---------------------------------------------------------------- dimensions: one key per row
con.execute("""
-- one row per customer
CREATE OR REPLACE TABLE dim_customer AS
SELECT row_number() OVER (ORDER BY customer_pseudo_id) AS customer_key, * FROM 'data/clean/customers.parquet';

-- one row per card
CREATE OR REPLACE TABLE dim_card AS
SELECT row_number() OVER (ORDER BY card_pseudo_id) AS card_key, * FROM 'data/clean/cards.parquet';

-- one row per shop or cash machine, plus the visible member UNKNOWN (key -1)
CREATE OR REPLACE TABLE dim_merchant AS
SELECT row_number() OVER (ORDER BY merchant_id) AS merchant_key, merchant_id, merchant_name, category,
       coalesce(osmp_sector, 'NOT_APPLICABLE') AS online_sector
FROM 'data/clean/merchants.parquet'
UNION ALL SELECT -1, 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN';

-- one row per country, with its zone (the file already has a row UNKNOWN)
CREATE OR REPLACE TABLE dim_country AS
SELECT row_number() OVER (ORDER BY country_code) AS country_key, * FROM read_csv('config/ref_country.csv', header = true);

-- complete calendar: one row per day, even without any payment
CREATE OR REPLACE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key, CAST(d AS DATE) AS full_date, year(d) AS year, month(d) AS month,
       CAST(date_trunc('week', d) AS DATE) AS week_start, isodow(d) AS weekday,
       CAST(d AS DATE) IN (SELECT CAST(date AS DATE) FROM read_csv('data/reference/holidays_fr_metro.csv', header = true)) AS is_holiday
FROM generate_series(TIMESTAMP '2024-01-01', TIMESTAMP '2025-12-31', INTERVAL 1 DAY) t(d);

-- one row per combination of payment channel and authentication mode
CREATE OR REPLACE TABLE dim_channel AS
SELECT row_number() OVER (ORDER BY channel, auth_mode) AS channel_key, *
FROM (SELECT DISTINCT channel, auth_mode FROM 'data/clean/transactions.parquet');
""")

for name, key in (("dim_customer", "customer_key"), ("dim_card", "card_key"), ("dim_merchant", "merchant_key"),
                  ("dim_country", "country_key"), ("dim_date", "date_key"), ("dim_channel", "channel_key")):
    rows, keys = con.execute(f"SELECT count(*), count(DISTINCT {key}) FROM {name}").fetchone()
    print(f"{name:<14} {rows:>7,} rows   unique key: {'OK' if rows == keys else 'FAIL'}")

# ---------------------------------------------------------------- TODO step 4: fact_transaction, then step 5: checks

con.close()
