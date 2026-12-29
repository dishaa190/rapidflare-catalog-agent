PRODUCTS = """
    CREATE TABLE products (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT NOT NULL,
        source_pdf TEXT NOT NULL,
        source_page INTEGER NOT NULL DEFAULT 1,
        version INTEGER NOT NULL DEFAULT 1,
        uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP,
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        UNIQUE(name, version)
    )
"""


def initialize(db):
    # Rebuild the old table to remove filename uniqueness, preserving product IDs.
    with db:
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(products)")}
        if not columns:
            db.execute(PRODUCTS)
        elif "version" not in columns:
            db.execute(PRODUCTS.replace("CREATE TABLE products", "CREATE TABLE new_products"))
            # Original upload times weren't recorded.
            db.execute("""
                INSERT INTO new_products (id, name, description, source_pdf, source_page, uploaded_at)
                SELECT id, name, description, source_pdf, source_page, NULL FROM products
            """)
            db.execute("DROP TABLE products")
            db.execute("ALTER TABLE new_products RENAME TO products")

        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS active_product
            ON products(name) WHERE is_active = 1
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS specifications (
                product_id INTEGER NOT NULL REFERENCES products(id),
                category TEXT NOT NULL,
                attribute TEXT NOT NULL,
                raw_value TEXT NOT NULL,
                min_value REAL,
                max_value REAL,
                unit TEXT,
                page INTEGER NOT NULL,
                CHECK (min_value <= max_value)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS spec_filter ON specifications(attribute, unit, min_value, max_value)")
        db.execute("CREATE INDEX IF NOT EXISTS spec_product ON specifications(product_id)")
        db.execute("CREATE VIEW IF NOT EXISTS active_products AS SELECT * FROM products WHERE is_active = 1")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Invalid product reference")
        db.execute("PRAGMA user_version = 1")
