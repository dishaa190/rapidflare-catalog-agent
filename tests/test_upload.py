from pathlib import Path

import pytest
from fastapi import UploadFile

from app import main
from ingestion.catalog import open_catalog


def test_upload_twice(tmp_path, monkeypatch):
    pdf = Path(__file__).resolve().parents[1] / "datasheets/Vecow_EAC_2100_datasheet.pdf"
    if not pdf.exists():
        pytest.skip("Vecow sample PDF unavailable")

    monkeypatch.setattr(main, "DATABASE", tmp_path / "catalog.db")
    for _ in range(2):
        with pdf.open("rb") as stream:
            result = main.upload_pdf(UploadFile(stream, filename=pdf.name, size=pdf.stat().st_size))
        assert result["product"] == "EAC-2100"
        assert result["spec_count"] == 43

    with open_catalog(main.DATABASE) as db:
        assert db.execute("SELECT count(*) FROM products").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM specifications").fetchone() == (43,)
        assert db.execute("""
            SELECT min_value, max_value, unit FROM specifications
            WHERE attribute = 'Power Input'
        """).fetchone() == (9, 50, "V")


def test_direct_excel_skips_invalid_pdf_without_database(tmp_path, monkeypatch):
    from io import BytesIO
    from ingestion.excel import read_catalog

    pdf = Path(__file__).resolve().parents[1] / "datasheets/Vecow_EAC_2100_datasheet.pdf"
    if not pdf.exists():
        pytest.skip("Vecow sample PDF unavailable")
    monkeypatch.setattr(main, "DATABASE", tmp_path / "unused.db")
    response = main.ingest([UploadFile(BytesIO(b"bad"), filename="bad.pdf"),
                            UploadFile(BytesIO(pdf.read_bytes()), filename=pdf.name)])
    assert response.headers["X-Skipped-Indices"] == "0"
    records = read_catalog(BytesIO(response.body))
    assert len(records) == 1 and records[0][0] == pdf.name
    assert not main.DATABASE.exists()
