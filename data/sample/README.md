# Sample of the delivery file (for M3 and M4)

`sample_fact_delivery.csv` has **exactly the columns, order and formats** of the future `data/delivery/fact_delivery.csv`.
Build the dashboard and the analysis on it, then replace the file: nothing else should change.

- **Never quote a figure from the sample.** It holds all 1,078 delivered frauds but only about 2 % of the other rows (49,980 rows in total), so every rate is far too high.
- Every column is explained in `docs/02_deliverables/data_dictionary_delivery.md`.
- To rebuild it: `python -W ignore tools/build_sample_delivery.py` (about 25 seconds).

**In Tableau Public**
1. Connect to the text file. In its settings choose: comma separator, quote `"`, character set UTF-8, **locale English (United States)**. With a French locale, `12.50` may be read as text.
2. Check that `tx_datetime` is a date and time, and `tx_date`, `tx_week_start`, `fraud_report_date` are dates.
3. Move `tx_year`, `tx_month`, `tx_weekday`, `tx_hour`, `is_holiday`, `is_country_repaired`, `is_sign_corrected` to the dimensions (brief 5.5).
4. Build each ratio from sums, for example `SUM([fraud_loss_eur]) / SUM([paid_amount_eur]) * 10000`.

The final file will have 2,445,826 rows and weigh about 0.8 GB. Use an extract.
