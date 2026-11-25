"""Copy the package source and sample data into demo/ so the static page can
load them with relative URLs. Run after changing anything in src/schemalens/.

    python scripts/sync_demo.py

tests/test_demo_sync.py fails if demo/py/ drifts from src/schemalens/.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "schemalens"
DEMO = ROOT / "demo"
PY = DEMO / "py" / "schemalens"
SAMPLES = DEMO / "samples"

CHINOOK_NOTICE = """Chinook Database sample (CSV export of the SQLite edition), redistributed under its licence:

Copyright (c) 2008-2024 Luis Rocha

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

Source: https://github.com/lerocha/chinook-database (commit 7f67772)
"""


def main() -> int:
    if PY.exists():
        shutil.rmtree(PY)
    PY.mkdir(parents=True)
    files = sorted(p.name for p in SRC.glob("*.py"))
    for name in files:
        shutil.copyfile(SRC / name, PY / name)
    (DEMO / "py" / "manifest.json").write_text(json.dumps({"package": "schemalens", "files": files}, indent=2) + "\n")

    chinook_db = ROOT / "datasets" / "chinook.sqlite"
    chinook_dir = SAMPLES / "chinook"
    if chinook_db.exists():
        sys.path.insert(0, str(ROOT / "src"))
        from schemalens.sources import SQLiteSource, export_csv

        with SQLiteSource(chinook_db) as s:
            export_csv(s, chinook_dir)
        (chinook_dir / "LICENSE.txt").write_text(CHINOOK_NOTICE, encoding="utf-8")
    samples = {}
    for d in sorted(p for p in SAMPLES.iterdir() if p.is_dir()):
        samples[d.name] = sorted(p.name for p in d.glob("*.csv"))
    (SAMPLES / "manifest.json").write_text(json.dumps(samples, indent=2) + "\n")
    print(f"synced {len(files)} module(s) and {len(samples)} sample set(s) into demo/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
