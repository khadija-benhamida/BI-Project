"""Official calibration targets - the single source of truth for every real-world figure.

Each target carries its label:
  SOURCE   read on the cited official page (PDF page numbers; OSMP PDF page = printed page + 2)
  COMPUTED our arithmetic on sourced figures (formula in 'note')
Never put a number here without a source. Design choices live in config.py.
"""

OSMP25 = "OSMP annual report 2025 (Banque de France), https://www.banque-france.fr/fr/system/files/2026-09/Rapport_2025_de_l_OSMP.pdf"
OSMP24 = "OSMP annual report 2024, https://www.banque-france.fr/system/files/2025-09/OSMP-2024_VF.pdf"
ECB = "ECB payment statistics API (data-api.ecb.europa.eu)"
CB24 = "Groupement des Cartes Bancaires, rapport d'activite 2024, https://www.cartes-bancaires.com/wp-content/uploads/2025/07/RapportActivite2024.pdf"
FEVAD25 = "Fevad bilan e-commerce 2025, https://www.fevad.com/bilan-du-e-commerce-en-france-les-francais-ont-depense-pres-de-200-milliards-deuros-sur-internet-en-2025/"
RTS = "Commission Delegated Regulation (EU) 2018/389, https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32018R0389"


def T(value, label, source, note=""):
    return {"value": value, "label": label, "source": source, "note": note}


