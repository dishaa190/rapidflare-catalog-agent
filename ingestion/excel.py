"""Write and read the category-based product catalog without a database."""
import json
import re
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path
from textwrap import wrap

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ingestion.normalize import normalize

# Use exact datasheet labels in notes even when the display header is shorter.
OVERVIEW = ["Compute Platforms", "Device Type", "Memory", "Max AI Performance (TOPS)",
            "Power Envelope", "Cooling", "Lifecycle Status"]
LABELS = {"Compute Platforms": "Platform", "Device Type": "Device type",
          "Max AI Performance (TOPS)": "Max AI (TOPS)", "Power Envelope": "Power",
          "Lifecycle Status": "Lifecycle"}
WIDTHS = {"Product": 36, "Specs": 12, "Description": 118, "Source PDF": 55, "Compute Platforms": 20,
          "Device Type": 24, "Memory": 14, "Max AI Performance (TOPS)": 15,
          "Power Envelope": 15, "Lifecycle Status": 16, "Cooling": 18}
GRID = Side(style="thin", color="FF000000")
CELL_BORDER = Border(left=GRID, right=GRID, top=GRID, bottom=GRID)


SOURCE_MAP = "Spec sources (JSON)"


def put(cell, value, *, bold=False, background=None, color="242930"):
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"
    if background:
        cell.fill = PatternFill("solid", fgColor=background)
    cell.border = CELL_BORDER
    cell.font = Font(name="Calibri", size=11, bold=bold, color=color)
    cell.alignment = Alignment(vertical="center", wrap_text=True,
                               horizontal="right" if isinstance(value, (float, int)) else "left",
                               indent=1)


def validate_product(product):
    seen = set()
    if not product["name"].strip():
        raise ValueError("Missing product name")
    for spec in product["specs"]:
        key = spec["attribute"]
        if key in seen or key in ("Product", "Specs", "Description", "Source PDF", SOURCE_MAP):
            raise ValueError(f"Duplicate or reserved label: {key}")
        seen.add(key)
        low, high, _ = normalize(key, spec["value"])
        if low is not None and low > high:
            raise ValueError(f"Reversed range: {key}")


def columns(records):
    fields = {}
    for _, product in records:
        validate_product(product)
        for spec in product["specs"]:
            key = spec["attribute"]
            low, high, unit = normalize(key, spec["value"])
            category, previous, ranged = fields.get(key, (spec["category"], None, False))
            if category != spec["category"] or (previous and unit and unit != previous):
                raise ValueError(f"Inconsistent category or unit: {key}")
            fields[key] = category, unit or previous, ranged or low != high

    yield "Product", "Product", "Catalog", "", ""
    extra = sorted(fields.keys() - set(OVERVIEW), key=lambda k: ("Super mode" if "Super mode" in k else fields[k][0], k))
    for key in OVERVIEW + extra:
        if key not in fields:
            continue
        category, unit, ranged = fields[key]
        group = "Quick comparison" if key in OVERVIEW else category
        if "Super mode" in key:
            group = "Super mode"
        for bound in (["min", "max"] if ranged else [""]):
            label = LABELS.get(key, key)
            if bound:
                label += " " + bound
            if unit and unit not in label:
                label += f" ({unit})"
            yield key, label, group, category, bound
    for key in ("Source PDF", "Description"):
        yield key, key, "Documentation", "", ""


TABS = ("Modules", "Kits", "Partner Programs", "Other")


def product_tab(product):
    values = {spec["attribute"]: spec["value"].strip() for spec in product["specs"]}
    missing = {"", "n/a", "na", "none", "unknown", "not applicable", "-", "—"}
    device = values.get("Device Type", "")
    kind = device.casefold()
    if "module" in kind:
        return "Modules"
    if "kit" in kind:
        return "Kits"
    if kind not in missing:
        return device
    if values.get("Partner Programs", "").casefold() not in missing:
        return "Partner Programs"
    return "Other"


def sheet_title(title, used):
    # Excel limits titles to 31 characters and treats names case-insensitively.
    base = re.sub(r"[\\/?:*\[\]]", "-", title).strip("' ") or "Device"
    candidate = base[:31].rstrip("' ")
    index = 2
    while candidate.casefold() in used or candidate.casefold() == "history":
        suffix = f" ({index})"
        candidate = base[:31 - len(suffix)] + suffix
        index += 1
    used.add(candidate.casefold())
    return candidate


