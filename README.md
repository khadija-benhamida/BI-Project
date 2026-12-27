# FraudWatch: weekly card-fraud monitoring for a retail bank

M2 CSDS final project, Business Intelligence + Visual Analytics.

[Plan détaillé en français, exemples SQL et résultats des contrôles](README_PLAN.md)

**Decision question:** each week, which channel × online sector × zone segments should go under reinforced authentication, to reduce net fraud loss without refusing more legitimate payments?

The bank and its data are **synthetic**: our own generator, calibrated on published statistics. No real person, card or company data is used.

## Run the project (Windows, PowerShell)

```powershell
# 1. Python environment
powershell -ExecutionPolicy Bypass -File .\setup_env.ps1

# 2. Download the reference data and generate the raw files (about 45 min)
& "$env:USERPROFILE\.venvs\fraudwatch\Scripts\python.exe" -W ignore run_pipeline.py
```

## Get the data without generating it

Download from the [Releases page](https://github.com/khadija-benhamida/BI-Project/releases):
- **`FraudWatch_clean_data.zip`**: the clean data, ready for the model. Unzip it in `data/clean/`. The columns are explained in its `README.md`. Then build the star schema and the Tableau file (about 2 minutes):
  ```powershell
  $py = "$env:USERPROFILE\.venvs\fraudwatch\Scripts\python.exe"
  & $py -W ignore src/07_build_star.py      # data/delivery/fraudwatch.duckdb
  & $py -W ignore src/08_delivery_file.py   # data/delivery/fact_delivery.csv, for Tableau (about 780 MB)
  ```
- `FraudWatch_raw_data.zip`: the six raw files, to replay everything from the cleaning to the final reconciliation (step 09). Unzip it in `data/raw/`, then run `run_pipeline.py --from 2` (2 to 3 minutes).

A small sample for the dashboard is in `data/sample/`.

## Folders
| Folder | Content |
|---|---|
| `src/` | numbered pipeline steps and the `fraudwatch` package |
| `config/` | mapping tables and delivery file contract |
| `data/` | reference data and sample (the raw data is generated, not stored here) |
| `sql/` | star schema, its checks and the Tableau query |
| `notebooks/`, `dashboard/` | exploration, Tableau (to build) |
| `docs/02_deliverables/quality/` | defects, quality before and after cleaning, reconciliation |
| `tests/` | automatic tests |

## Raw data
<!-- CONTROL -->
Reference run: generator v1.0.0, seed 20261210, 6 000 customers, 2024-01-01 → 2025-12-31, extraction date 2026-01-10.

| file | rows (incl. injected duplicates) | MB | sha256 (first 16) |
|---|---|---|---|
| alerts_raw.json | 36 577 | 18.4 | 4b73fc6849bc5104 |
| cards_raw.csv | 10 331 | 0.9 | 6139855c3b9c7ef1 |
| customers_raw.csv | 6 018 | 1.2 | 59dece826dd9a1ed |
| fraud_confirmations.csv | 1 087 | 0.1 | 2bfb5a402d2d12f7 |
| merchants_raw.csv | 5 058 | 0.7 | d033592b0619232e |
| transactions_raw.csv | 2 470 823 | 263.4 | 9e7e23585ba02373 |

Fraud: 449 cases, 1 084 fraudulent transactions, 59,702 EUR approved fraud. Calibration: FAIL 5, INFO 1, OK 51, WARN 22.
<!-- /CONTROL -->

