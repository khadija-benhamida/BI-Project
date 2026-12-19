# Data dictionary — delivery file `fact_delivery.csv` (brief 5.5)

> Generated from `config/delivery_contract.csv` by `tools/build_sample_delivery.py`. Do not edit by hand: change the contract.

**Grain:** one row = one card authorisation attempt (`transaction_id`). **48 columns:** 3 identifiers, 28 dimensions, 17 measures.

**File format:** UTF-8, comma separator, decimal point, dates `YYYY-MM-DD`, date-times `YYYY-MM-DDTHH:MM:SS` (Paris time), one header line.

**Conventions**
- `UNKNOWN` = the value should exist but is missing. `NOT_APPLICABLE` or `NONE` = it cannot exist for this row. A dimension in text is never empty.
- A few columns may be empty (marked *can be empty*): empty never means 0.
- "Fraud" always means **known** fraud: present in the disputes file on the extraction date (10 January 2026).
- In Tableau, set `tx_year`, `tx_month`, `tx_weekday`, `tx_hour` and the `is_country_repaired`, `is_sign_corrected`, `is_holiday` flags as **dimensions**.

## Identifiers

| Column | Type | Definition | Source | Rule | Values | Sensitivity | Used for |
|---|---|---|---|---|---|---|---|
| `transaction_id` | text | Authorisation attempt. Key of the grain: one row = one transaction_id | transactions_raw.transaction_id | first copy kept, other copies rejected | TX\d{9} | non-personal (synthetic technical id) | 5.2 grain proof |
| `merchant_id` | text | Shop, website or cash machine | transactions_raw.merchant_id | empty becomes UNKNOWN | (M\d{5}\|ATM\d{4}\|UNKNOWN) | non-personal | drill-down |
| `fraud_case_id` | text, *can be empty* | Fraud case: all fraudulent transactions of one stolen card. Empty when the transaction is not a known fraud | fraud_confirmations.dispute_id | joined on transaction_id, double entries removed | DP\d{5} | restricted (fraud) | 5-case rule (count distinct) |

## Dimensions

