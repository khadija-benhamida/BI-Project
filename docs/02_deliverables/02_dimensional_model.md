# 02 — Dimensional model (brief 5.2)

> Draft, aligned with the KPI definitions on 2026-12-19. Replace every `TODO` before delivery.

## Kimball 4 steps
1. **Business process:** card authorisation (payments, withdrawals, refunds) and its fraud outcome.
2. **Grain:** one row = **one authorisation attempt** (`transaction_id`). Proof: after de-duplication, `COUNT(*) = COUNT(DISTINCT transaction_id)` (SQL assert in `sql/asserts.sql`, TODO).
3. **Dimensions:** date, time of day, card/customer (pseudonymised), merchant, geography (country/zone), channel & authentication, fraud type.
4. **Facts:** see the measure classes below.

## Measure classes (and the trap)
| Measure | Class | Why |
|---|---|---|
| amount_eur | additive | sums over every dimension (refunds are negative) |
| paid_amount_eur, fraud_attempt_eur, fraud_loss_eur, fraud_alerted_eur | additive | 0 when the row is not concerned; the KPIs are built from them (document 04) |
| is_fraud, is_alert, is_alert_legit, is_legit, is_legit_blocked (0/1) | additive (counts) | |
| balance_before_eur | **semi-additive** | can be averaged or taken at period end, **never summed over time** (the trap) |
| rule_score, model_score | non-additive | distribution only; `rule_score` exists for alerted rows only, `model_score` is empty until task D4 |
| amount_ratio_usual, tx_count_prev_24h | non-additive | distribution only (the 24-hour windows overlap) |
| fraud_rate_bps | non-additive ratio | recompute as Σ fraud € / Σ € (never average rates) |

**The trap in figures** [COMPUTED, raw file, customer CU000001, December 2025, 18 operations with a standard date; recompute after cleaning]:
- summing `balance_before_eur` gives **€54,006.84**, money that never existed;
- the last balance of the month is **€2,381.08**, and the average is €3,000.38.

The class of every delivered measure is in [data_dictionary_delivery.md](data_dictionary_delivery.md).

## Dimensions
| Dimension | Key | Main attributes | Special members |
|---|---|---|---|
| dim_date | date_key (YYYYMMDD) | day, week (Monday), month, quarter, year, weekday, French public holiday, Black Friday window | complete calendar: row count = number of days |
| dim_time | hour | hour, night flag, part of day | |
| dim_customer | customer_key | pseudo id, age band, sex, region, income band, segment, card type | -1 UNKNOWN |
| dim_merchant | merchant_key | name (cleaned), MCC, MCC group, OSMP sector, channel type | -1 UNKNOWN, -2 NOT APPLICABLE (ATM for sector) |
| dim_geography | geo_key | country, zone (domestic / EEA / international) | -1 UNKNOWN |
| dim_channel | channel_key | channel, channel group (proximity / remote / ATM), auth mode, SCA flag | |
| dim_alert_outcome | alert_outcome_key | blocked, reviewed, not alerted; analyst decision | -2 NOT APPLICABLE (no alert) |
| dim_fraud_type | fraud_type_key | OSMP type, type group (other = not received + counterfeit) | -2 NOT APPLICABLE (legit) |

## Star vs snowflake (two criteria)
1. **Query simplicity for Tableau:** star means one join per dimension, which is what Tableau's relationships expect.
2. **Volume of the dimensions:** our dimensions are small (≤ 6,000 rows), so normalising them saves nothing.

**Decision: star.**

## Bus matrix
| Business process | date | customer | merchant | geography | channel | alert outcome | fraud type |
|---|---|---|---|---|---|---|---|
| Card authorisations (**to build**) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Fraud disputes / refunds (roadmap) | ✔ | ✔ | ✔ | ✔ | ✔ | | ✔ |
| Rule-engine alerts (roadmap) | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | |
| Card lifecycle (roadmap) | ✔ | ✔ | | | | | |

## Checks (to show in the report)
- Join total = fact total: Σ amount after joining every dimension = Σ amount of the fact (TODO screenshot).
- No orphan key (every foreign key exists or is -1/-2).
