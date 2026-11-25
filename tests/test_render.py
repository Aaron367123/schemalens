import json
import re
import sqlite3

from schemalens import render
from schemalens.analyze import JSON_SCHEMA_VERSION
from schemalens.report import MERMAID_URL, to_html


def test_mermaid_er_diagram(shop_analysis):
    m = render.to_mermaid(shop_analysis)
    assert m.startswith("erDiagram\n")
    assert "int order_id PK" in m
    assert "int customer_id FK" in m
    assert 'customers ||--o{ orders : "customer_id (0.99)"' in m
    assert "int order_id PK, FK" in m  # junction column is both
    # every relationship line uses only valid identifiers
    for line in m.splitlines():
        if "--" in line:
            assert re.match(r'^\s+\w+ [|}o]{2}--[|{o]{2} \w+ : ".*"$', line), line
    keys_only = render.to_mermaid(shop_analysis, columns="keys")
    assert "email" not in keys_only and "customer_id PK" in keys_only


def test_mermaid_sanitises_identifiers():
    assert render._ident("Order Details") == "Order_Details"
    assert render._ident("1st") == "_1st"


def test_dot_output(shop_analysis):
    d = render.to_dot(shop_analysis)
    assert d.startswith("digraph schema {") and d.rstrip().endswith("}")
    assert '"orders":p1 -> "customers":p0' in d
    assert d.count("->") == len(shop_analysis.relationships)


def test_ddl_is_valid_sql_and_enforces_inferred_constraints(shop_analysis):
    ddl = render.to_ddl(shop_analysis)
    assert ddl.index('CREATE TABLE "customers"') < ddl.index('CREATE TABLE "orders"')  # parents first
    assert 'PRIMARY KEY ("order_id", "product_id")' in ddl
    assert "2 orphan row(s) must be fixed first" in ddl
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(ddl)
    fks = con.execute('PRAGMA foreign_key_list("order_items")').fetchall()
    assert {r[2] for r in fks} == {"orders", "products"}


def test_json_is_stable_and_round_trips(shop_analysis):
    d = json.loads(render.to_json(shop_analysis))
    assert d["schema_version"] == JSON_SCHEMA_VERSION
    assert set(d) >= {"tool", "source", "options", "summary", "tables", "relationships", "suggestions", "findings"}
    t = next(t for t in d["tables"] if t["name"] == "order_items")
    assert t["primary_key"]["columns"] == ["order_id", "product_id"]
    assert set(t["columns"][0]) >= {"name", "inferred_type", "null_rate", "distinct", "uniqueness", "top_values"}
    rel = d["relationships"][0]
    assert set(rel) >= {"child_table", "parent_table", "confidence", "containment", "evidence", "orphan_rows"}
    lean = json.loads(render.to_json(shop_analysis, include_profile=False))
    assert "columns" not in lean["tables"][0]


def test_markdown_and_text(shop_analysis):
    md = render.to_markdown(shop_analysis)
    for heading in ("## ER diagram", "## Primary keys", "## Relationships", "## Data-quality findings", "## Column profiles"):
        assert heading in md
    assert "```mermaid" in md
    assert "orders.customer_id" in render.text_infer(shop_analysis)
    assert "[HIGH  ] orphaned_rows" in render.text_findings(shop_analysis)
    assert "order_date" in render.text_profile(shop_analysis)


def test_html_report_is_self_contained(shop_analysis):
    h = to_html(shop_analysis)
    assert h.startswith("<!doctype html>")
    assert MERMAID_URL in h and re.search(r"mermaid@\d+\.\d+\.\d+/", MERMAID_URL)
    assert '<pre class="mermaid">erDiagram' in h
    assert "<style>" in h and "#0b1322" in h and "#5eead4" in h
    assert "orphaned_rows" in h and "schemalens-data" in h
    # only the pinned CDN script and Google Fonts are external
    externals = set(re.findall(r'(?:src|href)="(https?://[^"]+)"', h))
    assert all(u.startswith(("https://cdn.jsdelivr.net/npm/mermaid@", "https://fonts.g")) for u in externals)
