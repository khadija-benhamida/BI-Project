-- Une ligne par tentative. Seuls les attributs du contrat sortent de DuckDB.
SELECT f.transaction_id, m.merchant_id, f.fraud_case_id, f.tx_datetime,
       d.full_date AS tx_date, d.week_start AS tx_week_start,
       d.year::INTEGER AS tx_year, d.month::INTEGER AS tx_month,
       d.weekday::INTEGER AS tx_weekday, hour(f.tx_datetime)::INTEGER AS tx_hour,
       d.is_holiday::TINYINT AS is_holiday, f.tx_type, ch.channel, ch.channel_group,
       ch.auth_mode, f.response, f.decline_reason, m.merchant_name,
       m.category AS merchant_category,
       CASE WHEN ch.channel IN ('internet','moto') THEN m.online_sector
            ELSE 'NOT_APPLICABLE' END AS online_sector,
       p.country_code, p.zone, f.age_band, c.customer_region, k.card_type,
       f.alert_action, f.analyst_decision, f.fraud_type, f.fraud_report_date,
       f.is_country_repaired::TINYINT AS is_country_repaired,
       f.is_sign_corrected::TINYINT AS is_sign_corrected,
       f.amount_eur, f.paid_amount_eur, f.fraud_attempt_eur, f.fraud_loss_eur,
       f.fraud_declined_eur, f.fraud_alerted_eur,
       f.is_fraud::TINYINT AS is_fraud, f.is_alert::TINYINT AS is_alert,
       f.is_alert_legit::TINYINT AS is_alert_legit, f.is_legit::TINYINT AS is_legit,
       f.is_legit_blocked::TINYINT AS is_legit_blocked, f.balance_before_eur,
       f.rule_score::DECIMAL(6,4) AS rule_score, f.model_score::DECIMAL(6,4) AS model_score,
       f.amount_ratio_usual::DECIMAL(14,2) AS amount_ratio_usual,
       f.tx_count_prev_24h::INTEGER AS tx_count_prev_24h,
       f.is_new_merchant::TINYINT AS is_new_merchant
FROM fact_transaction f
JOIN dim_customer c USING (customer_key)
JOIN dim_card k USING (card_key)
JOIN dim_merchant m USING (merchant_key)
JOIN dim_country p USING (country_key)
JOIN dim_date d USING (date_key)
JOIN dim_channel ch USING (channel_key)
