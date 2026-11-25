import json

import pytest

from schemalens import AnalysisOptions, analyze
from schemalens.evaluation import PRF, evaluate_source, match_injections
from schemalens.sources import CSVSource, SQLiteSource

from make_messy import make_messy


def test_prf_math():
    p = PRF(tp=8, fp=2, fn=4)
    assert p.precision == pytest.approx(0.8)
    assert p.recall == pytest.approx(8 / 12)
    assert p.f1 == pytest.approx(2 * 0.8 * (8 / 12) / (0.8 + 8 / 12))
    assert PRF().precision == 1.0 and PRF().recall == 1.0


def test_evaluate_fixture_with_known_answers(shop_db, shop_csv):
    with SQLiteSource(shop_db) as truth, SQLiteSource(shop_db) as test:
        r = evaluate_source(truth, test, "shop", "sqlite")
    assert (r.pk.tp, r.pk.fp, r.pk.fn) == (5, 0, 0)
    assert (r.fk.tp, r.fk.fp, r.fk.fn) == (4, 0, 0)
    with SQLiteSource(shop_db) as truth:
        r = evaluate_source(truth, CSVSource.from_folder(shop_csv), "shop", "csv")
    assert r.fk.f1 == 1.0 and r.pk.f1 == 1.0
    assert json.dumps(r.to_dict())


def test_evaluation_explains_errors(tmp_path):
    """A declared FK the data can't support must be reported as a false
    negative with a reason, and an undeclared inferred FK as a false positive."""
    import sqlite3

    db = tmp_path / "e.sqlite"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE teams (team_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE players (player_id INTEGER PRIMARY KEY, team_id INTEGER, coach INTEGER REFERENCES teams(team_id));
        CREATE TABLE empty_child (x_id INTEGER PRIMARY KEY, team_id INTEGER REFERENCES teams(team_id));
    """)
    con.executemany("INSERT INTO teams VALUES (?,?)", [(i, f"t{i}") for i in range(1, 11)])
    con.executemany("INSERT INTO players VALUES (?,?,?)", [(i, (i % 10) + 1, (i % 3) + 1) for i in range(1, 41)])
    con.commit()
    con.close()
    with SQLiteSource(db) as truth, SQLiteSource(db) as test:
        r = evaluate_source(truth, test, "e", "sqlite")
    fn = {e["relationship"]: e["reason"] for e in r.fk_errors if e["type"] == "false_negative"}
    fp = [e["relationship"] for e in r.fk_errors if e["type"] == "false_positive"]
    assert "child table is empty" in fn["empty_child.team_id -> teams.team_id"]
    assert "players.coach -> teams.team_id" in fn
    assert fp == ["players.team_id -> teams.team_id"]  # real link the schema never declared
    assert any(e["table"] == "empty_child" and "empty" in e["reason"] for e in r.pk_errors)


def test_make_messy_injections_are_detected(shop_db, tmp_path):
    messy = tmp_path / "messy.sqlite"
    manifest = make_messy(shop_db, messy, seed=3)
    kinds = {m["kind"] for m in manifest}
    assert {"orphans", "duplicate_key", "null_key", "whitespace", "date_format", "mixed_types"} <= kinds
    assert all(m["rows"] >= 3 for m in manifest)
    # same seed, same manifest
    assert make_messy(shop_db, tmp_path / "again.sqlite", seed=3) == manifest
    with SQLiteSource(messy) as s:
        assert s.declared_primary_keys() == {}  # constraints stripped
        a = analyze(s, AnalysisOptions(ignore_declared=True))
    res = match_injections(manifest, [f.to_dict() for f in a.findings], baseline_ids=set())
    assert res["injected"] == len(manifest)
    assert res["recall"] >= 0.8


def test_match_injections_classifies_unmatched_findings():
    manifest = [{"kind": "whitespace", "table": "t", "column": "a", "rows": 3}]
    findings = [
        {"id": "whitespace:t.a", "kind": "whitespace", "table": "t", "columns": ["a"], "message": ""},
        {"id": "case_variants:t.b", "kind": "case_variants", "table": "t", "columns": ["b"], "message": "old"},
        {"id": "mixed_types:t.c", "kind": "mixed_types", "table": "t", "columns": ["c"], "message": "new"},
    ]
    res = match_injections(manifest, findings, baseline_ids={"case_variants:t.b"})
    assert res["detected"] == 1 and res["recall"] == 1.0
    assert res["pre_existing"] == ["case_variants:t.b"]
    assert [f["id"] for f in res["false_alarms"]] == ["mixed_types:t.c"]
