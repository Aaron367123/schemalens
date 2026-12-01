import sqlite3

import pytest

from schemalens import AnalysisOptions, analyze
from schemalens import names as N
from schemalens.sources import CSVSource, SQLiteSource


def _analyze_texts(texts: dict[str, str]):
    return analyze(CSVSource.from_texts(texts), AnalysisOptions(ignore_declared=True))


def _csv(header: str, rows) -> str:
    return header + "\n" + "\n".join(",".join(str(x) for x in r) for r in rows) + "\n"


# --- naming -----------------------------------------------------------------

def test_name_helpers():
    assert N.norm("Customer_ID") == "customerid"
    assert N.tokens("ShipVia") == ["ship", "via"]
    assert N.singular("categories") == "category"
    assert N.singular("addresses") == "address"
    assert "orderdetail" in N.table_stems("Order Details")
    assert N.is_own_key_name("CustomerId", "Customers")
    assert N.is_own_key_name("id", "anything")
    assert N.refers_to_other_table("ArtistId", "Album", ["Album", "Artist"]) == "Artist"


@pytest.mark.parametrize(
    "child, parent_table, parent_col, minimum",
    [
        ("CustomerId", "Customer", "CustomerId", 1.0),
        ("customer_id", "customers", "id", 1.0),
        ("manager_staff_id", "staff", "staff_id", 0.85),
        ("SupportRepId", "Employee", "EmployeeId", 0.7),
        ("ShipVia", "Shippers", "ShipperID", 0.5),
        ("Quantity", "Products", "ProductID", 0.0),
        ("rental_duration", "rental", "rental_id", 0.0),   # describes a rental, doesn't point at one
    ],
)
def test_name_evidence(child, parent_table, parent_col, minimum):
    score, why = N.name_evidence(child, parent_table, parent_col)
    assert score >= minimum and why
    if minimum == 0.0:
        assert score == 0.0


# --- keys -------------------------------------------------------------------

def test_shop_primary_keys(shop_analysis):
    pks = {t: (k.columns if k else None) for t, k in shop_analysis.primary_keys.items()}
    assert pks == {
        "categories": ("category_id",),
        "customers": ("customer_id",),
        "order_items": ("order_id", "product_id"),
        "orders": ("order_id",),
        "products": ("product_id",),
    }


def test_id_column_outranks_other_unique_columns(shop_analysis):
    cands = shop_analysis.candidates["customers"]
    assert cands[0].columns == ("customer_id",)
    email = next(k for k in cands if k.columns == ("email",))
    assert email.score < cands[0].score
    assert any("first column" in r for r in cands[0].reasons)


def test_composite_key_for_junction_table(shop_analysis):
    k = shop_analysis.primary_keys["order_items"]
    assert k.exact and any("junction" in r for r in k.reasons)


def test_long_unique_text_is_penalised():
    rows = [(i, f"A fairly long free-text description number {i} of something") for i in range(1, 11)]
    a = _analyze_texts({"notes": _csv("note_id,body", rows)})
    body = next(k for k in a.candidates["notes"] if k.columns == ("body",))
    assert any("long text" in r for r in body.reasons)
    assert a.primary_keys["notes"].columns == ("note_id",)


def test_broken_key_is_reported_as_approximate():
    rows = [(i, f"n{i}") for i in range(1, 41)] + [(7, "dup"), (8, "dup2")]
    a = _analyze_texts({"widgets": _csv("widget_id,name", rows)})
    k = a.primary_keys["widgets"]
    assert k.columns == ("widget_id",) and not k.exact and k.duplicate_values == 2


def test_empty_table_has_no_key():
    a = _analyze_texts({"empty": "a,b\n"})
    assert a.primary_keys["empty"] is None and a.candidates["empty"] == []


# --- relationships ----------------------------------------------------------

def _rels(a):
    return {(r.child_table, r.child_columns[0], r.parent_table, r.parent_columns[0]) for r in a.relationships}


def _films(n_films=40, rental_duration=None, language_ids=None):
    """A small Sakila-shaped schema for the rules learned from the Sakila evaluation."""
    films = [(i, f"Film {i}", (rental_duration or [3, 4, 5, 6, 7])[i % 5], (language_ids or [1])[i % len(language_ids or [1])])
             for i in range(1, n_films + 1)]
    return {
        "film": _csv("film_id,title,rental_duration,language_id", films),
        "language": _csv("language_id,name", [(i, f"Lang{i}") for i in range(1, 7)]),
        "category": _csv("category_id,name", [(i, f"Cat{i}") for i in range(1, 9)]),
        # every film has exactly one category, so film_id alone is unique here
        "film_category": _csv("film_id,category_id", [(i, i % 8 + 1) for i in range(1, n_films + 1)]),
        "rental": _csv("rental_id,film_id", [(i, i % n_films + 1) for i in range(1, 121)]),
        "staff": _csv("staff_id,name", [(1, "Mike"), (2, "Jon")]),
        "store": _csv("store_id,manager_staff_id", [(1, 1), (2, 2)]),
    }


def test_junction_key_found_even_when_one_column_is_unique():
    a = _analyze_texts(_films())
    assert a.primary_keys["film_category"].columns == ("film_id", "category_id")
    rels = _rels(a)
    assert ("film_category", "film_id", "film", "film_id") in rels
    assert ("film", "film_id", "film_category", "film_id") not in rels   # not the reverse direction


