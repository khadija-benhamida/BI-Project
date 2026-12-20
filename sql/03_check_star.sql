-- Compare source, faits seuls et faits avec les six dimensions.
SELECT count(*), count(DISTINCT transaction_id), sum(amount_eur) FROM src_transactions
UNION ALL
SELECT count(*), count(DISTINCT transaction_id), sum(amount_eur) FROM fact_transaction
UNION ALL
SELECT count(*), count(DISTINCT transaction_id), sum(amount_eur)
FROM fact_transaction
JOIN dim_customer USING (customer_key)
JOIN dim_card USING (card_key)
JOIN dim_merchant USING (merchant_key)
JOIN dim_country USING (country_key)
JOIN dim_date USING (date_key)
JOIN dim_channel USING (channel_key);
