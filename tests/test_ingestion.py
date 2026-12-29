import pandas as pd
from sqlalchemy import func, select

from scripts.generate_catalogs import generate
from scripts.seed_database import seed
from src.database import make_session_factory, transaction
from src.ingestion import ingest_csv, normalize_dimension, normalize_material
from src.models import SupplierProduct


def count(session):
    return session.scalar(select(func.count()).select_from(SupplierProduct))


def test_repeated_import_is_idempotent(tmp_path):
    factory = make_session_factory(f"sqlite:///{tmp_path}/t.db")
    first, second = seed(factory), seed(factory)
    assert [r.inserted for r in first] == [100, 100, 100]
    assert [(r.inserted, r.updated, r.unchanged) for r in second] == [(0, 0, 100)] * 3
    with factory() as session:
        assert count(session) == 300


def test_duplicates_and_bad_rows_are_reported(tmp_path):
    source = pd.read_csv(generate(tmp_path)[0], dtype=str, keep_default_na=False).head(3)
    source.loc[2, "unit_cost"] = "-1"
    frame = pd.concat([source, source.head(1)])
    path = tmp_path / "bad.csv"
    frame.to_csv(path, index=False)
    factory = make_session_factory(f"sqlite:///{tmp_path}/t.db")
    with transaction(factory) as session:
        report = ingest_csv(session, path)
        assert (report.inserted, len(report.duplicates), len(report.errors)) == (2, 1, 1)
        assert "row 4" in report.errors[0]


def test_missing_column_is_rejected(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("sku\n1\n")
    factory = make_session_factory(f"sqlite:///{tmp_path}/t.db")
    with transaction(factory) as session:
        assert "missing columns" in ingest_csv(session, path).errors[0]


def test_catalogs_are_reproducible(tmp_path):
    a, b = generate(tmp_path / "a"), generate(tmp_path / "b")
    assert all(x.read_bytes() == y.read_bytes() for x, y in zip(a, b))


def test_normalization():
    assert normalize_dimension("M10") == normalize_dimension("10 mm") == "10"
    assert normalize_dimension("1/2 in") == "12.7"
    assert normalize_material("SS316") == normalize_material("A4 Stainless") == "stainless_316"
