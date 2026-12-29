import json
from openpyxl import load_workbook

from ingestion.catalog import open_catalog, save_product
from ingestion.catalog import export_catalog


def test_missing_zero_and_na(tmp_path):
    database = tmp_path / "test.db"
    output = tmp_path / "test.xlsx"
    with open_catalog(database) as db:
        for name, raw in [("A", None), ("B", "0"), ("C", "N/A")]:
            specs = [] if raw is None else [
                {"category": "Compute", "attribute": "Tensor Cores", "value": raw, "page": 2}
            ]
            save_product(db, name + ".pdf", {"name": name, "description": "", "specs": specs})

    export_catalog(database, output)
    sheet = load_workbook(output).active
    col = next(cell.column for cell in sheet[1] if cell.value == "Tensor Cores")
    assert [sheet.cell(i, col).value for i in range(2, 5)] == ["N/A", 0, "N/A"]
    assert sheet.cell(2, col).comment is None
    from ingestion.excel import read_catalog
    records = read_catalog(output)
    assert records[0][1]["specs"] == []
    assert records[0][1]["description"] == ""
    assert records[2][1]["specs"][0]["value"] == "N/A"
    assert sheet.cell(3, col).data_type == "n"
    assert all(cell.comment is None for row in sheet for cell in row)
    assert json.loads(sheet[4][-1].value)["Tensor Cores"]["page"] == 2
    assert json.loads(sheet[2][-1].value) == {}


def test_download_current_version(tmp_path, monkeypatch):
    from io import BytesIO
    from app import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "DATABASE", tmp_path / "catalog.db")
    for description in ["Original", "Updated"]:
        with open_catalog(main.DATABASE) as db:
            save_product(db, "sample.pdf", {
                "name": "Sample", "description": description, "specs": []
            })
        response = main.download_catalog()
        assert response.headers["content-disposition"] == 'attachment; filename="catalog.xlsx"'
        sheet = load_workbook(BytesIO(response.body)).active
        assert sheet.max_row == 2
        assert description in [cell.value for cell in sheet[2]]
        assert not list(tmp_path.glob("*.xlsx"))


def test_excel_only_rebuild(tmp_path):
    from ingestion.catalog import import_catalog
    from ingestion.excel import read_catalog, write_catalog
    from ingestion.extract import extract_pdf
    from pathlib import Path
    import pytest

    files = sorted(Path("datasheets").glob("*.pdf"))
    if not files:
        pytest.skip("Optional local PDF collection unavailable")
    original = [(f.name, extract_pdf(f)) for f in files]
    workbook = tmp_path / "catalog.xlsx"
    write_catalog(original, workbook)

    def ordered(records):
        return sorted((filename, p["name"], p["description"],
                       sorted((s["category"], s["attribute"], s["value"], s["page"])
                              for s in p["specs"])) for filename, p in records)

    assert ordered(read_catalog(workbook)) == ordered(original)
    database = tmp_path / "fresh.db"
    assert import_catalog(workbook, database) == (len(original), {})
    download = tmp_path / "download.xlsx"
    export_catalog(database, download)
    assert ordered(read_catalog(download)) == ordered(original)


def test_modified_numeric_cell_is_flagged(tmp_path):
    import pytest
    from ingestion.excel import read_catalog, write_catalog

    product = {"name": "Test", "description": "", "specs": [
        {"category": "Memory", "attribute": "Memory", "value": "16 GB", "page": 1}
    ]}
    path = tmp_path / "test.xlsx"
    write_catalog([("test.pdf", product)], path)
    book = load_workbook(path)
    assert book.active.freeze_panes == "C2"
    assert book.active["B2"].value == 1
    assert not any(d.hidden for d in book.active.column_dimensions.values())
    book.active["C2"] = 64
    book.save(path)
    with pytest.raises(ValueError, match="Source mismatch"):
        read_catalog(path)

def test_category_tabs_and_coverage(tmp_path):
    from ingestion.excel import write_catalog, read_catalog

    records = []
    for i, device in enumerate(["System-on-Module"] * 3 + ["Board Kit", "Developer Kit", None]):
        fields = {"Device Type": device} if device else {"Partner Programs": "NVIDIA Jetson Partner Network"}
        if i < 2:
            fields["GPU Architecture"] = "Ampere"
        if i == 0:
            fields["Memory"] = "8 GB"
        specs = [dict(category="Test", attribute=k, value=v, page=1) for k, v in fields.items()]
        records.append((f"{i}.pdf", dict(name=str(i), description="", specs=specs)))
    output = tmp_path / "catalog.xlsx"
    write_catalog(records, output)
    book = load_workbook(output)
    assert book.sheetnames == ["Modules", "Kits", "Partner Programs"]
    assert [s.max_row - 1 for s in book] == [3, 2, 1]
    assert [cell.value for cell in book.active[1][2:5]] == ["Device type", "GPU Architecture", "Memory (GB)"]
    assert len(read_catalog(output)) == 6


def test_device_priority_and_fallbacks(tmp_path):
    from ingestion.excel import read_catalog, write_catalog

    records = []
    for i, device in enumerate(["Compute MODULE", "Starter kit", "N/A", "", "Edge/Server"]):
        program = "N/A" if i == 3 else "Other Alliance"
        specs = [dict(category="Ecosystem", attribute="Partner Programs", value=program, page=2)]
        if device:
            specs.append(dict(category="Identity", attribute="Device Type", value=device, page=1))
        records.append((f"{i}.pdf", dict(name=str(i), description="", specs=specs)))
    path = tmp_path / "catalog.xlsx"
    write_catalog(records, path)
    book = load_workbook(path)
    assert book.sheetnames == ["Modules", "Kits", "Partner Programs", "Other", "Edge-Server"]
    assert [s["A2"].value for s in book] == list("01234")
    assert all(s["C1"].value == "Partner Programs" for s in book)
    assert read_catalog(path) == records


def test_capacity_units_round_trip(tmp_path):
    from ingestion.catalog import import_catalog
    from ingestion.excel import write_catalog

    path = tmp_path / "catalog.xlsx"
    database = tmp_path / "catalog.db"
    records = []
    for name, raw in [("A", "100MB"), ("B", "8 GB"), ("C", "1 TB")]:
        spec = dict(category="Memory", attribute="Memory", value=raw, page=1)
        records.append((name + ".pdf", dict(name=name, description="", specs=[spec])))
    write_catalog(records, path)
    sheet = load_workbook(path).active
    assert [c.value for c in sheet["C"]] == ["Memory (GB)", 0.1, 8, 1000]
    assert json.loads(sheet[2][-1].value)["Memory"]["value"] == "100MB"
    assert import_catalog(path, database) == (3, {})
    with open_catalog(database) as db:
        assert db.execute("SELECT raw_value, min_value, max_value, unit FROM specifications "
                          "ORDER BY product_id").fetchall() == [
            ("100MB", 0.1, 0.1, "GB"), ("8 GB", 8, 8, "GB"), ("1 TB", 1000, 1000, "GB")]
