"""Pseudonyms: a customer or a card gets a code that cannot be turned back without the secret key (document 05).

The key comes from the environment variable FRAUDWATCH_SECRET, or from a file in the user's own folder, created once
with a random value. It is never written in the project, the logs or the outputs.
Two computers have two different keys, so their codes differ. The delivery file holds no customer or card code and is the same for all.
"""
import hashlib
import hmac
import os
import secrets
from pathlib import Path

import pandas as pd

KEY_FILE = Path.home() / ".fraudwatch" / "pseudonym.key"


def secret_key() -> bytes:
    value = os.environ.get("FRAUDWATCH_SECRET")
    if value:
        return value.encode("utf-8")
    if not KEY_FILE.exists():
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_text(secrets.token_hex(32), encoding="utf-8")
    return KEY_FILE.read_text(encoding="utf-8").strip().encode("utf-8")


def code(value: str, prefix: str, key: bytes) -> str:
    return f"{prefix}_{hmac.new(key, value.encode('utf-8'), hashlib.sha256).hexdigest()[:16]}"


def table(values: list[str], prefix: str, key: bytes) -> pd.DataFrame:
    """One line per identifier: original value and its code."""
    df = pd.DataFrame({"id": values, "pseudo_id": [code(v, prefix, key) for v in values]})
    if not df["pseudo_id"].is_unique:
        raise RuntimeError("two identifiers share the same code")
    return df
