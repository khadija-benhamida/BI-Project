# 04 — Calculated fields (5.4) and KPI sheets (5.6)

> Draft, corrected on 2026-12-19 (decision D13). Baselines are **[COMPUTED]** on the generator's truth for 2024–2025, to check the formulas. The pipeline must find close values from the raw files (slightly lower: a few rows go to quarantine). Targets are **[DESIGN]** proposals.

## Additive columns every KPI is built from
| Column of `fact_delivery.csv` | Rule | Baseline |
|---|---|---|
| `paid_amount_eur` | amount if approved purchase or withdrawal, else 0 | €105,104,239 |
| `fraud_attempt_eur` | amount if fraud, approved or declined | €82,515 |
| `fraud_loss_eur` | amount if fraud **and approved** | €59,702 |
| `fraud_alerted_eur` | amount if fraud and an alert exists | €50,155 |
| `is_alert` / `is_alert_legit` | 1 if alerted / 1 if alerted and not fraud | 36,577 / 36,018 |
| `is_legit` / `is_legit_blocked` | 1 if not fraud / 1 if not fraud and declined by a fraud rule | 2,450,130 / 1,122 |

**Control values after preparation** [COMPUTED by `tools/build_sample_delivery.py` from the raw files, all rows]. The pipeline of steps 03 to 08 must find exactly these:

| Rows delivered | Σ amount_eur | K1 | K2 | K3 | K4 | K5 | Prevention rate |
|---|---|---|---|---|---|---|---|
| 2,445,826 | €105,160,176.32 | 5.68 bps | 60.7 % | 98.5 % | €59,530.42 | 0.46 ‰ | 27.5 % |

K4 is €171.75 below the baseline, because 4 known frauds are in quarantine.

## The five KPIs
| # | KPI | Formula | Unit | Baseline | Comparison or target |
|---|---|---|---|---|---|
| K1 | Fraud rate (value) | Σ fraud_loss_eur / Σ paid_amount_eur × 10,000 | bps | 5.68 | national rate: 4.72 in 2025, 5.31 in 2024 [SOURCE: OSMP 2025, chart G11 bis] |
| K2 | Detection rate (value) | Σ fraud_alerted_eur / Σ fraud_attempt_eur | % | 60.8 | target ≥ 70, **not met today** |
| K3 | False-positive share of alerts | Σ is_alert_legit / Σ is_alert | % | 98.5 | lower than the previous 13 weeks |
| K4 | Net fraud loss | Σ fraud_loss_eur | € | 59,702 | lower than the previous 13 weeks |
| K5 | Customer friction | Σ is_legit_blocked / Σ is_legit × 1,000 | ‰ | 0.46 | stay ≤ 0.5 |

Three points to defend at the oral:
- **K1 uses approved amounts only.** The Banque de France counts executed fraud. With attempted fraud and all rows, the result would be 7.8 bps and could not be compared.
- **K2 is not a prevention rate.** An alert of type "review" does not stop the payment.
- **K3 is the share of useless alerts,** not the "false positive rate" of statistics (useless alerts / legitimate payments = 14.7 ‰).

Every KPI card shows its **value, its comparison and its trend against the previous period**. The last weeks can miss frauds not reported yet. At extraction the effect is tiny (2 of 1,084). At the date of a weekly review it is real: see the test in document 01.

## KPI tree
```
K4 Net fraud loss                 = fraud attempted x (1 - prevention rate)
 |                                  59,702 = 82,515 x (1 - 27.6 %)
 +-- Fraud attempted (EUR)        = number of fraud attempts x average amount
 |     +-- by channel, online sector, zone
 +-- Prevention rate              = declined fraud (EUR) / fraud attempted (EUR)
       +-- blocked by a rule      (K2 measures what the rules see; only a block prevents)
       +-- card already opposed, or technical decline

K1 Fraud rate                     = K4 / paid amount

K5 Friction                       = real-time blocks x share of blocks on legitimate payments / legitimate payments
                                    0.46 per 1,000 = 1,289 x 87.0 % / 2,450,130
```
**Do not write** net loss = fraud × (1 − K2): it gives €32,360 instead of €59,702.

TODO: draw it as a diagram.

## KPI sheet template (one per KPI)
- **Definition** · **Formula** and fields · **Grain** and filters
- **Owner** (a role, not a person) · **Frequency** · **Target** and its source
- **Known limits** · **Verification:** value for one period, recomputed in DuckDB

## Calculated fields in Tableau (at least 3, each verified on one case)
1. **Condition:** `Alert outcome = IF [alert_action] = "real_time_block" THEN "Blocked" ELSEIF [alert_action] = "review" THEN "Alerted, paid or declined later" ELSE "Not alerted" END`
2. **Ratio:** `Fraud rate bps = SUM([fraud_loss_eur]) / SUM([paid_amount_eur]) * 10000`
3. **Date:** `Week start = DATETRUNC('week', [tx_date], 'monday')`
4. *(bonus)* `Is night = DATEPART('hour', [tx_datetime]) < 6`

**About the score** (`rule_score`): `alerts_raw.json` gives a score to alerted payments only (1.5 % of rows, all ≥ 0.50). A "risk tier" on every row, or a threshold slider, is possible only if the model of task D4 scores every row. Never replace a missing score by 0.

Verification: pick one week, recompute in DuckDB or Python, and screenshot both results.
