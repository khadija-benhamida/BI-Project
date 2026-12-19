# Data dictionary — raw zone (`data/raw/`)

The six files below are the **sources** of the architecture. They simulate the exports of six systems of a fictional French retail bank ("FraudWatch bank"). They are produced by `src/01_generate_raw.py`, set read-only, and their SHA-256 is in `data/raw/CHECKSUMS.txt`. **The cleaning pipeline reads them and never modifies them.**

All files are UTF-8 with `\n` line ends. Times are Paris local time. "Defects" lists the problems injected on purpose (see `quality_report` later). The answer key is in `data/_generator/`, and **the pipeline must never read it**.

---

## 1. `transactions_raw.csv` — authorisation system (separator `,`)

**Grain:** one row = one card authorisation attempt (approved or declined), including merchant refunds. Period: 2024-01-01 → 2025-12-31.

| Column | Type (clean) | Meaning | Values / notes |
|---|---|---|---|
| transaction_id | text | Authorisation id | `TX` + 9 digits, ordered by time. **Defect:** duplicated rows (exact re-export, or same id with a timestamp shifted < 60 s) |
| card_id | text | Card used (see `cards_raw.csv`) | `CA` + 7 digits |
| merchant_id | text | Merchant / ATM (see `merchants_raw.csv`) | `M#####` (shop or website), `ATM####`. **Defect:** empty |
| timestamp | datetime | Authorisation time, Paris local | ISO `YYYY-MM-DDTHH:MM:SS`. **Defects:** `DD/MM/YYYY HH:MM`, `MM-DD-YY HH:MM:SS`, ISO UTC with `Z`, impossible dates (`2025-02-30`), dates after the extraction date |
| amount | decimal | Amount in EUR | Positive; **negative = refund**. **Defects:** empty, French notation (`1 234,50 €`, `1.234,50`, `1234,50`), negative purchase, ×1000 (> 50,000 €) |
| currency | text | Billing currency | `EUR` |
| tx_type | text | Kind of operation | `purchase`, `withdrawal`, `refund` |
| channel | text | Payment channel | `proximity_chip`, `contactless`, `mobile`, `internet`, `moto`, `atm`. **Defect:** spelling variants (`e-com`, `NFC`, `puce`, `dab`…) |
| auth_mode | text | Customer authentication | `pin`, `none` (contactless under the limits, MOTO, refunds, cloned card), `cdcvm` (mobile wallet: phone unlock), `sca_3ds`, `3ds_exempt`, `non_3ds` (internet) |
| country | text | Merchant country, ISO-2 | `FR`, EEA, international. **Defects:** empty, variants (`France`, `FRA`, `fr`, ` FR`, `Espagne`, `ESP`, `Belgique`…) |
| response | text | Authorisation answer | `approved`, `declined` |
| decline_reason | text | Why it was declined | empty if approved; `fraud_rule` (real-time block by the rule engine), `technical`, `card_opposed` (card already blocked after a fraud report) |
| original_transaction_id | text | For refunds: the purchase refunded | empty otherwise |
| balance_before | decimal | Account balance just before the operation (EUR) | **Semi-additive**: never sum it over time. Can be negative (overdraft) |

## 2. `customers_raw.csv` — CRM (separator `;`)

**Grain:** one row = one customer (plus injected duplicates). **All identities are fake** (Faker fr_FR, emails on `example.com`, IBANs with the fictional bank code 99999, NIR with valid check keys but invented).

| Column | Meaning | Notes / classification |
|---|---|---|
| customer_id | Customer id `CU######` | Duplicates re-created in the CRM have ids `CU9#####` (**defect**: same person, name in upper case, email changed) |
| first_name, last_name, email, address_line | Identity | **Personal → remove** |
| birth_date | Birth date | **Personal → band** (age band). **Defect:** impossible dates (1875, 1900, 2026) |
| sex | `M` / `F` | INSEE population structure |
| postcode, commune_insee, commune_name | Address | **Quasi-identifiers → aggregate** to department/region. **Defect:** empty postcode |
| department_code, region_name | Geography | Keep |
| iban | Account | **Personal → pseudonymise** (keyed hash) |
| nir | Social-security number (fake) | **Sensitive → remove** |
| income_band | `D01`…`D10` decile of the bank's customers | Derived from INSEE Filosofi 2020 department deciles |
| segment | `young`, `premium`, `senior`, `standard` | Marketing segment |
| customer_since | Date the relationship started | |

