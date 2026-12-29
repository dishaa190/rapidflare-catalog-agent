import re
import sqlite3
from contextlib import closing
from pathlib import Path

DATABASE = Path(__file__).resolve().parents[1] / "catalog.db"


# Only split fields where commas separate independent entries.
LIST_FIELDS = {"certifications", "mounting type", "m.2 slots (key / size)",
               "operating temp condition", "application domains"}


def _matches_entry(attribute, raw, value):
    def normalize(text):
        words = text.casefold().split()
        return ("" if attribute.casefold() == "certifications" else " ").join(words)

    target = normalize(value)
    return bool(target) and (target == normalize(raw) or
                             any(target == normalize(part) for part in raw.split(",")))


def _filter(condition):
    attribute = condition["attribute"]
    op = condition["op"]
    value = condition["value"]
    if op not in ("=", "<", "<=", ">", ">="):
        raise ValueError("Unsupported comparison operator")

    params = [attribute, value]
    if isinstance(value, str):
        if op != "=" or "bound" in condition or "unit" in condition:
            raise ValueError("Text filters use exact equality without units or bounds")
        if attribute.casefold() in LIST_FIELDS:
            comparison = "matches_entry(attribute, raw_value, ?)"
        else:
            comparison = "raw_value = ? COLLATE NOCASE"
    elif type(value) in (int, float):
        # By default the whole range must satisfy the comparison.
        bound = condition.get("bound", "max" if op.startswith("<") else "min")
        if bound not in ("min", "max"):
            raise ValueError("Use min or max for bound")
        comparison = f"{bound}_value {op} ?"
        if op == "=" and "bound" not in condition:
            comparison += " AND min_value = max_value"
        if "unit" in condition:
            comparison += " AND unit = ?"
            params.append(condition["unit"])
    else:
        raise ValueError("Filter values must be numbers or strings")

    return f"""EXISTS (
        SELECT 1 FROM specifications
        WHERE product_id = p.id AND attribute = ? COLLATE NOCASE AND {comparison}
    )""", params


def _attribute_selection(requested):
    """Prefer named metrics and their modes, then categories, then whole-word matches."""
    fields = catalog_fields()
    categories = {c.casefold() for c in fields["categories"]}
    labels, groups = set(), set()

    def words(text):
        return tuple(re.findall(r"\w+", text.casefold()))

    available = {label: words(label) for label in fields["attributes"]}
    bases = {label: words(re.sub(r",\s*super mode\b", "", label, flags=re.I))
             for label in available}
    for name in requested:
        if not isinstance(name, str):
            raise ValueError("Expected an attribute or category name")
        name = name.strip()
        if name.casefold().startswith("category:"):
            groups.add(name.split(":", 1)[1].strip())
            continue
        terms = words(name)
        if not terms:
            continue
        exact = {label for label in available if terms in (available[label], bases[label])}
        if exact:
            labels.update(exact)
        elif name.casefold() in categories:
            groups.add(name)
        else:
            labels.update(label for label, tokens in available.items() if set(terms).issubset(tokens))
    return sorted(labels), sorted(groups)


