# 08 — Statement of data origin and processing

*(required by the brief: "attach a written statement of its origin and processing")*

**All data in this project is synthetic.**
- It was produced by our script `src/01_generate_raw.py` (generator v1.0.0, seed 20261210, run of 2026-12-19, Python 3.12.10).
- It contains **no real person, no real card and no real transaction**, and no data from any member's employer.
- Names, addresses, e-mails (`example.com`), IBANs (fictional bank code 99999), card numbers (fictional BIN 400000) and social-security numbers are invented. They only have the right format.

**Calibration.** The generator only uses **published aggregate statistics**:
- Banque de France, *Rapport annuel de l'Observatoire de la sécurité des moyens de paiement 2025* (pages cited in `src/fraudwatch/targets.py`);
- ECB payment statistics (data-api.ecb.europa.eu);
- Groupement des Cartes Bancaires, activity report 2024;
- Fevad 2025.

We cite figures; we do not reproduce tables or charts.

**Open reference data:**
- Etalab public holidays (Licence Ouverte 2.0);
- geo.api.gouv.fr communes (Licence Ouverte 2.0);
- INSEE population estimates 2023 and Filosofi 2020 (Licence Ouverte 2.0);
- MCC list `greggles/mcc-codes` (Unlicense).

URLs, download dates and SHA-256 are in `data/reference/SOURCES.csv`. Faker (MIT licence) generates the fictitious identities.

**Processing.**
- Defects (duplicates, missing values, bad formats, out-of-range values, spelling variants) were **injected on purpose** and logged in a separate answer key (`data/_generator/`). The cleaning pipeline never reads it.
- The fraud wave "W1" is **fictional**.
- Assumptions without an official source are labelled [DESIGN] in `src/fraudwatch/config.py`.

**Integrity.** The raw files are read-only. Their SHA-256:

| file | sha256 |
|---|---|
| alerts_raw.json | 4b73fc6849bc510434865ea601a118401337ca534d70fc52d59b0873368ad340 |
| cards_raw.csv | 6139855c3b9c7ef18777acf7119a9f784e2cee632989504caf8589d763d5a800 |
| customers_raw.csv | 59dece826dd9a1ed365421e4d607a61a27fc60cdb6c277e3a5145c3812f21ad2 |
| fraud_confirmations.csv | 2bfb5a402d2d12f76e523541bfbd4e64e5486b9df3e333580a05177cb59df2d3 |
| merchants_raw.csv | d033592b0619232e779b136696bc3b97ffdceb292f6198a651b49a0d329364b6 |
| transactions_raw.csv | 9e7e23585ba02373614eb0fe457e62c6ba1a42cb141eb3e35e863da424e7a7f5 |

**Publication.** The dashboard on Tableau Public contains only this synthetic data, without any customer or card identifier.