| Column | Type | Definition | Source | Rule | Values | Sensitivity | Used for |
|---|---|---|---|---|---|---|---|
| `tx_datetime` | datetime | Date and time of the attempt | transactions_raw.timestamp | prep.parse_ts (4 formats, UTC converted to Paris) | – | non-personal | details |
| `tx_date` | date | Calendar day of the attempt | tx_datetime | date part; joins dim_date | 2024-01-01..2025-12-31 | non-personal | all time charts |
| `tx_week_start` | date | Monday of the week | tx_date | date_trunc week (Monday) | – | non-personal | weekly line |
| `tx_year` | int | Year. A number, but never summed | tx_date | year(tx_date) | 2024, 2025 | non-personal | filter |
| `tx_month` | int | Month number. A number, but never summed | tx_date | month(tx_date) | 1..12 | non-personal | filter |
| `tx_weekday` | int | Day of the week, 1 = Monday. Never summed | tx_date | isodow(tx_date) | 1..7 | non-personal | profile chart |
| `tx_hour` | int | Hour of the attempt. Never summed | tx_datetime | hour(tx_datetime) | 0..23 | non-personal | profile chart |
| `is_holiday` | 0/1 | 1 if French public holiday | reference/holidays_fr_metro.csv | join on tx_date | 0, 1 | non-personal | filter |
| `tx_type` | text | Kind of operation | transactions_raw.tx_type | copied | purchase, withdrawal, refund | non-personal | filter |
| `channel` | text | Payment channel (moto = order by mail or phone) | transactions_raw.channel | config/map_channel.csv | proximity_chip, contactless, mobile, internet, moto, atm | non-personal | filter |
| `channel_group` | text | Channel used for the segments | channel | chip, contactless and mobile become proximity | proximity, internet, moto, atm | non-personal | segments |
| `auth_mode` | text | How the customer was authenticated | transactions_raw.auth_mode | copied | pin, none, cdcvm, sca_3ds, 3ds_exempt, non_3ds | non-personal | anomaly |
| `response` | text | Answer of the bank | transactions_raw.response | copied | approved, declined | non-personal | filter |
| `decline_reason` | text | Why the payment was declined | transactions_raw.decline_reason | empty becomes NOT_APPLICABLE | fraud_rule, technical, card_opposed, NOT_APPLICABLE | non-personal | K5 |
| `merchant_name` | text | Trading name, one spelling per merchant | merchants_raw.merchant_name | prep.clean_name, then capital letters unified; UNKNOWN if no merchant | – | non-personal (fictional) | drill-down |
| `merchant_category` | text | Kind of shop | merchants_raw.category | UNKNOWN if no merchant | grocery, fuel, restaurant, bakery, misc_retail, parking_transport, fast_food, bar_cafe, clothing, pharmacy, tobacco_press, department_store, home_diy, beauty_salon, electronics, health_practitioner, hotel, sports, books, online, atm, UNKNOWN | non-personal | filter |
| `online_sector` | text | Banque de France sector of the online merchant | merchants_raw.osmp_sector | UNKNOWN if a remote payment has no merchant; NOT_APPLICABLE for shops and cash machines | general_retail, services, travel_transport, topup_p2p, telephony, home_equipment, miscellaneous, tech_cultural, online_gaming, health_beauty, insurance, food, UNKNOWN, NOT_APPLICABLE | non-personal | segments |
| `country_code` | text | Country of the merchant, ISO 2 letters | transactions_raw.country | config/map_country.csv; empty is repaired with the merchant country, else UNKNOWN | ref_country | non-personal | details |
| `zone` | text | France, rest of the EEA, rest of the world | country_code | config/ref_country.csv | domestic, eea, international, UNKNOWN | non-personal | segments |
| `age_band` | text | Age of the customer on the day of the attempt, in bands | customers_raw.birth_date | band of the age; impossible birth date becomes UNKNOWN | 18-24, 25-34, 35-44, 45-54, 55-64, 65-74, 75+, UNKNOWN | personal, aggregated | fairness check |
| `customer_region` | text | Home region of the customer | customers_raw.region_name | through cards_raw.customer_id; town and postcode are not delivered | – | personal, aggregated | fairness check |
| `card_type` | text | Type of card | cards_raw.card_type | through card_id | debit, deferred_debit, credit | non-personal | filter |
| `alert_action` | text | What the rule engine did | alerts_raw.action | NONE when there is no alert | real_time_block, review, NONE | restricted (fraud) | 5.4 condition field |
| `analyst_decision` | text | Conclusion of the analyst | alerts_raw.analysis.decision | NOT_APPLICABLE when there is no alert | confirmed_fraud, false_positive, pending, NOT_APPLICABLE | restricted (fraud) | details |
| `fraud_type` | text | Type of fraud, Banque de France typology | fraud_confirmations.fraud_type | NOT_APPLICABLE when not a known fraud | number_misappropriation, lost_stolen, not_received, counterfeit, NOT_APPLICABLE | restricted (fraud) | details |
| `fraud_report_date` | date, *can be empty* | Day the fraud became known. Empty when not a known fraud | fraud_confirmations.report_date | a review on day D uses only report dates before D | – | restricted (fraud) | 13-week rule |
| `is_country_repaired` | 0/1 | 1 if the empty country was repaired with the merchant | transactions_raw.country | quality flag | 0, 1 | non-personal | control |
| `is_sign_corrected` | 0/1 | 1 if a negative purchase was made positive | transactions_raw.amount | quality flag | 0, 1 | non-personal | control |

## Measures

