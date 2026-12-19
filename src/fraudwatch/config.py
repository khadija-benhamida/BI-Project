"""Generator parameters. Everything here is a modelling choice labelled [DESIGN] unless it is derived in code
from targets.py (official figures). Change a value here, re-run, and the calibration report shows the effect.
"""
from datetime import date

SEED = 20261210                      # [DESIGN] fixed seed: same seed -> identical files (checked by SHA-256)
N_CUSTOMERS = 6_000                  # [DESIGN] one bank, 6,000 card-holding customers
START_DATE = date(2024, 1, 1)        # [DESIGN] 24 months of activity
END_DATE = date(2025, 12, 31)
EXTRACTION_DATE = date(2026, 1, 10)  # [DESIGN] day the raw files are "exported": later fraud reports are unknown
BANK_CODE = "99999"                  # [DESIGN] fictional bank code used in IBANs
CARD_BIN = "400000"                  # [DESIGN] fictional test-style BIN used in card numbers
CARD_VALIDITY_YEARS = 3              # [DESIGN]

# ------------------------------------------------------------------ yearly calibration (fraud rate by year)
# INPUT of the generator, frozen with the data (changing it would change every raw file). 2025 = 0.047 % (OSMP 2025 p.17).
# 2024 = 0.051 % is a reading error (an axis label of chart G11 bis): the official rate is 0.0531 %. The data was kept,
# because its realised 2024 rate (0.0585 %) is closer to the true figure. Compare results with targets.py, never with this.
FRAUD_RATE_BY_YEAR = {2024: 0.00051, 2025: 0.00047}
# card payment flows grew +6.5 % in volume in 2025 (OSMP 2025 p.17, perimeter "la carte")
VOLUME_GROWTH_2025 = 1.065

# ------------------------------------------------------------------ channel means used to reach the value shares
# Derivation: value shares 2025 + average payment 43 EUR + contactless count share 54.6 %.
# Inputs of the amount draws [DESIGN], tuned so the REALISED averages match the official ones (contactless incl.
# mobile 17.8, internet 58.4, MOTO 155) after income and category multipliers; chip mean balances the value shares.
CHANNEL_MEAN_EUR = {"contactless": 17.0, "mobile": 21.0, "internet": 55.5, "moto": 155.0, "proximity_chip": 88.0}
# (tuned once on a debug run: income and category multipliers lift realised means; see calibration_report)
CHANNEL_SIGMA = {"contactless": 0.75, "mobile": 0.85, "internet": 1.05, "moto": 0.9, "proximity_chip": 1.0}
CHANNEL_UPPER_EUR = {"contactless": 50.0, "mobile": 1500.0, "internet": 6000.0, "moto": 6000.0, "proximity_chip": 6000.0}
# target COUNT shares of card payments (before the contactless cumulative rule converts some taps into chip+PIN)
PAYMENT_COUNT_SHARE = {"contactless": 0.445, "mobile": 0.144, "internet": 0.228, "moto": 0.0032, "proximity_chip": 0.180}

# ATM withdrawal amounts [DESIGN]: discrete notes, mean close to the official ~128 EUR (ECB 2025)
ATM_AMOUNTS = [20, 30, 40, 50, 60, 70, 80, 100, 120, 150, 200, 250, 300, 400, 500]
ATM_PROBS = [0.07, 0.03, 0.08, 0.12, 0.07, 0.03, 0.07, 0.17, 0.04, 0.07, 0.11, 0.03, 0.05, 0.03, 0.03]

# ------------------------------------------------------------------ geography of legitimate flows
# Derived from OSMP 2025 (zone value shares 89.3/7.8/2.9 and "domestic remote = 23 % of domestic value"):
# cross-border share of remote value = 7.5/28 ; abroad share of proximity+ATM value = 3.2/72
REMOTE_CROSS_BORDER_SHARE = 0.268
EEA_SHARE_OF_CROSS_BORDER = 0.729    # 7.8 / (7.8 + 2.9)
TRIPS_PER_YEAR = 1.6                 # [DESIGN] tuned so ~4.4 % of proximity/ATM value happens abroad
TRIP_DAYS_MIN, TRIP_DAYS_MAX = 4, 16 # [DESIGN]
EEA_COUNTRIES = {"ES": .25, "IT": .18, "PT": .10, "DE": .10, "BE": .09, "NL": .06, "GR": .05, "HR": .04,
                 "AT": .03, "IE": .03, "LU": .03, "PL": .02, "SE": .02}          # [DESIGN]
