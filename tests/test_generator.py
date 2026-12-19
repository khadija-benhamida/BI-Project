"""Unit tests of the generator building blocks:  python -m pytest -q tests"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fraudwatch import config as C  # noqa: E402
from fraudwatch.gen_fraud import fraud_allocation  # noqa: E402
from fraudwatch.gen_legit import apply_contactless_rule  # noqa: E402
from fraudwatch.sampling import fake_pan, french_iban, french_nir, sample_lognormal  # noqa: E402
from fraudwatch.targets import TARGETS  # noqa: E402


def luhn_ok(num: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(num)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def test_pan_is_luhn_valid_and_fictional_bin():
    rng = np.random.default_rng(1)
    for _ in range(200):
        pan = fake_pan(rng, C.CARD_BIN)
        assert len(pan) == 16 and pan.startswith(C.CARD_BIN) and luhn_ok(pan)


def test_iban_check_digits():
    rng = np.random.default_rng(2)
    for _ in range(200):
        iban = french_iban(rng, C.BANK_CODE)
        assert iban.startswith("FR") and len(iban) == 27
        moved = iban[4:] + iban[:4]
        digits = "".join(str(int(c, 36)) for c in moved)
        assert int(digits) % 97 == 1


def test_nir_key_including_corsica():
    rng = np.random.default_rng(3)
    for dept, commune in (("75", "75056"), ("2A", "2A004"), ("2B", "2B033")):
        nir = french_nir(rng, "F", 1990, 7, dept, commune)
        body, key = nir[:13], int(nir[13:])
        assert key == 97 - int(body.replace("2A", "19").replace("2B", "18")) % 97


def test_truncated_lognormal_keeps_mean_and_cap():
    rng = np.random.default_rng(4)
    x = sample_lognormal(rng, np.full(200_000, 30.0), 0.55, 50.0)
    assert x.max() <= 50.0
    assert abs(x.mean() - 30.0) < 0.3


def test_contactless_cumulative_rule():
    """RTS 2018/389 art. 11: 6th consecutive tap, or a tap passing 150 EUR cumulated, needs the PIN."""
    ts = pd.date_range("2025-01-01 10:00", periods=8, freq="h")
    tx = pd.DataFrame({"cidx": 0, "ts": ts, "channel": "contactless", "amount": 10.0, "auth_mode": "none"})
    out = apply_contactless_rule(tx.copy())
    assert out["contactless_rule_applied"].tolist() == [False] * 5 + [True] + [False, False]
    tx2 = pd.DataFrame({"cidx": 0, "ts": ts[:4], "channel": "contactless", "amount": [45.0, 45.0, 45.0, 45.0],
                        "auth_mode": "none"})
    out2 = apply_contactless_rule(tx2.copy())
    assert out2["contactless_rule_applied"].tolist() == [False, False, False, True]   # 180 > 150


def test_fraud_allocation_reproduces_official_shares():
    a = fraud_allocation(TARGETS)
    v = lambda k: TARGETS[k]["value"]  # noqa: E731
    assert abs(a["share"].sum() - 1) < 1e-9
    for z, s in v("zone_fraud_share").items():
        assert abs(a.loc[a["zone"] == z, "share"].sum() - s) < 1e-9
    t = a.assign(t=a["fraud_type"].replace({"not_received": "other", "counterfeit": "other"})).groupby("t")["share"].sum()
    for k, s in v("fraud_type_share").items():
        assert abs(t[k] - s) < 1e-9
    remote = a[a["cgroup"].isin(["internet", "moto"])]["share"].sum()
    assert abs(remote - (v("fraud_value_share")["internet"] + v("fraud_value_share")["moto"])) < 1e-9
