# 07 — Design decisions log

One line per decision: date, decision, alternatives, reason, who (role). Keep it up to date: the jury asks "why".

| # | Date | Decision | Alternatives considered | Reason |
|---|---|---|---|---|
| D01 | 2026-12-09 | Topic: weekly card-fraud monitoring for a fictional French retail bank ("FraudWatch") | public Kaggle fraud datasets; retail sales; HR | covers every BI and VA item of the brief, has a real decision, and is interesting |
| D02 | 2026-12-09 | Own synthetic data, calibrated only on published aggregates (Banque de France OSMP 2025, ECB, CB, Fevad) | Kaggle "Sparkov" (fraud ~100× too frequent, US fields); ULB credit-card (anonymised PCA columns, no dimensions) | the brief forbids confidential data and demands realism; public sets cannot support a Kimball model or French rules |
| D03 | 2026-12-10 | 6,000 customers, 24 months (≈ 2.5 M authorisations) | 600 k rows | at the real fraud rate, fewer rows leave too few frauds to analyse |
| D04 | 2026-12-10 | Python venv outside OneDrive (`%USERPROFILE%\.venvs\fraudwatch`) | venv inside the project | OneDrive sync corrupts or locks thousands of small files |
| D05 | 2026-12-10 | DuckDB as the analytical store | PostgreSQL, SQLite | columnar, no server, reads Parquet, window functions |
| D06 | 2026-12-10 | Raw files read-only and hashed (SHA-256) | none | proof that the raw zone is never modified |
| D07 | 2026-12-10 | Defects injected on purpose, answer key kept apart | real messy data | measurable quality work (found vs injected) |
| D08 | 2026-12-10 | Fictional fraud wave W1 (tech & cultural online shops, Q4 2025) on top of the national rate | none | gives a real anomaly to detect and tell |
| D09 | 2026-12-10 | Rule engine: 12 explainable rules; alert budget 1.5 %; real-time block at score ≥ 0.90 | ML scoring | realistic, explainable (GDPR art. 22); ML comes later as a bonus |
| D10 | 2026-12-19 | Official 2024 fraud rate corrected to 0.0531 % (OSMP 2025, chart G11 bis); 0.051 % was an axis label | regenerate the data with the right rate | the data is kept: its 2024 rate (5.85 bps) is closer to the true figure (gap 10 % instead of 15 %). Calibration is now 51 OK / 22 WARN / 5 FAIL |
| D11 | 2026-12-19 | Segments judged on a rolling 13-week window, channel × online sector × zone, at least 5 reported fraud cases and a rate above the usual rate of the zone | one week; country level | only 7 of 16,356 weekly cells hold 5 frauds or more |
| D12 | 2026-12-19 | All rows in the dashboard, without customer or card identifier | weekly aggregates | 2.45 M rows fit the 15 M limit of Tableau Public; totals equal the control total |
| D13 | 2026-12-19 | KPI definitions corrected: K1 on approved amounts; net loss = attempted fraud × (1 − prevention rate) | first draft with K2 | the first draft gave €32,360 instead of €59,702 |
| D14 | 2026-12-19 | Alert outcome used as the condition field, instead of a risk tier on the score | score threshold slider | the score exists for alerted payments only |
| D15 | 2026-12-19 | Missing country repaired from the merchant; sign of negative purchases corrected; absurd amounts and dates quarantined | everything to "Unknown" or rejected | repair only what can be proven |
| D16 | 2026-12-19 | Delivery file: 48 columns fixed in `config/delivery_contract.csv` and checked by code; no customer or card identifier, no sex, income or segment | a longer file; pseudonymised ids in the file | minimisation; M3 and M4 can start on a sample that will not change |
| D17 | | TODO | | |
