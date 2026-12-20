-- 1. Une ligne = une tentative d'autorisation, acceptée ou refusée.
CREATE TABLE fact_transaction (
    transaction_id VARCHAR PRIMARY KEY,

    -- Chaque fait référence exactement une ligne de chaque dimension.
    customer_key BIGINT NOT NULL REFERENCES dim_customer(customer_key),
    card_key BIGINT NOT NULL REFERENCES dim_card(card_key),
    merchant_key BIGINT NOT NULL REFERENCES dim_merchant(merchant_key),
    country_key BIGINT NOT NULL REFERENCES dim_country(country_key),
    date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    channel_key BIGINT NOT NULL REFERENCES dim_channel(channel_key),

    -- Attributs propres à la tentative, dont l'âge à la date du paiement.
    tx_datetime TIMESTAMP NOT NULL,
    tx_type VARCHAR NOT NULL,
    response VARCHAR NOT NULL CHECK (response IN ('approved', 'declined')),
    decline_reason VARCHAR NOT NULL,
    age_band VARCHAR NOT NULL,
    fraud_case_id VARCHAR,
    fraud_type VARCHAR NOT NULL,
    fraud_report_date DATE,
    alert_action VARCHAR NOT NULL,
    analyst_decision VARCHAR NOT NULL,
    is_country_repaired BOOLEAN NOT NULL,
    is_sign_corrected BOOLEAN NOT NULL,

    -- Montants additifs en euros. Un remboursement garde son signe.
    amount_eur DECIMAL(14,2) NOT NULL,
    paid_amount_eur DECIMAL(14,2) NOT NULL,
    fraud_attempt_eur DECIMAL(14,2) NOT NULL,
    fraud_loss_eur DECIMAL(14,2) NOT NULL,
    fraud_declined_eur DECIMAL(14,2) NOT NULL,
    fraud_alerted_eur DECIMAL(14,2) NOT NULL,
    is_fraud BOOLEAN NOT NULL,
    is_alert BOOLEAN NOT NULL,
    is_alert_legit BOOLEAN NOT NULL,
    is_legit BOOLEAN NOT NULL,
    is_legit_blocked BOOLEAN NOT NULL,

    -- Solde semi-additif. Ne pas sommer les soldes successifs ou les scores.
    balance_before_eur DECIMAL(14,2) NOT NULL,
    rule_score DOUBLE,
    model_score DOUBLE,
    amount_ratio_usual DOUBLE,
    tx_count_prev_24h BIGINT NOT NULL,
    is_new_merchant BOOLEAN NOT NULL
);

-- 2. Les jointures traduisent les identifiants métier en clés techniques.
-- Les alias BY NAME associent chaque expression à sa colonne cible.
INSERT INTO fact_transaction BY NAME
SELECT t.transaction_id, c.customer_key, k.card_key, m.merchant_key,
       p.country_key, d.date_key, ch.channel_key,
       t.tx_datetime, t.tx_type, t.response,
       coalesce(nullif(t.decline_reason, ''), 'NOT_APPLICABLE') AS decline_reason,
       t.age_band, t.fraud_case_id, t.fraud_type, t.fraud_report_date,
       t.alert_action, t.analyst_decision, t.is_country_repaired, t.is_sign_corrected,

       -- 3. Règles de config/delivery_contract.csv.
       t.amount_eur,
       CASE WHEN t.response = 'approved' AND t.tx_type <> 'refund'
            THEN t.amount_eur ELSE 0 END AS paid_amount_eur,
       CASE WHEN t.is_fraud THEN t.amount_eur ELSE 0 END AS fraud_attempt_eur,
       CASE WHEN t.is_fraud AND t.response = 'approved' THEN t.amount_eur ELSE 0 END AS fraud_loss_eur,
       fraud_attempt_eur - fraud_loss_eur AS fraud_declined_eur,
       CASE WHEN t.is_fraud AND t.is_alert THEN t.amount_eur ELSE 0 END AS fraud_alerted_eur,
       t.is_fraud, t.is_alert,
       t.is_alert AND NOT t.is_fraud AS is_alert_legit,
       NOT t.is_fraud AS is_legit,
       NOT t.is_fraud AND coalesce(t.decline_reason = 'fraud_rule', false) AS is_legit_blocked,
       t.balance_before_eur, t.rule_score, NULL::DOUBLE AS model_score,
       t.amount_ratio_usual, t.tx_count_prev_24h, t.is_new_merchant
FROM src_transactions t
JOIN dim_customer c ON c.customer_pseudo_id = t.customer_pseudo_id
JOIN dim_card k ON k.card_pseudo_id = t.card_pseudo_id
JOIN dim_merchant m ON m.merchant_id = t.merchant_id
JOIN dim_country p ON p.country_code = t.country_code
JOIN dim_date d ON d.full_date = t.tx_datetime::DATE
JOIN dim_channel ch ON ch.channel = t.channel AND ch.auth_mode = t.auth_mode;