INTL_COUNTRIES = {"GB": .22, "CH": .18, "MA": .14, "US": .12, "TN": .08, "TR": .06, "CA": .05, "JP": .04,
                  "TH": .04, "AE": .04, "SN": .03}                              # [DESIGN]
ONLINE_FOREIGN_COUNTRIES = {"eea": {"IE": .3, "NL": .2, "LU": .2, "DE": .15, "ES": .15},
                            "international": {"US": .45, "GB": .25, "CN": .15, "CH": .1, "SG": .05}}  # [DESIGN]
COUNTRY_NAMES = {"FR": "France", "ES": "Spain", "IT": "Italy", "PT": "Portugal", "DE": "Germany", "BE": "Belgium",
                 "NL": "Netherlands", "GR": "Greece", "HR": "Croatia", "AT": "Austria", "IE": "Ireland",
                 "LU": "Luxembourg", "PL": "Poland", "SE": "Sweden", "GB": "United Kingdom", "CH": "Switzerland",
                 "MA": "Morocco", "US": "United States", "TN": "Tunisia", "TR": "Turkey", "CA": "Canada",
                 "JP": "Japan", "TH": "Thailand", "AE": "United Arab Emirates", "SN": "Senegal", "CN": "China",
                 "SG": "Singapore"}
TRIP_CITIES = {  # well-known tourist cities used as the location of foreign shops (no other data from them)
    "ES": ["Madrid", "Barcelona", "Valencia"], "IT": ["Rome", "Milan", "Florence"], "PT": ["Lisbon", "Porto", "Faro"],
    "DE": ["Berlin", "Munich", "Hamburg"], "BE": ["Brussels", "Antwerp", "Bruges"],
    "NL": ["Amsterdam", "Rotterdam", "Utrecht"], "GR": ["Athens", "Thessaloniki", "Heraklion"],
    "HR": ["Zagreb", "Split", "Dubrovnik"], "AT": ["Vienna", "Salzburg", "Innsbruck"], "IE": ["Dublin", "Cork", "Galway"],
    "LU": ["Luxembourg", "Esch-sur-Alzette", "Differdange"], "PL": ["Warsaw", "Krakow", "Gdansk"],
    "SE": ["Stockholm", "Gothenburg", "Malmo"], "GB": ["London", "Manchester", "Edinburgh"],
    "CH": ["Geneva", "Zurich", "Lausanne"], "MA": ["Marrakesh", "Casablanca", "Agadir"],
    "US": ["New York", "Los Angeles", "Miami"], "TN": ["Tunis", "Djerba", "Sousse"], "TR": ["Istanbul", "Antalya", "Izmir"],
    "CA": ["Montreal", "Toronto", "Quebec City"], "JP": ["Tokyo", "Kyoto", "Osaka"], "TH": ["Bangkok", "Phuket", "Chiang Mai"],
    "AE": ["Dubai", "Abu Dhabi", "Sharjah"], "SN": ["Dakar", "Saint-Louis", "Mbour"],
}
FAKER_LOCALE = {"ES": "es_ES", "IT": "it_IT", "PT": "pt_PT", "DE": "de_DE", "BE": "nl_BE", "NL": "nl_NL",
                "GR": "el_GR", "HR": "hr_HR", "AT": "de_AT", "IE": "en_IE", "LU": "fr_FR", "PL": "pl_PL",
                "SE": "sv_SE", "GB": "en_GB", "CH": "de_CH", "MA": "fr_FR", "US": "en_US", "TN": "fr_FR",
                "TR": "tr_TR", "CA": "en_CA", "JP": "ja_JP", "TH": "th_TH", "AE": "en_US", "SN": "fr_FR",
                "CN": "zh_CN", "SG": "en_US"}

