from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))

from schemalens import AnalysisOptions, analyze  # noqa: E402
from schemalens.sources import CSVSource, SQLiteSource, export_csv  # noqa: E402

from fixtures import build_shop  # noqa: E402


@pytest.fixture(scope="session")
def shop_db(tmp_path_factory) -> Path:
    return build_shop(tmp_path_factory.mktemp("shop") / "shop.sqlite")


@pytest.fixture(scope="session")
def shop_csv(shop_db, tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("shopcsv")
    with SQLiteSource(shop_db) as s:
        export_csv(s, folder)
    return folder


@pytest.fixture(scope="session")
def shop_analysis(shop_db):
    with SQLiteSource(shop_db) as s:
        return analyze(s, AnalysisOptions(ignore_declared=True))


@pytest.fixture(scope="session")
def shop_csv_analysis(shop_csv):
    return analyze(CSVSource.from_folder(shop_csv), AnalysisOptions(ignore_declared=True))