def test_attribute_named_after_a_table_is_not_a_reference():
    rels = _rels(_analyze_texts(_films()))
    assert not any(c == "rental_duration" for _, c, _, _ in rels)


def test_own_key_does_not_reference_a_column_of_its_own_table():
    rels = _rels(_analyze_texts(_films()))
    assert ("store", "store_id", "store", "manager_staff_id") not in rels
    assert ("store", "manager_staff_id", "staff", "staff_id") in rels


def test_single_valued_column_named_after_a_key_is_still_a_reference():
    rels = _rels(_analyze_texts(_films(language_ids=[1])))
    assert ("film", "language_id", "language", "language_id") in rels


def test_one_to_one_extension_table_keeps_its_single_key():
    # customer_detail.customer_id is unique and named after customers: still this table's key,
    # because no junction-style composite exists to replace it.
    texts = {
        "customers": _csv("customer_id,name", [(i, f"C{i}") for i in range(1, 31)]),
        "customer_detail": _csv("customer_id,notes,score", [(i, f"note {i}", i % 4) for i in range(1, 31)]),
    }
    a = _analyze_texts(texts)
    assert a.primary_keys["customer_detail"].columns == ("customer_id",)
    assert ("customer_detail", "customer_id", "customers", "customer_id") in _rels(a)


def test_shop_relationships_exact(shop_analysis, shop_csv_analysis):
    from fixtures import TRUE_FKS

    assert _rels(shop_analysis) == TRUE_FKS
    assert _rels(shop_csv_analysis) == TRUE_FKS


def test_orphans_are_tolerated_and_counted(shop_analysis):
    r = next(r for r in shop_analysis.relationships if r.child_table == "orders")
    assert r.orphan_rows == 2 and r.orphan_values == [999]
    assert 0.9 <= r.containment < 1.0
    assert r.confidence >= 0.9


def test_small_integer_column_is_not_a_foreign_key(shop_analysis):
    # order_items.qty (1..4) is fully contained in categories.category_id (1..4)
    assert not any(r.child_columns == ("qty",) for r in shop_analysis.relationships)
    scored = shop_analysis.diagnostics.get(("order_items", "qty"), [])
    assert scored and all(r.confidence < 0.55 for r in scored)
    assert any("distinct value" in e for e in scored[0].evidence)


def test_primary_key_column_is_not_made_a_child():
    # dept.dept_id (1..5) is contained in emp.emp_id (1..20) but is dept's own key
    emp = _csv("emp_id,name,dept_id", [(i, f"e{i}", (i % 5) + 1) for i in range(1, 21)])
    dept = _csv("dept_id,title", [(i, f"d{i}") for i in range(1, 6)])
    a = _analyze_texts({"emp": emp, "dept": dept})
    assert _rels(a) == {("emp", "dept_id", "dept", "dept_id")}


def test_self_reference_needs_naming_evidence():
    rows = [(i, f"p{i}", "" if i < 3 else (i % 2) + 1, "" if i < 3 else (i % 2) + 1) for i in range(1, 31)]
    emp = _csv("employee_id,name,manager_id,code_x", rows)
    a = _analyze_texts({"employees": emp})
    rels = _rels(a)
    assert ("employees", "manager_id", "employees", "employee_id") in rels  # role word 'manager'
    assert not any(c == "code_x" for _, c, _, _ in rels)  # same values, no naming evidence


def test_role_named_foreign_key_and_ambiguity():
    # SupportRepId-style: values {3,4,5} exist in several integer keys
    staff = _csv("employee_id,name", [(i, f"s{i}") for i in range(1, 9)])
    genre = _csv("genre_id,name", [(i, f"g{i}") for i in range(1, 26)])
    cust = _csv("customer_id,support_rep_id", [(i, 3 + i % 3) for i in range(1, 60)])
    a = _analyze_texts({"employee": staff, "genre": genre, "customer": cust})
    assert ("customer", "support_rep_id", "employee", "employee_id") in _rels(a)


def test_int_vs_text_key_compares_as_strings():
    parent = _csv("code_id,label", [("01581", "a"), ("01730", "b"), ("02116", "c"), ("10019", "d")])
    child = _csv("row_id,code_id", [(i, ["01581", "01730", "02116", "10019"][i % 4]) for i in range(1, 21)])
    a = _analyze_texts({"codes": parent, "facts": child})
    assert ("facts", "code_id", "codes", "code_id") in _rels(a)


def test_declared_constraints_are_used_unless_ignored(shop_db):
    with SQLiteSource(shop_db) as s:
        a = analyze(s)
    assert a.declared_used
    assert all(r.origin == "declared" for r in a.relationships)
    assert a.primary_keys["order_items"].declared


def test_unique_violation_in_declared_sqlite_pk(tmp_path):
    db = tmp_path / "d.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE t (code TEXT PRIMARY KEY, v INT)")  # TEXT PKs may hold NULLs in SQLite
    con.executemany("INSERT INTO t VALUES (?,?)", [("a", 1), ("b", 2), (None, 3)])
    con.commit()
    con.close()
    with SQLiteSource(db) as s:
        a = analyze(s)
    assert any(f.kind == "null_in_key" for f in a.findings)