TARGETS = {
    # ---------------- overall (cards issued in France, 2025)
    "fraud_rate_value": T(0.00047, "SOURCE", OSMP25 + " p.17; press release p.1", "0.047 %"),
    "fraud_rate_value_2024": T(0.000531, "SOURCE", OSMP25 + " chart G11 bis, PDF p.16 (printed p.14)",
                               "0.0531 %. Corrected on 2026-12-19: 0.051 was an axis label of the chart, read by mistake"),
    "avg_card_payment_eur": T(43.0, "COMPUTED", OSMP25 + " annex T5 p.107", "1,005,191,537 kEUR / 23,378,967 k payments"),
    "fraud_rate_count_payments": T(0.000282, "COMPUTED", OSMP25 + " T8 p.113, T5 p.107", "6,582,317 / 23,378,967,000"),
    "avg_fraud_payment_eur": T(66.0, "SOURCE", OSMP25 + " annex T3 p.105"),
    "avg_fraud_withdrawal_eur": T(410.0, "SOURCE", OSMP25 + " annex T3 p.105"),
    "avg_fraud_contactless_eur": T(30.0, "SOURCE", OSMP25 + " annex T3 p.105"),
    "avg_fraud_mobile_eur": T(65.0, "SOURCE", OSMP25 + " annex T3 p.105"),

    # ---------------- channel shares of transaction VALUE (2025, chart G10 p.15)
    "value_share": T({"proximity_chip": 0.36, "contactless": 0.16, "mobile": 0.07,
                      "internet": 0.27, "moto": 0.01, "atm": 0.13},
                     "SOURCE", OSMP25 + " G10 p.15", "MOTO 'about 1 %'"),
    # ---------------- channel shares of FRAUD value (G10 p.15)
    "fraud_value_share": T({"proximity": 0.13, "internet": 0.70, "moto": 0.08, "atm": 0.09},
                           "SOURCE", OSMP25 + " G10 p.15, text p.17"),
    # ---------------- fraud rates by channel (value)
    "fraud_rate_channel": T({"proximity": 0.00011, "contactless": 0.00009, "mobile": 0.000092,
                             "internet": 0.00124, "moto": 0.00322, "atm": 0.00033},
                            "SOURCE", OSMP25 + " text p.17, annex T3 p.105"),

    # ---------------- geography (G13 p.18 and text p.18)
    "zone_value_share": T({"domestic": 0.893, "eea": 0.078, "international": 0.029}, "SOURCE", OSMP25 + " G13 p.18"),
    "zone_fraud_share": T({"domestic": 0.497, "eea": 0.273, "international": 0.230}, "SOURCE", OSMP25 + " G13 p.18"),
    "zone_fraud_rate": T({"domestic": 0.00026, "eea": 0.00164, "international": 0.00376}, "SOURCE", OSMP25 + " text p.18"),
    "domestic_remote_share_of_domestic_fraud": T(0.64, "SOURCE", OSMP25 + " text p.20"),
    "domestic_remote_share_of_domestic_value": T(0.23, "SOURCE", OSMP25 + " text p.20"),
    "domestic_lost_stolen_share_of_domestic_fraud": T(0.33, "SOURCE", OSMP25 + " text p.19"),
    "domestic_remote_fraud_rate": T(0.00072, "SOURCE", OSMP25 + " text p.20 and annex T11"),

    # ---------------- fraud typology (share of fraud value, G16 p.19)
    "fraud_type_share": T({"number_misappropriation": 0.72, "lost_stolen": 0.20, "other": 0.08},
                          "SOURCE", OSMP25 + " G16 p.19", "split of the 8 % 'other' not confirmed"),

    # ---------------- authentication, domestic internet (p.20-21)
    "domestic_internet_rate_by_auth": T({"sca_3ds": 0.0003, "3ds_exempt": 0.0006, "non_3ds": 0.0013},
                                        "SOURCE", OSMP25 + " G22 and text p.21"),
    "domestic_internet_fraud_rate": T(0.00066, "SOURCE", OSMP25 + " G19 and text p.20"),

    # ---------------- domestic internet fraud share by sector (G21 p.21) and remote fraud rate by sector (T11)
    "sector_fraud_share_domestic_internet": T({
        "general_retail": 0.24, "services": 0.20, "travel_transport": 0.16, "topup_p2p": 0.09,
        "telephony": 0.07, "home_equipment": 0.07, "miscellaneous": 0.06, "tech_cultural": 0.04,
        "online_gaming": 0.03, "health_beauty": 0.02, "insurance": 0.01, "food": 0.01},
        "SOURCE", OSMP25 + " G21 p.21"),
    "sector_fraud_rate_domestic_remote": T({
        "tech_cultural": 0.00156, "topup_p2p": 0.00114, "online_gaming": 0.00096, "telephony": 0.00093,
        "home_equipment": 0.00087, "services": 0.00080, "travel_transport": 0.00059, "general_retail": 0.00046,
        "health_beauty": 0.00046, "food": 0.00041, "miscellaneous": 0.00041, "insurance": 0.00035},
        "SOURCE", OSMP25 + " annex T11 (printed p.115)"),

    # ---------------- normal behaviour
    "payments_per_card_year": T(201.0, "COMPUTED", OSMP25 + " T5 p.107; " + ECB + " PCN.A.FR.PCS_ALL.1.PN",
                                "23,378,967,000 payments / 116,201,650 cards (perimeters differ slightly)"),
    "withdrawals_per_card_year": T(8.7, "COMPUTED", ECB + " PAY ATM 2025 / PCN cards", "1,012.9 M / 116.2 M"),
    "avg_withdrawal_eur": T(128.0, "COMPUTED", ECB + " PAY ATM 2025", "129.6 bn EUR / 1,012.9 M"),
    "avg_contactless_eur": T(17.8, "COMPUTED", OSMP24 + " annex T1", "2024: 204 bn EUR / 11,454 M (incl. mobile)"),
    "avg_internet_eur": T(58.4, "COMPUTED", OSMP24 + " annex T5", "2024: 242.16 bn EUR / 4,144.5 M"),
    "avg_moto_eur": T(155.0, "COMPUTED", OSMP24 + " annex T5", "2024: 14.87 bn EUR / 95.7 M"),
    "contactless_share_count": T(0.546, "COMPUTED", OSMP24 + " annex T1", "2024: 11,454 / 20,982 (incl. mobile)"),
    "card_type_mix": T({"debit": 0.758, "deferred_debit": 0.133, "credit": 0.110}, "COMPUTED",
                       ECB + " PCN 2025", "94.8 / 16.6 / 13.7 M normalised (categories may overlap)"),
    "ecommerce_avg_basket_eur": T(62.0, "SOURCE", FEVAD25),

    # ---------------- legal rules embedded in the data
    "contactless_single_limit_eur": T(50.0, "SOURCE", RTS + " art. 11"),
    "contactless_cumulative_limit_eur": T(150.0, "SOURCE", RTS + " art. 11"),
    "contactless_consecutive_limit": T(5, "SOURCE", RTS + " art. 11"),
    "low_value_remote_exemption_eur": T(30.0, "SOURCE", RTS + " art. 16"),
    "dispute_deadline_days": T(395, "SOURCE", "Code monetaire et financier L133-24 (13 months; read on a secondary site, verify on Legifrance)"),
}


def value(key):
    return TARGETS[key]["value"]