def write_catalog(records, output):
    book = Workbook()
    book.remove(book.active)
    tabs = defaultdict(list)
    for filename, product in records:
        tabs[product_tab(product)].append((filename, product))
    if not tabs:
        tabs["Other"] = []
    used = set()
    for title in (*TABS, *sorted(tabs.keys() - set(TABS))):
        if title in tabs:
            write_sheet(book.create_sheet(sheet_title(title, used)), tabs[title])
    book.save(output)


def write_sheet(sheet, records):
    sheet.freeze_panes = "C2"
    sheet.sheet_view.zoomScale = 85
    sheet.print_title_rows = "1:1"
    sheet.print_title_cols = "A:B"
    sheet.page_setup.orientation = "landscape"
    sheet.row_dimensions[1].height = 54
    coverage = Counter(s["attribute"] for _, product in records for s in product["specs"])

    def tier(column):
        if column[0] == "Partner Programs":
            return -1
        count = coverage[column[0]]
        if count == len(records):
            return 0
        return 1 if count * 2 >= len(records) else 2

    # Stable sorting keeps related attributes and both ends of each range together.
    layout = list(columns(records))
    layout[1:-2] = sorted(layout[1:-2], key=tier)
    layout.insert(1, ("Specs", "Specs", "Catalog", "", ""))
    layout.append((SOURCE_MAP, SOURCE_MAP, "Documentation", "", ""))
    for col, (key, label, group, category, bound) in enumerate(layout, 1):
        header = sheet.cell(1, col)
        put(header, label, bold=True, background="225780", color="FFFFFF")
        dim = sheet.column_dimensions[get_column_letter(col)]
        longest = max((len(str(spec["value"])) for _, product in records
                       for spec in product["specs"] if spec["attribute"] == key), default=0)
        dim.width = WIDTHS.get(key, max(19, min(42, len(label) + 5), min(66, longest + 5)))
    sheet.column_dimensions[get_column_letter(len(layout))].width = 35

    for i, (filename, product) in enumerate(sorted(records, key=lambda r: r[1]["name"]), 2):
        specs = {s["attribute"]: s for s in product["specs"]}
        info = {"Product": product["name"], "Specs": len(specs), "Source PDF": filename, "Description": product["description"]}
        lines = 1
        for col, (key, _, group, category, bound) in enumerate(layout, 1):
            cell = sheet.cell(i, col)
            if key == SOURCE_MAP:
                mapping = {k: {field: spec[field] for field in ("page", "category", "value")}
                           for k, spec in specs.items()}
                text = json.dumps(mapping, ensure_ascii=False, separators=(",", ":"))
                if len(text) > 32767:
                    raise ValueError(f"Source mapping exceeds Excel cell limit for {filename}")
                put(cell, text)
                cell.alignment = Alignment(vertical="center", wrap_text=False, indent=1)
                continue
            value = info.get(key)
            if key in specs:
                spec = specs[key]
                raw = spec["value"]
                low, high, _ = normalize(key, raw)
                value = raw if low is None else high if bound == "max" else low
            if value is None or value == "":
                put(cell, "N/A", color="717780")
                continue
            if key == "Specs":
                put(cell, value)
                continue
            put(cell, value, bold=key == "Product" or (key == "Lifecycle Status" and value == "EOL"))
            if isinstance(value, str):
                width = sheet.column_dimensions[get_column_letter(col)].width
                lines = max(lines, len(wrap(value, int(width * 0.9) - 3)))
        sheet.row_dimensions[i].height = max(30, 15 * lines + 6)
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(layout))}{sheet.max_row}"


def read_catalog(source):
    """Read JSON-backed tabs and legacy workbooks with source notes."""
    book = load_workbook(source)
    return [record for sheet in book for record in read_sheet(sheet)]


def read_sheet(sheet):
    if sheet.cell(1, sheet.max_column).value != SOURCE_MAP:
        return read_legacy_sheet(sheet)
    headers = [cell.value for cell in sheet[1]]
    if headers[:2] != ["Product", "Specs"] or headers[-3:] != ["Source PDF", "Description", SOURCE_MAP]:
        raise ValueError("Unexpected catalog layout")
    records = []
    for row in sheet.iter_rows(min_row=2):
        name, count = row[0].value, row[1].value
        filename, description, text = (cell.value for cell in row[-3:])
        if not name or not filename or any(cell.data_type == "f" for cell in row):
            raise ValueError(f"Invalid product row {row[0].row}")
        try:
            mapping = json.loads(text)
            specs = [dict(attribute=key, category=item["category"], value=item["value"], page=item["page"])
                     for key, item in mapping.items()]
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise ValueError(f"Invalid source mapping for {name}") from error
        if count != len(specs) or any(type(s["page"]) is not int or s["page"] < 1 or
                                     not all(isinstance(s[k], str) for k in ("category", "value"))
                                     for s in specs):
            raise ValueError(f"Invalid specification data for {name}")
        product = dict(name=name, description="" if description == "N/A" else description or "", specs=specs)
        records.append((filename, product))

    # Rebuild the expected display values from the raw specifications.
    fields = {label: (key, bound) for key, label, _, category, bound in columns(records) if category}
    if len(headers[2:-3]) != len(fields) or set(headers[2:-3]) != set(fields):
        raise ValueError("Unexpected specification columns")
    for row, (_, product) in zip(sheet.iter_rows(min_row=2), records):
        values = {s["attribute"]: s["value"] for s in product["specs"]}
        for cell, label in zip(row[2:-3], headers[2:-3]):
            key, bound = fields[label]
            expected = "N/A"
            if key in values:
                low, high, _ = normalize(key, values[key])
                expected = values[key] if low is None else high if bound == "max" else low
            if cell.value != expected:
                raise ValueError(f"Source mismatch at {cell.coordinate}")
    return records


