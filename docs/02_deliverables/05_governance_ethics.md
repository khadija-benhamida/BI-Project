# 05 — Governance, security, compliance (brief 5.7) and ethics (6.5)

> Template prefilled from the project plan. **Check the wording of each legal text on the official source before citing it.**

## Roles (no personal names)
- Data Owner (Head of Payments Data)
- Quality Owner (Data Steward – Fraud)
- Fraud Analyst
- Fraud Ops Manager
- Executive / risk committee
- Data Protection Officer (consulted)
- Platform Admin

## Column classification and treatment
| Column(s) | Class | Treatment in the delivery file |
|---|---|---|
| first/last name, email, address | personal | **removed** |
| PAN (card number) | personal, payment-card data | **removed** (PCI DSS principle; PCI SSC FAQ 1091 on truncation) |
| NIR | sensitive identifier | **removed** |
| IBAN | personal | **removed**: not needed, `customer_id` already links the operations |
| customer_id, card_id | personal | **not delivered**; in the warehouse, **pseudonymised** with a keyed hash. The key lives outside the repo. Pseudonymised data is still personal data (GDPR Recital 26) |
| birth date | personal | **banded** into age bands |
| postcode, commune | quasi-identifier | **aggregated** to department / region |
| amount, MCC, channel, country | non-personal in isolation | kept |
| fraud label, score | sensitive (reputational) | kept, access restricted |

## Who sees what
| Role | Rows | Columns |
|---|---|---|
| Fraud Analyst | assigned segment | everything except raw identifiers; pseudo-ids visible in the DuckDB warehouse only |
| Fraud Ops Manager | all | all delivered columns |
| Executive | aggregates only | KPIs, segment measures, no pseudo-ids |
| Data Steward | all, including quarantine | plus quality columns |
| DPO | audit view | classification and access logs |
| Public (Tableau Public) | all rows, because all data is synthetic | no customer or card identifier, not even pseudonymised |

## Three obligations tied to the project
1. **GDPR art. 5(1)(c) data minimisation and art. 25 privacy by design.** Implemented by the treatment table above.
2. **GDPR art. 22 and 35 (automated decisions, DPIA).** Real-time blocking is an automated decision. The project documents:
   - human review of alerts;
   - explainable rules (rule ids in every alert);
   - a DPIA note.
3. **PSD2 and RTS (EU) 2018/389: strong customer authentication and its exemptions** (contactless art. 11, low value art. 16, transaction risk analysis art. 18). Fraud statistics are reported to the Banque de France (OSMP).

The data is synthetic, so no real DPIA is triggered. Say so explicitly.

## Glossary (at least 15 terms)
TODO, from this list: authorisation, chargeback/dispute, CNP (card not present), MCC, SCA, 3-D Secure, exemption, TRA, false positive, alert, label latency, bps, grain, semi-additive, pseudonymisation, OSMP, opposition.

## Lineage of three dashboard figures
TODO. Example:
1. K1 this week
2. Tableau calculated field
3. `fact_delivery.fraud_loss_eur`
4. step 06 (join of confirmations)
5. `fraud_confirmations.csv`
6. generator seed

## Ethics page (VA 6.5)
- **Bias:** rules and models may treat age bands or regions differently. Show alert rates by age band.
- **Label bias:**
  - small frauds are never noticed by some customers;
  - the analysts make mistakes;
  - the rules miss the W1 wave, so missed frauds are under-represented in the alerts.
- **Label latency:** recent weeks can look better than they are. Over two years the effect is tiny (2 of 1,084 frauds not known at extraction), but it matters for a weekly decision: 12 % of approved frauds are reported more than 7 days later, and it delays the first alert on the Q4 2025 wave by one week.
- **Synthetic optimism:** the patterns are only as true as the assumptions in `src/fraudwatch/config.py`.
- **Vanity metrics:** detection rate alone hides friction. Always pair K2 with K5.
- **Small numbers:** a segment with fewer than 5 fraud cases is never flagged, to avoid penalising customers on noise.
