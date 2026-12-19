# 03 — Data quality and preparation (brief 5.3)

> Draft. The rules below are ready to code. The pipeline must **find** the defects without reading `data/_generator/` (the answer key), which is used at the end only, as proof.

## What the raw transactions look like (pre-flight check of 2026-12-19, on the raw file only) [COMPUTED]
- 2,470,823 rows, 2,451,214 distinct `transaction_id`: 19,609 ids appear twice, none more.
- No orphan: every card, merchant, alert, dispute and refunded purchase is found in its parent file.
- **4 date shapes:** `2025-12-31T14:05:00` (Paris time), `2025-12-31T13:05:00Z` (UTC), `31/12/2025 14:05`, `12-31-25 14:05:00`. The separator tells which one it is: `/` is day first, `-` with a 2-digit year is month first. No ambiguity.
- **4 amount styles:** `1234.50`, `1234,50`, `1 234,50 €`, `1.234,50`, each with an optional minus sign.
- 19 channel spellings for 6 channels; `FR`, `FRA`, `France`, `fr`, ` FR` for one country.
- The largest amount under 50,000 € is 5,079.17 €, so the 50,000 € limit separates real and absurd amounts without a doubt.

## Defects, rules and decisions
| # | Family | Rule to detect | Decision | Destination |
|---|---|---|---|---|
| 1 | Duplicates | same `transaction_id` | **reject** the second row, keep the first in file order | `data/rejects/` |
| 2a | Missing country | `country` empty, `merchant_id` present | **correct**: take the merchant's country (in the raw file, both are always equal when present) | fact, flag `country_repaired` |
| 2b | Missing merchant | `merchant_id` empty | **keep and flag**: member -1 "Unknown" | fact |
| 2c | Both missing | | **keep and flag**: -1 in both dimensions | fact |
| 2d | Missing amount | `amount` empty | **quarantine**: an amount is never invented | `data/quarantine/` |
| 3 | Unreadable formats | the shapes above | **correct** with the parser; UTC is converted to Paris time | fact |
| 4a | Negative purchase | `tx_type = purchase` and amount < 0 | **correct** the sign, with a flag: real refunds have their own `tx_type` | fact, flag `sign_corrected` |
| 4b | Absurd amount | amount > 50,000 € | **quarantine**: probably × 1000, but not provable | `data/quarantine/` |
| 4c | Impossible or future date | not in the calendar, or after the extraction date (10 Jan 2026) | **quarantine** | `data/quarantine/` |
| 5 | Spelling variants | not in the reference list | **correct** with a mapping table | fact |
| 6 | Personal data | name, e-mail, address, PAN, IBAN, NIR | **remove**, pseudonymise or band (document 05) | never delivered |
| 7 | Duplicate entities | customers `CU9…` re-created in the CRM; disputes entered twice | **reject** the copy (the 18 `CU9…` customers own no card, so no transaction changes) | `data/rejects/` |

**Effect on fraud to state in the report:** rules 2d, 4b and 4c will quarantine 4 of the 1,082 known fraudulent transactions (1 without amount, 3 with an absurd amount). The delivered fraud total is therefore slightly lower than the generator's. This is normal and must be explained.

## Measured defects, before cleaning (written by `src/02_profile_raw.py`, do not edit by hand)
A row can have several defects, so the lines do not add up. "Amount involved" is the sum of the absolute amounts of the rows concerned, as written in the raw file. The effect of each decision on the totals is written by step 09.