# ------------------------------------------------------------------ authentication of internet payments [DESIGN]
# Flow shares solved so that the official rates 0.03 / 0.06 / 0.13 % average to the official 0.066 %:
# 0.03*s1 + 0.06*s2 + 0.13*s3 = 0.066 with s3 = 0.25  ->  s1 = 0.383, s2 = 0.367
AUTH_FLOW_DOMESTIC_INTERNET = {"sca_3ds": 0.383, "3ds_exempt": 0.367, "non_3ds": 0.250}
AUTH_FLOW_EEA_INTERNET = {"sca_3ds": 0.40, "3ds_exempt": 0.35, "non_3ds": 0.25}
AUTH_FLOW_INTL_INTERNET = {"sca_3ds": 0.15, "3ds_exempt": 0.05, "non_3ds": 0.80}   # one-leg: no SCA obligation

# ------------------------------------------------------------------ in-store categories [DESIGN]
# name: (mcc, count weight chip, count weight contactless/mobile, amount multiplier)
INSTORE_CATEGORIES = {
    "grocery":            ("5411", .26, .22, 1.30),
    "bakery":             ("5462", .02, .10, 0.25),
    "restaurant":         ("5812", .07, .06, 1.10),
    "fast_food":          ("5814", .03, .09, 0.45),
    "bar_cafe":           ("5813", .02, .07, 0.40),
    "fuel":               ("5541", .09, .05, 1.20),
    "pharmacy":           ("5912", .04, .06, 0.70),
    "clothing":           ("5651", .07, .03, 1.40),
    "department_store":   ("5311", .05, .03, 1.30),
    "home_diy":           ("5200", .06, .02, 1.70),
    "electronics":        ("5732", .03, .01, 2.60),
    "tobacco_press":      ("5993", .02, .07, 0.35),
    "health_practitioner":("8011", .04, .01, 1.10),
    "beauty_salon":       ("7230", .02, .02, 1.00),
    "sports":             ("5941", .02, .01, 1.50),
    "books":              ("5942", .01, .01, 0.80),
    "hotel":              ("7011", .02, .00, 3.50),
    "parking_transport":  ("7523", .02, .08, 0.30),
    "misc_retail":        ("5999", .05, .06, 0.90),
}

# ------------------------------------------------------------------ online sectors (OSMP sector names) [DESIGN MCCs]
ONLINE_SECTOR_MCC = {
    "general_retail": ["5399", "5964", "5311"],
    "services": ["7299", "8999", "7399"],
    "travel_transport": ["4511", "4112", "4722", "7011", "4121"],
    "topup_p2p": ["6540", "4829"],
    "telephony": ["4814"],
    "home_equipment": ["5722", "5712"],
    "miscellaneous": ["5999"],
    "tech_cultural": ["5732", "5735", "5942", "5815"],
    "online_gaming": ["7995"],
    "health_beauty": ["5977", "5912"],
    "insurance": ["6300"],
    "food": ["5499", "5814"],
}
ONLINE_SECTOR_AMOUNT_MULT = {"travel_transport": 2.2, "home_equipment": 1.8, "tech_cultural": 1.3, "insurance": 1.4,
                             "general_retail": 1.0, "services": 0.8, "topup_p2p": 1.1, "telephony": 0.9,
                             "miscellaneous": 0.8, "online_gaming": 0.7, "health_beauty": 0.6, "food": 0.6}

# ------------------------------------------------------------------ merchants [DESIGN]
N_INSTORE_MERCHANTS_FR = 3_500
N_ATM_FR = 600
N_ONLINE_MERCHANTS_FR = 420
N_ONLINE_MERCHANTS_FOREIGN = 120
N_INSTORE_MERCHANTS_PER_FOREIGN_COUNTRY = 14
N_ATM_PER_FOREIGN_COUNTRY = 3

