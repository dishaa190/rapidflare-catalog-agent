import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from ingestion.excel import build_workbook, read_catalog, write_catalog
from ingestion.normalize import normalize
from ingestion.schema import initialize


@contextmanager
def open_catalog(database):
    with closing(sqlite3.connect(database)) as db, db:
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            initialize(db)
        db.execute("PRAGMA foreign_keys = ON")
        yield db


def import_catalog(workbook, database):
    records = read_catalog(workbook)
    failures = {}
    with open_catalog(database) as db:
        for filename, product in records:
            try:
                with db:
                    save_product(db, filename, product)
            except Exception as error:
                failures[filename] = f"{type(error).__name__}: {error}"
    return len(records) - len(failures), failures


def build_catalog(folder, database):
    workbook = Path(database).with_suffix(".xlsx")
    count, failures = build_workbook(folder, workbook)
    if not count:
        return 0, failures
    processed, import_errors = import_catalog(workbook, database)
    return processed, {**failures, **import_errors}


def export_catalog(database, output):
    """Create an on-demand download including uploads since the batch run."""
    with closing(sqlite3.connect(database)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT p.id, name, description, source_pdf, category, attribute, raw_value, page
            FROM active_products p LEFT JOIN specifications s ON p.id = s.product_id
            ORDER BY p.name, s.rowid
        """)
        records = {}
        for row in rows:
            product = records.setdefault(row["id"], (row["source_pdf"], {
                "name": row["name"], "description": row["description"], "specs": []
            }))[1]
            if row["attribute"]:
                product["specs"].append(dict(category=row["category"], attribute=row["attribute"],
                                             value=row["raw_value"], page=row["page"]))
    write_catalog(list(records.values()), output)


def save_product(db, filename, product):
    # Lock before reading so concurrent uploads cannot choose the same version.
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")

    current = db.execute("""
        SELECT id, version, description FROM active_products WHERE name = ?
    """, (product["name"],)).fetchone()

    version = 1
    if current:
        old_id, old_version, description = current
        previous = db.execute("""
            SELECT category, attribute, raw_value FROM specifications WHERE product_id = ?
        """, (old_id,)).fetchall()
        incoming = [(s["category"], s["attribute"], s["value"]) for s in product["specs"]]
        # Renaming a file or rearranging rows doesn't change product content.
        if description == product["description"] and sorted(previous) == sorted(incoming):
            return old_version, "unchanged"

        db.execute("UPDATE products SET is_active = 0 WHERE id = ?", (old_id,))
        version = old_version + 1

    product_id = db.execute("""
        INSERT INTO products (source_pdf, name, description, version) VALUES (?, ?, ?, ?)
    """, (filename, product["name"], product["description"], version)).lastrowid

    for spec in product["specs"]:
        low, high, unit = normalize(spec["attribute"], spec["value"])
        db.execute("""
            INSERT INTO specifications
                (product_id, category, attribute, raw_value, min_value, max_value, unit, page)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (product_id, spec["category"], spec["attribute"], spec["value"],
              low, high, unit, spec["page"]))

    return version, "created"


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--from-excel", type=Path, help="Import an existing workbook without reading PDFs")
    parser.add_argument("--database", type=Path, default=Path("catalog.db"))
    args = parser.parse_args()
    if args.from_excel:
        processed, failures = import_catalog(args.from_excel, args.database)
    else:
        processed, failures = build_catalog("datasheets", args.database)
    for filename, reason in failures.items():
        print(f"Failed {filename}: {reason}")
    print(f"Imported {processed} products.")
    if failures:
        raise SystemExit(1)