<!-- DEFECTS -->
| File | Family | Defect | Rows | % of file | Amount involved (€) | Decision |
|---|---|---|---|---|---|---|
| transactions_raw | 1 Duplicates | same transaction_id, exact copy | 14,858 | 0.601 | 1,736,568.68 | reject |
| transactions_raw | 1 Duplicates | same transaction_id, other columns differ (time shifted by less than 60 s, or other format) | 4,751 | 0.192 | 597,644.86 | reject |
| transactions_raw | 2 Missing values | merchant_id empty | 37,064 | 1.500 | 3,751,511.79 | keep and flag |
| transactions_raw | 2 Missing values | country empty, merchant known | 17,010 | 0.688 | 1,439,374.14 | correct |
| transactions_raw | 2 Missing values | country empty, merchant unknown | 275 | 0.011 | 15,341.95 | keep and flag |
| transactions_raw | 2 Missing values | amount empty | 2,474 | 0.100 | not known | quarantine |
| transactions_raw | 3 Unreadable formats | date DD/MM/YYYY HH:MM | 24,736 | 1.001 | 2,941,293.00 | correct |
| transactions_raw | 3 Unreadable formats | date MM-DD-YY HH:MM:SS | 24,595 | 0.995 | 1,800,292.57 | correct |
| transactions_raw | 3 Unreadable formats | date in UTC (Z) instead of Paris time | 24,776 | 1.003 | 3,030,929.84 | correct |
| transactions_raw | 3 Unreadable formats | amount in French notation | 49,417 | 2.000 | 2,148,094.95 | correct |
| transactions_raw | 4 Out of range | negative amount on a purchase | 1,982 | 0.080 | 75,475.89 | correct |
| transactions_raw | 4 Out of range | amount above 50,000 EUR | 990 | 0.040 | 147,461,130.00 | quarantine |
| transactions_raw | 4 Out of range | date that does not exist | 994 | 0.040 | 40,088.22 | quarantine |
| transactions_raw | 4 Out of range | date after the extraction date | 986 | 0.040 | 153,294.31 | quarantine |
| transactions_raw | 5 Spelling variants | channel written differently | 70,163 | 2.840 | 6,867,517.45 | correct |
| transactions_raw | 5 Spelling variants | country written differently | 67,252 | 2.722 | 7,520,315.36 | correct |
| customers_raw | 1 Duplicates | same person created twice (same NIR and birth date) | 18 | 0.299 | – | reject |
| fraud_confirmations | 1 Duplicates | dispute line entered twice | 5 | 0.460 | – | reject |
| customers_raw | 2 Missing values | postcode empty | 30 | 0.499 | – | keep and flag |
| merchants_raw | 2 Missing values | mcc empty | 51 | 1.008 | – | keep and flag |
| customers_raw | 4 Out of range | impossible birth date | 6 | 0.100 | – | keep and flag |
| merchants_raw | 5 Spelling variants | merchant name: case, extra spaces or SAS suffix | 303 | 5.991 | – | correct |
<!-- /DEFECTS -->

## Indicators before / after
<!-- INDICATORS -->
| Indicator | Measure | Before (%) | After (%) |
|---|---|---|---|
| Completeness | merchant_id filled | 98.50 | TODO (step 09) |
| Completeness | country filled | 99.30 | TODO (step 09) |
| Completeness | amount filled | 99.90 | TODO (step 09) |
| Uniqueness | rows with a first-seen transaction_id | 99.21 | TODO (step 09) |
| Validity | date readable, real and inside the period | 96.92 | TODO (step 09) |
| Validity | amount readable, plausible, right sign | 97.78 | TODO (step 09) |
| Consistency | channel in the reference list | 97.16 | TODO (step 09) |
| Consistency | country in the reference list (filled rows) | 97.26 | TODO (step 09) |
| Overall | rows without any defect | 86.84 | TODO (step 09) |
<!-- /INDICATORS -->

The same figures are in `docs/02_deliverables/quality/` as CSV files, with a profile of every column of the six files.

## Numbered steps (raw stays intact)
`02_profile_raw` → `03_clean` → `04_conform` → `05_quarantine` → `06_join_labels` → `07_build_star` → `08_delivery_file` → `09_reconcile`

## Reconciliation (gap must be 0 row and 0.00 €)
- Rows: `read = delivered + rejected + quarantined`
- Euros: `read + corrections = delivered + rejected + quarantined`

**The corrections line matters.** Changing the sign of a purchase changes the total, so without this line the gap in euros cannot be zero. Print it with its reason. "Euros read" is the sum of all amounts the parser can read, including rejected and quarantined rows; rows without an amount count for 0 € and are listed separately.

Output: `data/delivery/reconciliation.csv`, one line per reason.

## Final proof
Compare the counts per family with `data/_generator/_answer_key.json` (`injected_defects`) and explain each gap. A defect placed on a duplicated row is counted twice in the raw file, so small differences are expected.
