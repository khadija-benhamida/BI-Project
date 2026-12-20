-- 1. Un client par pseudonyme. La PK sert aux jointures avec les futurs faits.
-- UNIQUE interdit de donner deux clés différentes au même pseudonyme.
CREATE OR REPLACE TABLE dim_customer (
    customer_key BIGINT PRIMARY KEY,
    customer_pseudo_id VARCHAR NOT NULL UNIQUE,
    sex VARCHAR,
    customer_region VARCHAR,
    income_band VARCHAR,
    segment VARCHAR
);
INSERT INTO dim_customer
SELECT row_number() OVER (ORDER BY customer_pseudo_id),
       customer_pseudo_id, sex, customer_region, income_band, segment
FROM src_customers;

-- 2. Une carte par pseudonyme. Un client peut posséder plusieurs cartes.
CREATE OR REPLACE TABLE dim_card (
    card_key BIGINT PRIMARY KEY,
    card_pseudo_id VARCHAR NOT NULL UNIQUE,
    card_type VARCHAR NOT NULL
);
INSERT INTO dim_card
SELECT row_number() OVER (ORDER BY card_pseudo_id), card_pseudo_id, card_type
FROM src_cards;

-- 3. Un commerçant ou distributeur par identifiant.
-- La clé -1 conserve les transactions dont le commerçant est inconnu.
CREATE OR REPLACE TABLE dim_merchant (
    merchant_key BIGINT PRIMARY KEY,
    merchant_id VARCHAR NOT NULL UNIQUE,
    merchant_name VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    online_sector VARCHAR NOT NULL
);
INSERT INTO dim_merchant
SELECT row_number() OVER (ORDER BY merchant_id), merchant_id, merchant_name,
       category, coalesce(osmp_sector, 'NOT_APPLICABLE')
FROM src_merchants
UNION ALL SELECT -1, 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN';

-- 4. Un pays par code. Le référentiel contient déjà UNKNOWN.
CREATE OR REPLACE TABLE dim_country (
    country_key BIGINT PRIMARY KEY,
    country_code VARCHAR NOT NULL UNIQUE,
    country_name VARCHAR NOT NULL,
    zone VARCHAR NOT NULL
);
INSERT INTO dim_country
SELECT row_number() OVER (ORDER BY country_code), country_code, country_name, zone
FROM src_countries;

-- 5. Un jour par date, même sans transaction. Clé au format AAAAMMJJ.
CREATE OR REPLACE TABLE dim_date (
    date_key INTEGER PRIMARY KEY,
    full_date DATE NOT NULL UNIQUE,
    year SMALLINT NOT NULL,
    month SMALLINT NOT NULL,
    week_start DATE NOT NULL,
    weekday SMALLINT NOT NULL,
    is_holiday BOOLEAN NOT NULL
);
INSERT INTO dim_date
SELECT strftime(d, '%Y%m%d')::INTEGER, d::DATE, year(d), month(d),
       date_trunc('week', d)::DATE, isodow(d),
       EXISTS (SELECT 1 FROM src_holidays h WHERE h.date::DATE = d::DATE)
FROM generate_series(DATE '2024-01-01', DATE '2025-12-31', INTERVAL 1 DAY) t(d);

-- 6. Une ligne par couple canal / authentification, même si plusieurs
-- transactions utilisent ce couple. Regroupement selon delivery_contract.csv.
CREATE OR REPLACE TABLE dim_channel (
    channel_key BIGINT PRIMARY KEY,
    channel VARCHAR NOT NULL,
    auth_mode VARCHAR NOT NULL,
    channel_group VARCHAR NOT NULL,
    UNIQUE (channel, auth_mode)
);
INSERT INTO dim_channel
SELECT row_number() OVER (ORDER BY channel, auth_mode), channel, auth_mode,
       CASE WHEN channel IN ('proximity_chip', 'contactless', 'mobile')
            THEN 'proximity' ELSE channel END
FROM (SELECT DISTINCT channel, auth_mode FROM src_transactions);