## 3. `cards_raw.csv` — card management system (separator `,`)

**Grain:** one row = one physical card. A customer can have several cards over time (routine renewal at expiry; replacement after an opposition; a replacement card stolen in the mail).

| Column | Meaning | Notes |
|---|---|---|
| card_id | `CA#######` | |
| customer_id | Holder | |
| pan | Full card number (fake, Luhn-valid, fictional BIN 400000) | **PCI-sensitive → never in the delivery file** |
| card_type | `debit`, `deferred_debit`, `credit` | ECB 2025 mix |
| contactless_enabled | `True` / `False` | |
| issue_date, expiry_date | ISO dates | 3-year validity, end of month |
| issue_reason | `initial`, `renewal`, `replacement`, `renewal_sent` | `renewal_sent`: card stolen in the mail, never received by the customer |
| status | as of the extraction date (2026-01-10) | `active`, `expired`, `opposed` |
| status_date | date of the status | empty when active |

## 4. `merchants_raw.csv` — acquirer referential (separator `,`)

**Grain:** one row = one acceptance point (shop, website, ATM). Names are generic or invented: **no real brand**.

| Column | Meaning | Notes |
|---|---|---|
| merchant_id | `M#####` shop or website, `ATM####` ATM | `channel_type` tells which |
| merchant_name | Trading name | **Defect:** variants (case, `SAS` suffix, extra spaces) |
| siret | Fake 14-digit SIRET | French merchants only |
| mcc, mcc_description | Merchant category code (ISO 18245 list, public-domain file) | **Defect:** empty MCC |
| category | Our in-store category (`grocery`, `bakery`…), `online`, `atm` | |
| osmp_sector | Banque de France OSMP sector of online merchants | 12 sectors, empty for shops/ATMs |
| channel_type | `instore`, `online`, `atm` | |
| is_online | `True` / `False` | |
| country | ISO-2 | |
| commune_insee, commune_name, department_code, lat, lon | Location (French shops/ATMs; city name abroad) | Commune centroid |

## 5. `alerts_raw.json` — fraud rule engine (JSON Lines, nested)

**Grain:** one line = one alert (score ≥ 0.50). About 1.5 % of authorisations.

```json
{"alert_id": "AL0000001", "transaction_id": "TX000000123", "created_at": "2024-01-01T09:14:03",
 "score": 0.9312, "action": "real_time_block",
 "rules": [{"rule_id": "R06_NO_SCA", "label": "Remote payment without strong authentication (non 3-D Secure)"}],
 "analysis": {"team": "FRAUD_OPS_DAY", "decision": "false_positive", "decided_at": "2024-01-01T11:02:40"}}
```

- `action`: `real_time_block` (score ≥ 0.90, the payment was declined) or `review`.
- `analysis.decision`: `confirmed_fraud`, `false_positive` or `pending` (not reviewed at extraction time). Analysts are not perfect.
- The 12 rules (R01…R12) are listed in `src/fraudwatch/rules.py`. The rules have **no rule on technical & cultural online shops**, so the fictional wave W1 mostly slips through.

## 6. `fraud_confirmations.csv` — disputes back-office (separator `,`)

**Grain:** one row = one transaction of a fraud case known at the extraction date (2026-01-10). Frauds reported later are **not** in the file (label latency: recent weeks look cleaner than they are).

| Column | Meaning |
|---|---|
| dispute_id | One id per fraud case (`DP#####`) |
| transaction_id | Fraudulent transaction (approved or attempt that was declined) |
| report_date | Date the fraud became known (customer claim or bank detection) |
| fraud_type | `number_misappropriation`, `lost_stolen`, `not_received`, `counterfeit` (OSMP typology; the last two form "other") |
| source | `customer_claim` or `bank_detection` |
| amount_claimed | EUR refunded to the customer (0 for declined attempts) |
| refund_date | Next business day after the report (CMF L133-18), empty if after the extraction date |

**Defect:** some dispute lines are entered twice.