def get_product_specs(product_ids=None, attributes=None, filters=None,
                      include_description=False, *, product_names=None, query=""):
    """Return active products with source pages. None selects all specs, [] selects none.

    Prefer all query words across fields. Fall back to ranked partial matches.
    Empty or omitted product names and IDs leave that filter unrestricted.
    Filters are combined with AND, e.g.
    [{"attribute": "Memory", "op": ">=", "value": 16, "unit": "GB"}].
    Use exact product names, attribute keywords, or category:Memory for a full category.
    """
    params = []
    join = "s.product_id = p.id"
    if attributes is not None:
        if not isinstance(attributes, list):
            raise ValueError("attributes must be a list")
        labels, groups = _attribute_selection(attributes) if attributes else ([], [])
        placeholders = ",".join("?" for _ in labels)
        categories = ",".join("?" for _ in groups)
        join += f""" AND (
            s.attribute COLLATE NOCASE IN ({placeholders})
            OR s.category COLLATE NOCASE IN ({categories})
        )"""
        params.extend(labels + groups)

    if not isinstance(query, str):
        raise ValueError("Expected search text")
    terms = set(query.casefold().split())
    if len(terms) > 12:
        raise ValueError("Use up to 12 keywords")

    where = []
    matches = []
    search_params = []
    # Search all specs even when the caller only wants selected columns back.
    for term in terms:
        matches.append("""(
            instr(casefold(p.name), ?) OR instr(casefold(p.description), ?)
            OR EXISTS (
                SELECT 1 FROM specifications AS hit WHERE hit.product_id = p.id
                AND (instr(casefold(hit.attribute), ?) OR instr(casefold(hit.raw_value), ?))
            )
        )""")
        search_params.extend([term] * 4)

    for column, values in [("p.id", product_ids), ("p.name COLLATE NOCASE", product_names)]:
        if values is not None:
            if not isinstance(values, list):
                raise ValueError("Product IDs and names must be lists")
            if not values:
                continue
            where.append(column + " IN (" + ",".join("?" for _ in values) + ")")
            params.extend(values)

    for condition in filters or []:
        clause, args = _filter(condition)
        where.append(clause)
        params.extend(args)

    # Each term contributes at most one point, even across multiple fields.
    score = " + ".join(matches) or "0"
    if terms:
        where.append("p.hits > 0")

    # Keep products even when a requested specification is missing.
    sql = f"""
        SELECT p.hits, p.id, p.name, p.version, p.source_pdf, p.source_page,
               {"p.description," if include_description else ""}
               s.attribute, s.raw_value, s.page, s.min_value, s.max_value, s.unit
        FROM (SELECT p.*, {score} AS hits FROM active_products p) p
        LEFT JOIN specifications s ON {join}
        WHERE {" AND ".join(where) or "1"}
        ORDER BY p.name, s.rowid
    """
    products = {}
    hits = {}
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        db.create_function("casefold", 1, lambda text: (text or "").casefold())
        db.create_function("matches_entry", 3, _matches_entry)
        db.row_factory = sqlite3.Row
        for row in db.execute(sql, search_params + params):
            key = row["id"]
            if key not in products:
                hits[key] = row["hits"]
                product = {k: row[k] for k in ("id", "name", "version", "source_pdf", "source_page")}
                if include_description:
                    product["description"] = row["description"]
                product["specs"] = []
                products[key] = product
            if row["attribute"] is not None:
                products[key]["specs"].append({
                    k: row[k] for k in ("attribute", "raw_value", "page", "min_value", "max_value", "unit")
                    if row[k] is not None
                })
    results = list(products.values())
    if terms and results:
        full = [p for p in results if hits[p["id"]] == len(terms)]
        # A number and unit must not match a product on the unit alone.
        if not full and re.fullmatch(r"\s*\d+(?:\.\d+)?\s+[a-z°/]+\s*", query.casefold()):
            return []

        def rank(product):
            name = product["name"].casefold()
            name_hits = sum(t in name for t in terms)
            exact_words = len(set(name.split()) & terms)
            return (-name_hits, -exact_words, len(name.split()) - exact_words if name_hits else 0,
                    -hits[product["id"]], name)

        if full:
            return sorted(full, key=rank)
        results.sort(key=rank)
        # Limit broad fallback searches and make incomplete matches explicit.
        results = results[:5]
        for product in results:
            product["partial_match"] = True
    return results


def catalog_fields():
    """Return the active catalog vocabulary without product names."""
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT DISTINCT category, attribute FROM specifications
            JOIN active_products ON product_id = id
        """).fetchall()
    return {
        "attributes": sorted({attribute for category, attribute in rows}),
        "categories": sorted({category for category, attribute in rows}),
    }