| Column | Type | Class | Unit | Definition | Source | Rule | Values | Sensitivity | Used for |
|---|---|---|---|---|---|---|---|---|---|
| `amount_eur` | decimal | additive | EUR | Amount of the attempt. Negative for refunds only | transactions_raw.amount | prep.parse_amount, sign corrected on purchases | 50000 | non-personal | control total |
| `paid_amount_eur` | decimal | additive | EUR | Amount really paid | amount_eur | amount_eur if approved and not a refund, else 0 | 0 | non-personal | K1 |
| `fraud_attempt_eur` | decimal | additive | EUR | Amount of known fraud, approved or declined | amount_eur, is_fraud | amount_eur if is_fraud = 1, else 0 | 0 | restricted (fraud) | K2, K4 tree |
| `fraud_loss_eur` | decimal | additive | EUR | Known fraud that was approved: the net loss | amount_eur, is_fraud, response | amount_eur if is_fraud = 1 and approved, else 0 | 0 | restricted (fraud) | K1, K4 |
| `fraud_declined_eur` | decimal | additive | EUR | Known fraud that was declined: the loss avoided | amount_eur, is_fraud, response | fraud_attempt_eur - fraud_loss_eur | 0 | restricted (fraud) | K4 tree |
| `fraud_alerted_eur` | decimal | additive | EUR | Known fraud on which the rule engine raised an alert | amount_eur, is_fraud, is_alert | amount_eur if is_fraud = 1 and is_alert = 1, else 0 | 0 | restricted (fraud) | K2 |
| `is_fraud` | 0/1 | additive | count | 1 if known fraud. The sum is a number of transactions | fraud_confirmations | transaction_id found in the disputes | 0, 1 | restricted (fraud) | counts |
| `is_alert` | 0/1 | additive | count | 1 if the rule engine raised an alert | alerts_raw | transaction_id found in the alerts | 0, 1 | restricted (fraud) | K3 |
| `is_alert_legit` | 0/1 | additive | count | 1 if alerted and not a known fraud | is_alert, is_fraud | is_alert = 1 and is_fraud = 0 | 0, 1 | restricted (fraud) | K3 |
| `is_legit` | 0/1 | additive | count | 1 if not a known fraud | is_fraud | 1 - is_fraud | 0, 1 | non-personal | K5 |
| `is_legit_blocked` | 0/1 | additive | count | 1 if a legitimate payment was declined by a fraud rule | is_fraud, decline_reason | is_fraud = 0 and decline_reason = fraud_rule | 0, 1 | non-personal | K5 |
| `balance_before_eur` | decimal | semi-additive | EUR | Account balance just before the attempt. Never sum it over time: use the last value or the average | transactions_raw.balance_before | copied | – | personal, not identifying here | 5.2 trap |
| `rule_score` | decimal (4), *can be empty* | non-additive | 0 to 1 | Score of the rule engine. Exists for alerts only: empty does not mean 0 | alerts_raw.score | joined on transaction_id | 0.5..1 | restricted (fraud) | expert page |
| `model_score` | decimal (4), *can be empty* | non-additive | 0 to 1 | Score of the model of task D4. Empty until the model is delivered | task D4 | reserved column, so that the file layout never changes | 0..1 | restricted (fraud) | bonus |
| `amount_ratio_usual` | decimal, *can be empty* | non-additive | ratio | Amount divided by the customer's usual amount: the average of the approved purchases among the previous 50 operations. Empty if fewer than 5 of them and for withdrawals and refunds | amount_eur, card holder | past rows only, so no look into the future | 0 | personal, not identifying here | 6.4 projection, anomaly |
| `tx_count_prev_24h` | int | non-additive | count | Attempts of the same customer in the previous 24 hours. Windows overlap: do not sum | tx_datetime, card holder | past rows only | 0 | personal, not identifying here | 6.4 projection, anomaly |
| `is_new_merchant` | 0/1 | additive | count | 1 if the customer uses this merchant for the first time in the data. Always 0 if the merchant is unknown | merchant_id, card holder | past rows only | 0, 1 | personal, not identifying here | 6.4 projection, anomaly |

## Left out on purpose (minimisation)

| Data | Reason |
|---|---|
| name, e-mail, address, NIR, IBAN, card number | identify a person; no use in the decision |
| customer and card identifiers, even pseudonymised | the file feeds a public dashboard; they stay in the DuckDB warehouse |
| sex, income band, marketing segment, postcode, town | not used by any KPI or chart |
| currency | always EUR: the unit is in the column names |
| mcc | the category and the sector give the same information, without missing values |
