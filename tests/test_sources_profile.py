import sqlite3

import pytest

from schemalens import values as V
from schemalens.profile import profile_table
from schemalens.sources import CSVSource, SQLiteSource, open_source, sampled_scan


def test_sqlite_source_metadata(shop_db):
    with SQLiteSource(shop_db) as s:
        assert s.tables() == ["categories", "customers", "order_items", "orders", "products"]
        assert s.row_count("orders") == 80
        assert s.declared_primary_keys()["order_items"] == ("order_id", "product_id")
        fks = {(f.child_table, f.child_columns, f.parent_table) for f in s.declared_foreign_keys()}
        assert ("orders", ("customer_id",), "customers") in fks
        assert len(fks) == 4


def test_csv_source_matches_sqlite_shape(shop_csv):
    s = CSVSource.from_folder(shop_csv)
    assert s.tables() == ["categories", "customers", "order_items", "orders", "products"]
    assert s.row_count("orders") == 80
    assert s.declared_primary_keys() == {}
    row = next(s.scan("orders"))
    assert all(v is None or isinstance(v, str) for v in row)


def test_csv_sniffs_delimiter_bom_and_duplicate_headers(tmp_path):
    (tmp_path / "people.csv").write_bytes("﻿id;name;name;\n1;Ann;A;\n2;;B;x\n".encode())
    s = CSVSource.from_folder(tmp_path)
    assert s.columns("people") == ["id", "name", "name_2", "column_4"]
    rows = list(s.scan("people"))
    assert rows[0] == ("1", "Ann", "A", None)  # empty field -> NULL
    assert rows[1] == ("2", None, "B", "x")


def test_csv_from_texts_and_quoted_newlines():
    s = CSVSource.from_texts({"t": 'a,b\n1,"multi\nline"\n2,x\n'})
    assert s.row_count("t") == 2
    assert list(s.scan("t", ["b"])) == [("multi\nline",), ("x",)]


def test_open_source_dispatch(shop_db, shop_csv, tmp_path):
    assert open_source(shop_db).kind == "sqlite"
    assert open_source(shop_csv).kind == "csv"
    assert open_source(shop_csv / "orders.csv").tables() == ["orders"]
    bad = tmp_path / "x.bin"
    bad.write_bytes(b"nope")
    with pytest.raises(ValueError):
        open_source(bad)
    with pytest.raises(FileNotFoundError):
        open_source(tmp_path / "missing.sqlite")


def test_sampled_scan_is_deterministic_and_evenly_spread(tmp_path):
    db = tmp_path / "big.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE t (n INTEGER)")
    con.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(1000)])
    con.commit()
    con.close()
    with SQLiteSource(db) as s:
        a = [r[0] for r in sampled_scan(s, "t", ["n"], 100)]
        b = [r[0] for r in sampled_scan(s, "t", ["n"], 100)]
        assert a == b and len(a) == 100
        assert a[0] == 0 and a[-1] >= 980  # spans the whole table, not just the head
        tp = profile_table(s, "t", max_rows=100)
        assert tp.sampled and tp.rows == 1000 and tp.rows_profiled == 100


def test_profile_column_statistics(shop_db):
    with SQLiteSource(shop_db) as s:
        orders = profile_table(s, "orders")
        customers = profile_table(s, "customers")
        products = profile_table(s, "products")
    oid = orders.column("order_id")
    assert oid.inferred_type == V.INT and oid.is_unique and oid.min == 101 and oid.max == 180
    assert oid.int_density == 1.0
    status = orders.column("status")
    assert status.nulls == 2 and status.blanks == 2
    date = orders.column("order_date")
    assert date.inferred_type == V.DATE
    assert date.date_formats["YYYY-MM-DD"] == 78
    assert customers.column("email").inferred_type == V.EMAIL
    assert customers.column("country").whitespace_padded == 1
    price = products.column("price")
    assert price.inferred_type == V.FLOAT and price.type_share == pytest.approx(11 / 12)
    assert products.column("sku").patterns[0][0] == "A{3}-9{4}"


def test_csv_and_sqlite_profiles_agree(shop_analysis, shop_csv_analysis):
    for t, tp in shop_analysis.tables.items():
        other = shop_csv_analysis.tables[t]
        for c in tp.columns:
            o = other.column(c.name)
            # CSV can't tell '' from NULL, so compare missing values in total
            assert c.inferred_type == o.inferred_type, (t, c.name)
            assert c.nulls + c.blanks == o.nulls + o.blanks, (t, c.name)
            assert set(c.canonical_counts()) == set(o.canonical_counts()), (t, c.name)
