"""FraudWatch - BI & Visual Analytics project: card-fraud monitoring for a fictional French retail bank.

Package layout (each module has one job):
    paths        project folders
    logs         run log (file + console)
    io_utils     hashing, read-only freezing, CSV/JSON writers
    targets      official calibration targets (sourced figures, with page references)
    config       generator parameters (design choices, labelled [DESIGN])
    reference    download + parse open reference data (holidays, communes, INSEE, MCC)
    gen_calendar day-level calendar and activity multipliers
    gen_people   customers and cards
    gen_merchants merchants, online shops and ATMs
    gen_legit    legitimate transactions and trips abroad
    gen_fraud    fraud budget allocation and fraud cases
    rules        rule engine: scores, alerts, real-time blocks
    gen_balance  account balance (semi-additive measure)
    defects      deliberate data-quality defects + answer key
    calibration  generated data vs official targets
"""
__version__ = "1.0.0"
