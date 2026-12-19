# 01 — Framing and architecture (brief 5.1)

> Draft. Replace every `TODO` before delivery.

## Decision question (one sentence)
**Each week, the Head of Fraud Operations decides which channel × online sector × zone segments go under reinforced authentication, based on the last 13 weeks, in order to reduce net fraud loss without refusing more legitimate payments.**

- **Who decides:** the Head of Fraud Operations, in the weekly fraud committee.
- **Which decision:** put a segment under reinforced authentication, keep it there, or release it.
- **Which action:** stop using the 3-D Secure exemptions on that segment, or tighten a rule of the alert engine. For merchants outside the EEA, strong authentication may not be enforceable (TODO: check RTS 2018/389), so the action is the rule.

**Why 13 weeks and not one week?** [COMPUTED] The bank has a median of 9 fraudulent transactions per week, all segments together. Out of 16,356 week × channel × sector × zone cells with activity, only 7 hold 5 frauds or more. One week is noise; 13 weeks is readable.

**Segment rule [DESIGN].** "Sector" exists for online merchants only; other channels use channel × zone. A segment is flagged when both conditions are true:
1. **enough data:** at least 5 distinct fraud cases over 13 weeks (a case is one stolen card, which can produce several transactions). Otherwise it is grey, "not enough data";
2. **abnormal level:** its rate is clearly above the usual rate **of its zone**. Condition 1 alone is not enough: online general retail in the EEA passes it in 90 of 92 weekly reviews, because foreign fraud is always higher. Task D1 sets the exact margin and the confidence interval.

**Use only the frauds already reported on the review date** (`report_date`), as a real committee would. Otherwise the analysis cheats by looking into the future.

Test on our data [COMPUTED], online technical and cultural shops, domestic zone:

| Monday review | Cases known | Fraudulent tx known | Approved fraud rate | Condition 1 |
|---|---|---|---|---|
| 29 Sep 2025 | 0 | 0 | 0 bps | no |
| 3 Nov 2025 | 4 | 8 | 164 bps | no (a 5th case exists but is not reported yet) |
| 10 Nov 2025 | 5 | 9 | 181 bps | **yes, first alert** |
| 1 Dec 2025 | 8 | 16 | 333 bps | yes |
| 29 Dec 2025 | 12 | 21 | 369 bps | yes |

The official rate for this sector (domestic remote payments, 2025) is 15.6 bps [SOURCE: OSMP 2025, table T11].

## Level of analysis
Proposed: **diagnostic** (why and where fraud rises), extended to **predictive** if the model (task D4) is delivered.
TODO: the brief wants one of the four levels *named in the course*. Check the exact names in the slides.

## Users
| Role | Need | Frequency |
|---|---|---|
| Fraud analyst | find abnormal segments, drill to transactions | daily |
| Fraud Ops manager | weekly KPI review, choose actions | weekly |
| Executive / risk committee | trend vs national benchmark, losses | monthly |

## Architecture: every arrow is a real step
| From | Step (arrow) | To |
|---|---|---|
| Open data (Etalab, INSEE, geo.api, MCC) | `00_fetch_reference.py` | `data/reference/*.csv` |
| `data/reference/` | `01_generate_raw.py` | `data/raw/` (6 files, read-only, SHA-256) |
| `data/raw/` | `02_profile_raw.py` | quality indicators "before" |
| `data/raw/` | `03_clean.py`, `04_conform.py` | `data/staging/` |
| `data/staging/` | `05_quarantine.py` | `data/rejects/`, `data/quarantine/` |
| `data/staging/` | `06_join_labels.py` | staging with fraud labels, pseudonymised |
| staging | `07_build_star.py` | `fraudwatch.duckdb` (star schema) |
| `fraudwatch.duckdb` | `08_delivery_file.py` | `data/delivery/fact_delivery.csv` |
| all zones | `09_reconcile.py` | `data/delivery/reconciliation.csv` |
| `fact_delivery.csv` | Tableau Public | dashboard |

TODO: draw it on one page, export to `docs/02_deliverables/architecture.png`.

## Store choice: raw file, warehouse or data mart?
| Option | Use here | Reason |
|---|---|---|
| Raw file | source only | it contains defects and personal data: never connected to the dashboard |
| Warehouse (star in DuckDB) | modelling, SQL, OLAP, checks | shared dimensions, one place for the rules |
| Data mart (`fact_delivery.csv`) | read by Tableau | one flat table prepared for one use; Tableau Public works on extracts, not on a live database |

**Why DuckDB:** a file, no server, columnar, reads CSV, JSON and Parquet directly. Rejected: PostgreSQL (a server to install for each member), Excel / Power Query (2.5 M rows exceed an Excel sheet).

## Volume
About 2.45 million authorisations over 24 months for 6,000 customers, with 1,084 fraudulent ones. All rows are kept: sampling would lose the rare cases.
