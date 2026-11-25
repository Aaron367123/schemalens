"""Make a "messy migration" copy of a clean SQLite database.

The copy has no constraints (like a raw client export) and a fixed-seed set
of injected problems. A JSON manifest records exactly what was injected
where, so the evaluation can measure how many the quality checks detect.

Injected kinds (two of each where the schema allows):
  orphans        FK values pointing at parent rows that don't exist
  duplicate_key  double-loaded rows (exact copies) in a table with a single-column PK
  null_key       rows with a NULL primary key
  whitespace     leading/trailing spaces in a categorical text column
  case_variants  upper/lower-cased spellings in a categorical text column
  date_format    some ISO dates rewritten as MM/DD/YYYY
  empty_vs_null  empty strings mixed into a column that also uses NULL
  mixed_types    text such as 'TBD' in a numeric column

Targets are chosen from the *declared* schema of the clean database, so the
generator works on any SQLite file with PK/FK constraints.

Usage:  python scripts/make_messy.py clean.sqlite messy.sqlite [--seed 1]
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

PER_KIND = 2
RATE = 0.02  # share of rows touched per injection
MIN_ROWS = 3
MAX_ROWS = 500
ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def qi(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _k(n: int) -> int:
    return max(MIN_ROWS, min(MAX_ROWS, round(n * RATE)))


def copy_without_constraints(src: Path, dst: Path) -> sqlite3.Connection:
    if dst.exists():
        dst.unlink()
    s = sqlite3.connect(src)
    d = sqlite3.connect(dst)
    tables = [r[0] for r in s.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for t in tables:
        cols = [r[1] for r in s.execute(f"PRAGMA table_info({qi(t)})")]
        d.execute(f"CREATE TABLE {qi(t)} ({', '.join(qi(c) for c in cols)})")  # no types, no constraints
        rows = s.execute(f"SELECT * FROM {qi(t)}")
        d.executemany(f"INSERT INTO {qi(t)} VALUES ({', '.join('?' for _ in cols)})", rows)
    d.commit()
    s.close()
    return d


def make_messy(src: str | Path, dst: str | Path, seed: int = 1) -> list[dict]:
    src, dst = Path(src), Path(dst)
    rng = random.Random(seed)
    meta = sqlite3.connect(src)
    tables = [r[0] for r in meta.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    pks: dict[str, list[str]] = {}
    fks: list[tuple[str, str, str, str]] = []
    for t in tables:
        info = meta.execute(f"PRAGMA table_info({qi(t)})").fetchall()
        pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
        if pk:
            pks[t] = pk
        groups: dict[int, list] = {}
        for r in meta.execute(f"PRAGMA foreign_key_list({qi(t)})"):
            groups.setdefault(r[0], []).append(r)
        for g in groups.values():
            if len(g) == 1:
                parent_col = g[0][4] or (pks.get(g[0][2]) or [None])[0]
                if parent_col:
                    fks.append((t, g[0][3], g[0][2], parent_col))
    meta.close()

    con = copy_without_constraints(src, dst)
    nrows = {t: con.execute(f"SELECT COUNT(*) FROM {qi(t)}").fetchone()[0] for t in tables}
    cols = {t: [r[1] for r in con.execute(f"PRAGMA table_info({qi(t)})")] for t in tables}
    key_cols = {(t, c) for t, p in pks.items() for c in p} | {(f[0], f[1]) for f in fks}
    manifest: list[dict] = []
    touched: set[tuple[str, str]] = set()

    def rowids(t: str, where: str = "1", k: int | None = None) -> list[int]:
        ids = [r[0] for r in con.execute(f"SELECT rowid FROM {qi(t)} WHERE {where} ORDER BY rowid")]
        k = min(k or _k(nrows[t]), len(ids))
        return sorted(rng.sample(ids, k)) if k else []

    def record(kind: str, t: str, c: str, n: int, note: str = "") -> None:
        touched.add((t, c))
        manifest.append({"kind": kind, "table": t, "column": c, "rows": n, "note": note})

    def col_values(t: str, c: str) -> list:
        return [r[0] for r in con.execute(f"SELECT {qi(c)} FROM {qi(t)}")]

    # ---- orphans ---------------------------------------------------------
    cands = [f for f in fks if nrows[f[0]] >= 20 and nrows[f[2]] > 0 and f[0] != f[2]]
    rng.shuffle(cands)
    for ct, cc, pt, pc in cands[:PER_KIND]:
        parent = [v for v in col_values(pt, pc) if v is not None]
        ids = rowids(ct, f"{qi(cc)} IS NOT NULL")
        if not ids:
            continue
        if all(isinstance(v, int) for v in parent):
            bogus = [max(parent) + 1000 + i for i in range(2)]
        else:
            bogus = [f"ORPHAN{i}" for i in range(2)]
        for i, rid in enumerate(ids):
            con.execute(f"UPDATE {qi(ct)} SET {qi(cc)}=? WHERE rowid=?", (bogus[i % 2], rid))
        record("orphans", ct, cc, len(ids), f"references missing {pt}.{pc} values {bogus}")

    # ---- duplicate keys / null keys (by inserting extra rows) -------------
    single_pk = [t for t, p in pks.items() if len(p) == 1 and nrows[t] >= 20]
    rng.shuffle(single_pk)
    for t in single_pk[0::2][:PER_KIND]:  # alternate tables between the two kinds
        ids = rowids(t)
        con.execute(f"INSERT INTO {qi(t)} SELECT * FROM {qi(t)} WHERE rowid IN ({','.join(map(str, ids))})")
        record("duplicate_key", t, pks[t][0], len(ids), "exact duplicate rows inserted (double load)")
    for t in single_pk[1::2][:PER_KIND]:
        ids = rowids(t)
        c = pks[t][0]
        sel = ", ".join("NULL" if x == c else qi(x) for x in cols[t])
        con.execute(f"INSERT INTO {qi(t)} SELECT {sel} FROM {qi(t)} WHERE rowid IN ({','.join(map(str, ids))})")
        record("null_key", t, c, len(ids), "copies of rows inserted with a NULL key")

    # ---- text-column problems --------------------------------------------
    def text_columns(categorical: bool) -> list[tuple[str, str]]:
        out = []
        for t in tables:
            if nrows[t] < 20:
                continue
            for c in cols[t]:
                if (t, c) in key_cols or (t, c) in touched:
                    continue
                vals = [v for v in col_values(t, c) if v is not None]
                if not vals or not all(isinstance(v, str) for v in vals):
                    continue
                if any(v != v.strip() for v in vals) or any(ISO_DATE.match(v) for v in vals[:50]):
                    continue
                if not any(ch.isalpha() for v in vals[:50] for ch in v):
                    continue
                distinct = len(set(vals))
                if categorical and not (distinct <= 1000 and distinct / len(vals) <= 0.5 and distinct >= 2):
                    continue
                if categorical and len({v.casefold() for v in set(vals)}) < distinct:
                    continue  # already has case variants: injecting there proves nothing
                out.append((t, c))
        rng.shuffle(out)
        return out

    done = 0
    for t, c in text_columns(True):
        if done == PER_KIND:
            break
        ids = rowids(t, f"{qi(c)} IS NOT NULL")
        if len(ids) < MIN_ROWS:
            continue
        done += 1
        for i, rid in enumerate(ids):
            expr = f"' ' || {qi(c)}" if i % 3 == 0 else f"{qi(c)} || ' '"
            con.execute(f"UPDATE {qi(t)} SET {qi(c)}={expr} WHERE rowid=?", (rid,))
        record("whitespace", t, c, len(ids))
    done = 0
    for t, c in text_columns(True):
        if done == PER_KIND:
            break
        # rows whose value changes under BOTH upper() and lower() (mixed case)
        ids = rowids(t, f"{qi(c)} IS NOT NULL AND upper({qi(c)}) <> {qi(c)} AND lower({qi(c)}) <> {qi(c)}")
        if len(ids) < MIN_ROWS:
            continue
        done += 1
        for i, rid in enumerate(ids):
            fn = "upper" if i % 2 == 0 else "lower"
            con.execute(f"UPDATE {qi(t)} SET {qi(c)}={fn}({qi(c)}) WHERE rowid=?", (rid,))
        record("case_variants", t, c, len(ids))

    # ---- dates ------------------------------------------------------------
    date_cols = []
    for t in tables:
        for c in cols[t]:
            if (t, c) in touched or (t, c) in key_cols or nrows[t] < 20:
                continue
            vals = [v for v in col_values(t, c) if v is not None]
            if vals and all(isinstance(v, str) and ISO_DATE.match(v) for v in vals):
                date_cols.append((t, c))
    rng.shuffle(date_cols)
    for t, c in date_cols[:PER_KIND]:
        ids = rowids(t, f"{qi(c)} IS NOT NULL")
        if len(ids) < MIN_ROWS:
            continue
        for rid in ids:
            (v,) = con.execute(f"SELECT {qi(c)} FROM {qi(t)} WHERE rowid=?", (rid,)).fetchone()
            y, m, d = ISO_DATE.match(v).groups()
            con.execute(f"UPDATE {qi(t)} SET {qi(c)}=? WHERE rowid=?", (f"{m}/{d}/{y}", rid))
        record("date_format", t, c, len(ids), "ISO dates rewritten as MM/DD/YYYY")

    # ---- empty string vs NULL ----------------------------------------------
    nullable = [
        (t, c) for t, c in text_columns(False)
        if con.execute(f"SELECT COUNT(*) FROM {qi(t)} WHERE {qi(c)} IS NULL").fetchone()[0] > 0
    ]
    for t, c in nullable[:PER_KIND]:
        ids = rowids(t, f"{qi(c)} IS NOT NULL")
        con.execute(f"UPDATE {qi(t)} SET {qi(c)}='' WHERE rowid IN ({','.join(map(str, ids))})")
        record("empty_vs_null", t, c, len(ids), "empty strings alongside NULLs")

    # ---- mixed types -------------------------------------------------------
    numeric = []
    for t in tables:
        if nrows[t] < 20:
            continue
        for c in cols[t]:
            if (t, c) in key_cols or (t, c) in touched:
                continue
            vals = [v for v in col_values(t, c) if v is not None]
            numeric_only = vals and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals)
            if numeric_only and len(set(vals)) > 2:
                numeric.append((t, c))
    rng.shuffle(numeric)
    for t, c in numeric[:PER_KIND]:
        ids = rowids(t, f"{qi(c)} IS NOT NULL")
        for i, rid in enumerate(ids):
            con.execute(f"UPDATE {qi(t)} SET {qi(c)}=? WHERE rowid=?", (("TBD", "unknown", "12 units")[i % 3], rid))
        record("mixed_types", t, c, len(ids), "'TBD'/'unknown'/'12 units' in a numeric column")

    con.commit()
    con.close()
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inject known data-quality problems into a copy of a SQLite DB.")
    ap.add_argument("clean")
    ap.add_argument("messy")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    manifest = make_messy(args.clean, args.messy, args.seed)
    Path(args.messy).with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2))
    for m in manifest:
        print(f"{m['kind']:<14} {m['table']}.{m['column']}  ({m['rows']} rows) {m['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
