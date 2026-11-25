"""Download the public sample databases used for evaluation into ``datasets/``.

The files are pinned to exact upstream commits so the evaluation numbers are
reproducible. Nothing here is redistributed by this repository; see
DATASETS.md for each dataset's licence.

Usage:  python scripts/fetch_datasets.py [--force]
"""

from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "datasets"

DATASETS = {
    # name: (url, role)
    "chinook": (
        "https://raw.githubusercontent.com/lerocha/chinook-database/"
        "7f67772503d71ba90f19283c38e93923addb43fa/ChinookDatabase/DataSources/Chinook_Sqlite.sqlite",
        "development",
    ),
    "northwind": (
        "https://raw.githubusercontent.com/jpwhite3/northwind-SQLite3/"
        "4f56e7f5906dfd23b25244c5bfe8fb5da6402efd/dist/northwind.db",
        "development",
    ),
    "sakila": (
        "https://raw.githubusercontent.com/bradleygrant/sakila-sqlite3/"
        "9394b42d13888c3d3d3d56cd7e9c84fadafb71c7/sakila_master.db",
        "held-out",
    ),
}


def fetch(name: str, url: str, force: bool) -> Path:
    target = DEST / f"{name}.sqlite"
    if target.exists() and not force:
        print(f"[skip] {target.name} already present")
        return target
    print(f"[get ] {name} <- {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "schemalens-fetch/0.1"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    tmp = target.with_suffix(".part")
    tmp.write_bytes(data)
    # Sanity check: must open as SQLite and contain tables.
    con = sqlite3.connect(f"file:{tmp.as_posix()}?mode=ro", uri=True)
    try:
        n = con.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
    finally:
        con.close()
    if n == 0:
        tmp.unlink()
        raise RuntimeError(f"{name}: downloaded file has no tables")
    tmp.replace(target)
    digest = hashlib.sha256(data).hexdigest()[:16]
    print(f"[ ok ] {target.name}: {len(data):,} bytes, {n} tables, sha256 {digest}...")
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="re-download even if present")
    ap.add_argument("names", nargs="*", default=list(DATASETS), help="subset to fetch")
    args = ap.parse_args(argv)
    DEST.mkdir(exist_ok=True)
    for name in args.names:
        url, _role = DATASETS[name]
        fetch(name, url, args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