def read_legacy_sheet(sheet):
    header_row = 2 if sheet.title == "Products" else 1
    headers = sheet[header_row]
    if headers[0].value != "Product" or [c.value for c in headers[-2:]] != ["Source PDF", "Description"]:
        raise ValueError("Unexpected catalog layout")
    has_count = headers[1].value == "Specs" and headers[1].comment is None
    first_spec = 2 if has_count else 1
    records = []
    for row in sheet.iter_rows(min_row=header_row + 1):
        filename = row[-2].value
        name = row[0].value
        if any(c.data_type == "f" for c in row):
            raise ValueError(f"Unexpected formula on row {row[0].row}")
        if not filename or not name or not row[0].comment:
            raise ValueError(f"Missing product or source at {row[0].coordinate}")
        specs = {}
        bounds = defaultdict(set)
        for header, cell in zip(headers[first_spec:-2], row[first_spec:-2]):
            if cell.value in (None, "N/A") and cell.comment is None:
                continue
            if not header.comment or not cell.comment:
                raise ValueError(f"Missing source note at {cell.coordinate}")
            category, key, bound = header.comment.text.splitlines()
            citation, raw = cell.comment.text.split("\n", 1)
            pdf, page = citation.rsplit(" · p. ", 1)
            low, high, _ = normalize(key, raw)
            expected = raw if low is None else high if bound == "max" else low
            if pdf != filename or cell.value != expected or cell.data_type == "f":
                raise ValueError(f"Source mismatch at {cell.coordinate}")
            spec = dict(category=category, attribute=key, value=raw, page=int(page))
            if specs.setdefault(key, spec) != spec or bound in bounds[key]:
                raise ValueError(f"Conflicting values for {name} / {key}")
            bounds[key].add(bound)
        if any(b not in ({"value"}, {"min", "max"}) for b in bounds.values()):
            raise ValueError(f"Incomplete range for {name}")
        if has_count and row[1].value != len(specs):
            raise ValueError(f"Source mismatch in specification count for {name}")
        if row[0].comment.text != f"{filename} · p. 1\n{len(specs)} specifications":
            raise ValueError(f"Check product source and specification count for {name}")
        product = dict(name=name, description="" if row[-1].value == "N/A" and not row[-1].comment else (row[-1].value or ""), specs=list(specs.values()))
        validate_product(product)
        records.append((filename, product))
    return records


def workbook_product(filename, product):
    buffer = BytesIO()
    write_catalog([(filename, product)], buffer)
    buffer.seek(0)
    return read_catalog(buffer)[0][1]


def build_workbook(folder, output):
    files = sorted(Path(folder).glob("*.pdf"))
    if not files:
        raise ValueError(f"No PDFs found in {folder}")
    return build_from_files(((path.name, path) for path in files), output)


def build_from_files(files, output):
    """Accept pairs of source filenames and paths or open PDF streams."""
    from ingestion.extract import extract_pdf

    records, failures = [], {}
    names = set()
    for filename, source in files:
        try:
            product = extract_pdf(source)
            validate_product(product)
            if product["name"] in names:
                raise ValueError("Duplicate product name in batch")
            names.add(product["name"])
            records.append((filename, product))
        except Exception as error:
            failures[filename] = f"{type(error).__name__}: {error}"
    if records:
        write_catalog(records, output)
    return len(records), failures


if __name__ == "__main__":
    count, errors = build_workbook("datasheets", "catalog.xlsx")
    print(f"Wrote {count} products.")
    for filename, reason in errors.items():
        print(f"{filename}: {reason}")
    if errors:
        raise SystemExit(1)
