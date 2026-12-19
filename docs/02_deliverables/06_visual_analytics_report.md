# 06 — Visual analytics report (brief 6.1 – 6.5)

> Draft. Replace every `TODO` before delivery.

## Dashboard (one screen)
Audience: Head of Fraud Operations. Decision: which segments go under reinforced authentication.
- Top: the 5 KPI cards (value, comparison, trend).
- Middle left: weekly fraud rate, light line, with the 13-week rolling rate as the strong line and the national rate as reference.
- Middle right: heat map of online sector × zone over the last 13 weeks. Cells with fewer than 5 fraud cases are grey ("not enough data").
- Bottom: sorted bars of the flagged segments, with the number of cases written on each bar.
- **Linked views:** clicking a segment filters the line and the KPI cards.
- **Dynamic filters:** channel, zone, end date of the 13-week window.
- **Details on demand:** tooltip with number of frauds, cases, € and rate; click for the transactions.

## Chart-choice table (justify by the question, give the variable types)
| Question | Variables (type) | Chart | Why not another |
|---|---|---|---|
| Is fraud rising? | week (temporal), rate (quantitative) | line | TODO |
| Where is fraud concentrated? | sector × zone (nominal × nominal), rate (quantitative) | heat map, one-colour scale | TODO |
| Which segments first? | segment (nominal), rate (quantitative) | sorted bars from 0 | a map overweights big countries |
| Do alerts catch fraud? | outcome (ordinal), fraud € (quantitative) | stacked bar on one scale | TODO |

## Volume strategy (6.3)
All 2.45 M rows are in the dashboard: no sampling and no pre-aggregation, so that every total equals the control total. Tableau Public accepts up to 15 million rows per workbook [SOURCE: Tableau Public FAQ]. The published file has no customer or card identifier.
The only sample is for the projection: 100 % of the frauds plus a random part of the legitimate rows. It is never used for a KPI.

## In-depth analysis (6.4)
- **Projection:** PCA and UMAP of the transaction features. For UMAP, do not read the size of the groups or the distance between them; parameters change the picture.
- **Anomaly in context:** technical and cultural online shops from October 2025 [COMPUTED]. **The total hides it:**
  1. whole bank, Q4 2025: 7.9 bps. High, but lower than Q1 2024 (8.9 bps): nothing proves a problem;
  2. split online payments by sector: technical and cultural shops go from 8.7 bps (before October) to 441 bps;
  3. split by zone, then by merchant (TODO);
  4. split by authentication mode: non-3DS and exempted payments (TODO).
- **Size to state honestly:** the wave is 27 transactions, 15 cases and €3,238.

## Story, two versions (6.5)
1. **Executive (3 slides):** what happened, the money at stake, the decision to take.
2. **Analyst (detailed):** method, evidence, uncertainty, limits, what to monitor next.

## The six mistakes of the course: self-check
| Mistake (brief 6.3) | How we avoid it | Checked |
|---|---|---|
| too many indicators | 5 cards only | TODO |
| decorative gauges | none | TODO |
| figures without context | comparison and trend on every card | TODO |
| colours everywhere | grey context, one accent colour | TODO |
| silent changes | definitions and filters displayed; every change in the decision log | TODO |
| vanity indicators | no "total transactions" card; K2 always shown with K5 | TODO |

Extra honesty checks (6.1): bars start at 0, no dual axis, no rainbow scale, ratios recomputed from sums, no period chosen to exaggerate (show the full 24 months).
