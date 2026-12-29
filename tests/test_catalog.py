import sqlite3

import pytest

from ingestion.catalog import build_catalog
from ingestion.normalize import normalize


@pytest.mark.parametrize("attribute, raw, expected", [
    ("Memory", "4 GB", (4, 4, "GB")),
    ("Power Envelope", "7.5–15 W", (7.5, 15, "W")),
    ("Memory", "100MB", (0.1, 0.1, "GB")),
    ("Memory", "1024 MB", (1.024, 1.024, "GB")),
    ("Onboard Storage", "1 TB", (1000, 1000, "GB")),
    ("Memory", "100–500 MB", (0.1, 0.5, "GB")),
    ("Memory Bandwidth (GB/s)", "25.6", (25.6, 25.6, "GB/s")),
    ("GPU CUDA Cores", "1,024", (1024, 1024, None)),
    ("Tensor Cores", "0", (0, 0, None)),
    ("Min Operating Temp (device)", "-25 °C", (-25, -25, "°C")),
    ("Cellular", "5G", (None, None, None)),
])
def test_normalize(attribute, raw, expected):
    assert normalize(attribute, raw) == expected


def test_reimport(tmp_path, monkeypatch):
    (tmp_path / "sample.pdf").touch()
    database = tmp_path / "test.db"
    product = {
        "name": "Sample", "description": "",
        "specs": [{"category": "Power", "attribute": "Power Envelope",
                   "value": "5–10 W", "page": 2}],
    }
    monkeypatch.setattr("ingestion.extract.extract_pdf", lambda path: product)
    build_catalog(tmp_path, database)
    build_catalog(tmp_path, database)
    with sqlite3.connect(database) as db:
        assert db.execute("""
            SELECT source_pdf, page, raw_value, min_value, max_value, unit
            FROM products JOIN specifications ON products.id = product_id
        """).fetchall() == [("sample.pdf", 2, "5–10 W", 5, 10, "W")]


def test_version_history(tmp_path):
    from ingestion.catalog import open_catalog, save_product

    database = tmp_path / "versions.db"
    memory = {"category": "Memory", "attribute": "Memory", "value": "4 GB", "page": 1}
    product = {"name": "Nano", "description": "", "specs": [memory]}
    with open_catalog(database) as db:
        assert save_product(db, "nano.pdf", product) == (1, "created")
        assert save_product(db, "copy.pdf", product) == (1, "unchanged")
        memory["value"] = "8 GB"
        assert save_product(db, "nano.pdf", product) == (2, "created")

    memory.update(value="16 GB", page=None)
    with pytest.raises(sqlite3.IntegrityError), open_catalog(database) as db:
        save_product(db, "new.pdf", product)

    with open_catalog(database) as db:
        assert db.execute("""
            SELECT version, is_active, raw_value FROM products JOIN specifications
            ON products.id = product_id ORDER BY version
        """).fetchall() == [(1, 0, "4 GB"), (2, 1, "8 GB")]
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE products SET is_active = 1 WHERE version = 1")


def test_batch_isolates_failures(tmp_path, monkeypatch):
    for name in ["a", "broken", "invalid", "z"]:
        (tmp_path / f"{name}.pdf").touch()

    def extract(path):
        if path.stem == "broken":
            raise ValueError("Missing table")
        value = "40–10 W" if path.stem == "invalid" else "10–40 W"
        return {
            "name": path.stem, "description": "",
            "specs": [{"category": "Power", "attribute": "Power Envelope",
                       "value": value, "page": 1}],
        }

    monkeypatch.setattr("ingestion.extract.extract_pdf", extract)
    database = tmp_path / "test.db"
    processed, failures = build_catalog(tmp_path, database)
    assert processed == 2
    assert failures["broken.pdf"] == "ValueError: Missing table"
    assert "Reversed range" in failures["invalid.pdf"]
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT name FROM products ORDER BY name").fetchall() == [("a",), ("z",)]
        assert db.execute("SELECT count(*) FROM specifications").fetchone() == (2,)
