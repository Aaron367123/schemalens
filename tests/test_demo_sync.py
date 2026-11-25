"""The browser demo ships a copy of the package; it must not drift."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "schemalens"
DEMO_PY = ROOT / "demo" / "py"


def test_demo_package_matches_source():
    manifest = json.loads((DEMO_PY / "manifest.json").read_text())
    src_files = sorted(p.name for p in SRC.glob("*.py"))
    assert manifest["files"] == src_files, "run: python scripts/sync_demo.py"
    for name in src_files:
        assert (DEMO_PY / "schemalens" / name).read_bytes() == (SRC / name).read_bytes(), (
            f"demo/py/schemalens/{name} is stale: run python scripts/sync_demo.py"
        )


def test_demo_uses_relative_paths_and_pinned_cdns():
    html = (ROOT / "demo" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "demo" / "app.js").read_text(encoding="utf-8")
    assert 'src="app.js"' in html and 'href="app.css"' in html
    assert 'PYODIDE_VERSION = "0.26.4"' in js and "/pyodide/v${PYODIDE_VERSION}/full/" in js
    assert "mermaid@11.4.1" in js
    assert 'fetch("py/manifest.json")' in js and 'fetch("samples/manifest.json")' in js
    samples = json.loads((ROOT / "demo" / "samples" / "manifest.json").read_text())
    for name, files in samples.items():
        for f in files:
            assert (ROOT / "demo" / "samples" / name / f).exists()