# ------------------------------------------------------------------ customer behaviour by age [DESIGN]
AGE_BANDS = [(18, 29), (30, 49), (50, 64), (65, 120)]
CHANNEL_TILT_BY_AGE = {  # multiplicative tilt on channel propensity
    (18, 29): {"contactless": 1.15, "mobile": 2.0, "internet": 1.3, "moto": 0.5, "proximity_chip": 0.8, "atm": 0.8},
    (30, 49): {"contactless": 1.05, "mobile": 1.2, "internet": 1.15, "moto": 0.9, "proximity_chip": 0.95, "atm": 0.9},
    (50, 64): {"contactless": 0.95, "mobile": 0.6, "internet": 0.9, "moto": 1.2, "proximity_chip": 1.1, "atm": 1.1},
    (65, 120): {"contactless": 0.85, "mobile": 0.3, "internet": 0.6, "moto": 1.4, "proximity_chip": 1.3, "atm": 1.4},
}
ACTIVITY_GAMMA_SHAPE = 2.0           # heterogeneity of card use between customers
ACTIVITY_BY_AGE = {(18, 29): 1.0, (30, 49): 1.08, (50, 64): 1.0, (65, 120): 0.85}   # [DESIGN]
ATM_GAMMA_SHAPE = 1.5
TRIP_START_MONTH_WEIGHT = [0.6, 0.7, 0.9, 1.2, 1.2, 1.1, 2.6, 2.8, 1.0, 1.0, 0.8, 1.2]   # [DESIGN] summer peak
REFUND_SHARE_INTERNET = 0.015        # [DESIGN] share of internet purchases refunded 3-20 days later
PRICE_ENDING_99_SHARE = 0.25         # [DESIGN] online prices ending in .99

# ------------------------------------------------------------------ calendar multipliers [DESIGN]
WEEKDAY_MULT = {  # Monday=0
    "proximity": [0.90, 0.95, 1.00, 1.00, 1.15, 1.30, 0.55],
    "remote":    [1.10, 1.05, 1.00, 1.00, 0.95, 0.85, 1.05],
    "atm":       [0.95, 0.95, 1.00, 1.00, 1.20, 1.25, 0.65],
}
MONTH_MULT = {
    "proximity": [0.95, 0.92, 0.98, 1.00, 0.98, 1.00, 1.02, 0.92, 0.97, 1.00, 1.03, 1.22],
    "remote":    [1.00, 0.92, 0.97, 0.97, 0.95, 0.95, 0.95, 0.90, 0.98, 1.02, 1.18, 1.21],
    "atm":       [0.95, 0.92, 0.98, 1.00, 1.00, 1.02, 1.08, 1.05, 0.95, 0.98, 1.00, 1.10],
}
HOLIDAY_MULT = {"proximity": 0.60, "remote": 1.00, "atm": 0.70}
BLACK_FRIDAY_MULT = {"proximity": 1.15, "remote": 1.60, "atm": 1.05}   # Thursday..Monday around Black Friday
CHRISTMAS_MULT = {"proximity": 1.20, "remote": 1.10, "atm": 1.15}      # 10-24 December
PAYDAY_MULT = {"high": 1.08, "low": 0.94}                              # days 28..2 high, days 20..27 low
HOUR_WEIGHTS = {
    "proximity": [0.2, 0.1, 0.05, 0.05, 0.05, 0.2, 0.6, 1.5, 3, 4.5, 6, 7.5, 9, 7.5, 5.5, 5.5, 6.5, 8, 9, 7, 4, 2, 1, 0.5],
    "remote":    [1.5, 0.8, 0.4, 0.3, 0.3, 0.4, 1, 2, 3, 4, 4.5, 5, 5.5, 5.5, 5, 5, 5, 5.5, 6, 7, 8, 8.5, 7, 4],
    "atm":       [0.3, 0.1, 0.05, 0.05, 0.05, 0.2, 0.8, 2.5, 5, 7, 8.5, 9, 9, 7.5, 6.5, 6.5, 7, 8.5, 8, 6, 3.5, 2, 1, 0.5],
    "moto":      [0, 0, 0, 0, 0, 0, 0, 0.5, 4, 8, 9, 9, 7, 7, 9, 9, 8, 6, 3, 1, 0, 0, 0, 0],
    "fraud_remote": [4, 4, 4, 3.5, 3, 2.5, 2, 2, 2.5, 3, 3.5, 4, 4, 4, 4, 4, 4, 4.5, 5, 5, 5, 5, 5, 4.5],  # D3 night skew
}

