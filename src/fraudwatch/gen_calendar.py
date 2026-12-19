"""Day-level calendar: holidays, business days and activity multipliers per channel group."""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from . import config as C
from .paths import REFERENCE

GROUPS = ("proximity", "remote", "atm")


def load_holidays() -> dict:
    h = pd.read_csv(REFERENCE / "holidays_fr_metro.csv", dtype=str)
    return dict(zip(h["date"], h["holiday_name"]))


def black_friday(year: int) -> date:
    """Fourth Friday of November."""
    d = date(year, 11, 1)
    first_friday = d + timedelta(days=(4 - d.weekday()) % 7)
    return first_friday + timedelta(weeks=3)


def build_calendar() -> pd.DataFrame:
    """One row per day of the period with the activity multiplier of each channel group.
    Multipliers are normalised so that their mean over each year is 1, then 2025 is scaled by the volume growth."""
    holidays = load_holidays()
    days = pd.date_range(C.START_DATE, C.END_DATE, freq="D")
    cal = pd.DataFrame({"date": days})
    cal["date_str"] = cal["date"].dt.strftime("%Y-%m-%d")
    cal["year"] = cal["date"].dt.year
    cal["month"] = cal["date"].dt.month
    cal["dom"] = cal["date"].dt.day
    cal["weekday"] = cal["date"].dt.weekday
    cal["is_holiday"] = cal["date_str"].isin(holidays)
    cal["is_business_day"] = (cal["weekday"] < 5) & ~cal["is_holiday"]
    bf = {y: black_friday(y) for y in cal["year"].unique()}
    cal["is_black_friday_window"] = [
        (bf[y] - timedelta(days=1)) <= d.date() <= (bf[y] + timedelta(days=3)) for y, d in zip(cal["year"], cal["date"])
    ]
    cal["is_christmas_window"] = (cal["month"] == 12) & cal["dom"].between(10, 24)
    payday_high = (cal["dom"] >= 28) | (cal["dom"] <= 2)
    payday_low = cal["dom"].between(20, 27)
    for g in GROUPS:
        m = np.array([C.WEEKDAY_MULT[g][w] for w in cal["weekday"]])
        m *= np.array([C.MONTH_MULT[g][mo - 1] for mo in cal["month"]])
        m *= np.where(cal["is_holiday"], C.HOLIDAY_MULT[g], 1.0)
        m *= np.where(cal["is_black_friday_window"], C.BLACK_FRIDAY_MULT[g], 1.0)
        m *= np.where(cal["is_christmas_window"], C.CHRISTMAS_MULT[g], 1.0)
        m *= np.where(payday_high, C.PAYDAY_MULT["high"], np.where(payday_low, C.PAYDAY_MULT["low"], 1.0))
        s = pd.Series(m)
        m = (s / s.groupby(cal["year"]).transform("mean")).to_numpy()
        m = m * np.where(cal["year"] == 2025, C.VOLUME_GROWTH_2025, 1.0)    # (pandas 3: to_numpy() is read-only)
        cal[f"mult_{g}"] = m
    return cal


def business_days(start: str = "2023-01-01", end: str = "2027-12-31") -> np.ndarray:
    """Sorted array of business days (Mon-Fri, not a French public holiday) as datetime64[D]."""
    holidays = set(load_holidays())
    d = pd.date_range(start, end, freq="D")
    keep = (d.weekday < 5) & ~d.strftime("%Y-%m-%d").isin(holidays)
    return d[keep].values.astype("datetime64[D]")


def next_business_day(ts: pd.Series, bdays: np.ndarray) -> pd.Series:
    """Next business day strictly after each timestamp's date (refund deadline, CMF L133-18)."""
    days = ts.values.astype("datetime64[D]")
    idx = np.searchsorted(bdays, days, side="right")
    return pd.Series(bdays[idx].astype("datetime64[ns]"), index=ts.index)
