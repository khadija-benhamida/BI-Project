"""Reusable random-sampling and identifier helpers (pure functions, no project state)."""
import numpy as np
from scipy.stats import norm


def lognormal_mu(mean, sigma):
    """mu such that a lognormal(mu, sigma) has the given mean."""
    return np.log(mean) - sigma ** 2 / 2


def truncated_lognormal_mu(target_mean, sigma, upper, iters=60):
    """Vectorised bisection: mu such that E[X | X <= upper] = target_mean for X ~ lognormal(mu, sigma)."""
    target = np.atleast_1d(np.asarray(target_mean, dtype=float))
    lo = np.full_like(target, -10.0)
    hi = np.full_like(target, np.log(upper) + 5 * sigma)
    lu = np.log(upper)
    for _ in range(iters):
        mid = (lo + hi) / 2
        m = np.exp(mid + sigma ** 2 / 2) * norm.cdf((lu - mid - sigma ** 2) / sigma) / np.maximum(norm.cdf((lu - mid) / sigma), 1e-300)
        too_big = m > target
        hi = np.where(too_big, mid, hi)
        lo = np.where(too_big, lo, mid)
    return (lo + hi) / 2


def sample_lognormal(rng, mean, sigma, upper=None):
    """Lognormal draws with per-row mean; if upper is given, draws are truncated at upper (inverse-CDF)."""
    mean = np.asarray(mean, dtype=float)
    if upper is None:
        return rng.lognormal(lognormal_mu(mean, sigma), sigma)
    uniq, inv = np.unique(np.round(mean, 4), return_inverse=True)
    mu = truncated_lognormal_mu(uniq, sigma, upper)[inv]
    pmax = norm.cdf((np.log(upper) - mu) / sigma)
    u = rng.uniform(0, 1, size=mean.shape) * pmax
    u = np.clip(u, 1e-12, 1 - 1e-12)
    return np.minimum(np.exp(mu + sigma * norm.ppf(u)), upper)


def choice_by_group(rng, keys, pools, weights):
    """For each row key, draw one item from pools[key] with probabilities weights[key].
    keys: array of hashable keys. Returns an object array aligned with keys."""
    keys = np.asarray(keys, dtype=object)
    out = np.empty(len(keys), dtype=object)
    order = np.argsort(keys.astype(str), kind="stable")
    sk = keys[order].astype(str)
    bounds = np.flatnonzero(np.r_[True, sk[1:] != sk[:-1], True])
    for a, b in zip(bounds[:-1], bounds[1:]):
        k = keys[order[a]]
        out[order[a:b]] = rng.choice(pools[k], size=b - a, p=weights[k])
    return out


def categorical(rng, probs_matrix):
    """Row-wise categorical draw: probs_matrix shape (n, k), returns int index per row."""
    cum = np.cumsum(probs_matrix, axis=1)
    cum[:, -1] = 1.0
    u = rng.uniform(0, 1, size=(probs_matrix.shape[0], 1))
    return (u > cum).sum(axis=1)


# ------------------------------------------------------------------ identifiers (fictional, checksum-valid)

def luhn_complete(prefix: str) -> str:
    digits = [int(d) for d in prefix]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return prefix + str((10 - total % 10) % 10)


def fake_pan(rng, bin6: str) -> str:
    body = bin6 + "".join(str(x) for x in rng.integers(0, 10, size=9))
    return luhn_complete(body)


def french_iban(rng, bank_code: str) -> str:
    branch = "".join(str(x) for x in rng.integers(0, 10, size=5))
    account = "".join(str(x) for x in rng.integers(0, 10, size=11))
    rib_key = 97 - ((89 * int(bank_code) + 15 * int(branch) + 3 * int(account)) % 97)
    bban = f"{bank_code}{branch}{account}{rib_key:02d}"
    numeric = bban + "152700"            # 'F'=15, 'R'=27, then '00'
    check = 98 - int(numeric) % 97
    return f"FR{check:02d}{bban}"


def french_nir(rng, sex: str, birth_year: int, birth_month: int, dept: str, commune_insee: str) -> str:
    """Fictional NIR with the official structure and key (Corsica 2A/2B use 19/18 for the key)."""
    s = "1" if sex == "M" else "2"
    commune = commune_insee[-3:] if commune_insee else "001"
    order = f"{int(rng.integers(1, 999)):03d}"
    body = f"{s}{birth_year % 100:02d}{birth_month:02d}{dept}{commune}{order}"
    numeric = body.replace("2A", "19").replace("2B", "18")
    key = 97 - int(numeric) % 97
    return f"{body}{key:02d}"
