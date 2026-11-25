import json
import subprocess
import sys

import pytest

from schemalens.cli import main


@pytest.mark.parametrize("cmd", ["profile", "infer", "quality"])
@pytest.mark.parametrize("src", ["shop_db", "shop_csv"])
def test_text_commands(cmd, src, request, capsys):
    path = request.getfixturevalue(src)
    assert main([cmd, str(path), "--ignore-declared"]) == 0
    out = capsys.readouterr().out
    assert {"profile": "order_date", "infer": "Relationships (4)", "quality": "orphaned_rows"}[cmd] in out


@pytest.mark.parametrize(
    "cmd, fmt, marker",
    [
        ("infer", "mermaid", "erDiagram"),
        ("infer", "dot", "digraph schema"),
        ("infer", "ddl", "CREATE TABLE"),
        ("infer", "md", "## Relationships"),
        ("profile", "md", "## Column profiles"),
        ("quality", "md", "## Data-quality findings"),
        ("report", "md", "## ER diagram"),
    ],
)
def test_formats(cmd, fmt, marker, shop_csv, capsys):
    assert main([cmd, str(shop_csv), "--format", fmt]) == 0
    assert marker in capsys.readouterr().out


def test_json_format_parses(shop_db, capsys):
    assert main(["infer", str(shop_db), "--ignore-declared", "-f", "json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert len(d["relationships"]) == 4 and "columns" not in d["tables"][0]


def test_report_writes_html(shop_db, tmp_path):
    out = tmp_path / "r.html"
    assert main(["report", str(shop_db), "--ignore-declared", "--out", str(out)]) == 0
    html = out.read_text(encoding="utf-8")
    assert "erDiagram" in html and "orders.customer_id" in html


def test_fail_on_exit_code(shop_db, shop_csv, tmp_path, capsys):
    assert main(["quality", str(shop_db), "--ignore-declared", "--fail-on", "high"]) == 1
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "t.csv").write_text("t_id,v\n1,a\n2,b\n3,c\n")
    assert main(["quality", str(clean), "--fail-on", "low"]) == 0


def test_export_csv_command(shop_db, tmp_path):
    assert main(["export-csv", str(shop_db), str(tmp_path / "x")]) == 0
    assert sorted(p.name for p in (tmp_path / "x").iterdir())[0] == "categories.csv"


def test_bad_source_is_a_clean_error(tmp_path, capsys):
    assert main(["profile", str(tmp_path / "nope.sqlite")]) == 2
    assert "error" in capsys.readouterr().err


def test_console_script_entry_point(shop_db):
    r = subprocess.run([sys.executable, "-m", "schemalens.cli", "infer", str(shop_db), "-f", "mermaid"],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and r.stdout.startswith("erDiagram")
