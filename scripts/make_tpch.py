"""Generate the TPC-H held-out evaluation database: ``datasets/tpch.sqlite``.

TPC-H is the standard decision-support benchmark schema. Its data is produced locally by DuckDB's
built-in ``dbgen`` (scale factor 0.01: 8 tables, about 87,000 rows), so nothing is downloaded or
redistributed. Ground truth is the set of primary and foreign keys defined in the TPC-H
specification (clause 1.4.2), declared here as SQLite constraints. The evaluation harness reads
them back exactly as it does for the other databases.

Why it is a good held-out set: none of schemalens' heuristics were written with it in view, and its
naming style differs from every development set. Columns carry a table prefix (``o_custkey``
references ``customer.c_custkey``), keys end in ``key`` rather than ``id``, and ``lineitem`` has a
two-column foreign key into ``partsupp``.

The ground truth below was written from the specification *before* schemalens was ever run on this
data, and committed together with the frozen heuristics.

Needs DuckDB at generation time only (``pip install duckdb``); schemalens itself does not use it.

Usage:  python scripts/make_tpch.py [--force]
"""
from __future__ import annotations

import argparse
import datetime as dt
import decimal
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "datasets" / "tpch.sqlite"
SCALE = 0.01

# TPC-H specification, clause 1.4.2: primary keys and foreign keys.
PRIMARY_KEYS = {
    "region": ("r_regionkey",),
    "nation": ("n_nationkey",),
    "part": ("p_partkey",),
    "supplier": ("s_suppkey",),
    "partsupp": ("ps_partkey", "ps_suppkey"),
    "customer": ("c_custkey",),
    "orders": ("o_orderkey",),
    "lineitem": ("l_orderkey", "l_linenumber"),
}
FOREIGN_KEYS = {  # child table: [(child columns, parent table, parent columns)]
    "nation": [(("n_regionkey",), "region", ("r_regionkey",))],
    "supplier": [(("s_nationkey",), "nation", ("n_nationkey",))],
    "partsupp": [(("ps_partkey",), "part", ("p_partkey",)),
                 (("ps_suppkey",), "supplier", ("s_suppkey",))],
    "customer": [(("c_nationkey",), "nation", ("n_nationkey",))],
    "orders": [(("o_custkey",), "customer", ("c_custkey",))],
    "lineitem": [(("l_orderkey",), "orders", ("o_orderkey",)),
                 (("l_partkey",), "part", ("p_partkey",)),
                 (("l_suppkey",), "supplier", ("s_suppkey",)),
                 (("l_partkey", "l_suppkey"), "partsupp", ("ps_partkey", "ps_suppkey"))],
}
ORDER = ["region", "nation", "part", "supplier", "partsupp", "customer", "orders", "lineitem"]


def _sqlite_type(duck_type: str) -> str:
    t = duck_type.upper()
    if t.startswith(("INT", "BIGINT", "SMALLINT", "TINYINT")):
        return "INTEGER"
    if t.startswith(("DECIMAL", "DOUBLE", "FLOAT", "REAL")):
        return "REAL"
    if t.startswith("DATE"):
        return "DATE"
    return "TEXT"


def _value(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return v


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="rebuild even if the file exists")
    a = ap.parse_args(argv)
    if TARGET.exists() and not a.force:
        print(f"[skip] {TARGET.name} exists (use --force to rebuild)")
        return 0
    try:
        import duckdb
    except ImportError:
        print("DuckDB is needed to generate TPC-H: pip install duckdb", file=sys.stderr)
        return 1
    duck = duckdb.connect()
    duck.execute(f"CALL dbgen(sf={SCALE})")
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.unlink(missing_ok=True)
    con = sqlite3.connect(TARGET)
    con.execute("PRAGMA foreign_keys = ON")
    for t in ORDER:
        cols = duck.execute(f"DESCRIBE {t}").fetchall()     # (name, type, ...)
        defs = [f'"{c[0]}" {_sqlite_type(c[1])} NOT NULL' for c in cols]
        defs.append("PRIMARY KEY (" + ", ".join(PRIMARY_KEYS[t]) + ")")
        for child, parent, pcols in FOREIGN_KEYS.get(t, []):
            defs.append(f"FOREIGN KEY ({', '.join(child)}) REFERENCES {parent} ({', '.join(pcols)})")
        con.execute(f'CREATE TABLE "{t}" (\n  ' + ",\n  ".join(defs) + "\n)")
        rows = duck.execute(f"SELECT * FROM {t}").fetchall()
        con.executemany(f'INSERT INTO "{t}" VALUES ({", ".join("?" * len(cols))})',
                        ([_value(v) for v in r] for r in rows))
        print(f"[ ok ] {t}: {len(rows):,} rows")
    con.commit()
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    con.close()
    if bad:
        print(f"foreign_key_check found {len(bad)} violations", file=sys.stderr)
        return 1
    print(f"[ ok ] {TARGET} written; declared keys satisfied by the data")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
