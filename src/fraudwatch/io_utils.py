"""Small reusable I/O helpers: hashing, freezing files read-only, downloading with provenance."""
import hashlib
import os
import stat
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER_AGENT = "fraudwatch-student-bi-project"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make_writable(path: Path) -> None:
    if path.exists():
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)


def freeze(path: Path) -> None:
    """Set a file read-only (the raw zone must stay intact)."""
    os.chmod(path, stat.S_IREAD)


def download(url: str, dest: Path, timeout: int = 120) -> dict:
    """Download url to dest and return a provenance record (url, file, bytes, sha256, UTC date)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    make_writable(dest)
    dest.write_bytes(data)
    return {
        "file": dest.name,
        "url": url,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "downloaded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def write_checksums(folder: Path, out_name: str = "CHECKSUMS.txt") -> Path:
    lines = []
    for p in sorted(folder.iterdir()):
        if p.is_file() and p.name != out_name:
            lines.append(f"{sha256(p)}  {p.name}")
    out = folder / out_name
    make_writable(out)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")   # LF: readable by `sha256sum -c`
    return out