# ------------------------------------------------------------------ fraud behaviour [DESIGN]
FRAUD_REMOTE_MEAN_EUR = 69.0         # derived so the average fraudulent payment is the official 66 EUR
FRAUD_CHIP_MEAN_EUR = 90.0
# [COMPUTED] from the official rates x value shares: contactless 0.009 % x 16 %, mobile 0.0092 % x 7 %,
# proximity 0.011 % x 59 % in total -> chip is the rest (split of proximity fraud value)
PROX_FRAUD_CHANNEL_SPLIT = {"contactless": 0.22, "mobile": 0.10, "proximity_chip": 0.68}
ATM_FRAUD_AMOUNTS = [200, 300, 400, 500, 600, 800]
ATM_FRAUD_PROBS = [0.15, 0.25, 0.25, 0.20, 0.10, 0.05]   # mean ~ 415 EUR vs official 410 EUR
CARD_TESTING_SHARE = 0.25            # share of number-misappropriation cases starting with a micro "test" payment
ATTACKER_GIVE_UP_AFTER_DECLINE = 0.5
UNREPORTED_SHARE_SMALL_CASES = 0.10  # cases below 15 EUR that the customer never notices (label bias)
REPORT_DELAY = {                     # lognormal (median days, sigma): D4, capped at 395 days (13 months, CMF L133-24)
    "number_misappropriation": (10.0, 0.9),
    "lost_stolen": (0.6, 0.8),
    "not_received": (12.0, 0.6),
    "counterfeit": (9.0, 0.9),
}
REPLACEMENT_CARD_DELAY_DAYS = 5
NOT_RECEIVED_REMOTE_SHARE = 6 / 78   # of remote fraud value: 'other' type (8 %) minus its proximity part

# Fictional fraud wave W1 (D7): a data breach at tech & cultural online merchants, used from 6 October 2025.
WAVE = {"id": "W1_TECH_BREACH", "start": date(2025, 10, 6), "end": date(2025, 12, 31),
        "sector": "tech_cultural", "share_of_quarter_fraud": 0.25,
        "auth_mix": {"non_3ds": 0.55, "3ds_exempt": 0.40, "sca_3ds": 0.05}, "eea_share": 0.35}

# ------------------------------------------------------------------ rule engine [DESIGN]
ALERT_SHARE_TARGET = 0.015           # ~1.5 % of transactions raise an alert
BLOCK_SCORE = 0.90                   # score >= 0.90 -> real-time decline
ALERT_SCORE = 0.50                   # score >= 0.50 -> alert for analyst review
TECHNICAL_DECLINE_RATE = 0.004       # random technical declines (network, wrong PIN...)
ANALYST_DETECTS_FRAUD = 0.85
ANALYST_WRONG_CONFIRM = 0.01
HIGH_RISK_SECTORS_IN_RULES = ["topup_p2p", "online_gaming"]   # tech_cultural deliberately missing (outdated rules)

# ------------------------------------------------------------------ data-quality defects [DESIGN]
DEFECTS = {
    "exact_duplicate": 0.006, "near_duplicate": 0.002,
    "missing_merchant": 0.015, "missing_country": 0.007, "missing_amount": 0.001,
    "date_format": 0.03, "amount_format": 0.02,
    "negative_non_refund": 0.0008, "amount_too_large": 0.0004, "future_date": 0.0004, "impossible_date": 0.0004,
    "spelling_variant": 0.06,
    "customer_duplicate": 0.003, "customer_bad_birthdate": 0.001, "customer_missing_postcode": 0.005,
    "merchant_name_variant": 0.06, "merchant_missing_mcc": 0.01,
    "confirmation_duplicate": 0.005,
}
SPELLING_VARIANTS = {
    "country": {"FR": ["France", "FRA", "fr", " FR"], "ES": ["Espagne", "ESP"], "BE": ["Belgique", "BEL"]},
    "channel": {"internet": ["e-com", "ecommerce", "E-COMMERCE", "Internet"],
                "contactless": ["sans_contact", "NFC", "Contactless"],
                "proximity_chip": ["chip", "puce", "CHIP_PIN"], "atm": ["ATM", "dab", "retrait"]},
}
