import pytest

from app import retrieval
from ingestion.catalog import open_catalog, save_product


@pytest.fixture
def get(tmp_path, monkeypatch):
    monkeypatch.setattr(retrieval, "DATABASE", tmp_path / "catalog.db")
    with open_catalog(retrieval.DATABASE) as db:
        for name, memory in [("A", 8), ("A", 16), ("B", 4)]:
            save_product(db, name + ".pdf", {
                "name": name, "description": "Sample",
                "specs": [
                    {"category": "Memory", "attribute": "Memory", "value": f"{memory} GB", "page": 2},
                    {"category": "Power", "attribute": "Power Envelope", "value": "5–25 W", "page": 1},
                    {"category": "Compute", "attribute": "GPU", "value": "Maxwell", "page": 1},
                ],
            })
    return retrieval.get_product_specs


def test_compare_active_products(get):
    a, b = get(attributes=["Memory"])
    assert a["version"] == 2
    assert a["source_pdf"] == "A.pdf"
    assert a["specs"][0]["page"] == 2
    assert "description" not in a
    assert [p["specs"][0]["raw_value"] for p in (a, b)] == ["16 GB", "4 GB"]
    assert get(product_ids=[1]) == []
    assert get(product_ids=[a["id"], b["id"]], attributes=["Memory"]) == [a, b]


def test_description_and_missing_specs(get):
    result, = get(product_names=["a"], attributes=[], include_description=True)
    assert result["description"] == "Sample"
    assert result["specs"] == []
    assert get(product_names=["B"], attributes=["Cooling"])[0]["specs"] == []


def test_combined_filters(get):
    filters = [
        {"attribute": "Memory", "op": ">=", "value": 16, "unit": "GB"},
        {"attribute": "GPU", "op": "=", "value": "maxwell"},
    ]
    result, = get(filters=filters, attributes=["Power Envelope"])
    assert result["name"] == "A"
    assert len(result["specs"]) == 1
    filters[0]["unit"] = "MB"
    assert get(filters=filters) == []


def test_power_cap(get):
    cap = {"attribute": "Power Envelope", "op": "<=", "value": 10}
    assert get(filters=[cap]) == []
    assert len(get(filters=[dict(cap, bound="min")])) == 2
    assert len(get(filters=[dict(cap, value=25)])) == 2


def test_reject_invalid_operator(get):
    with pytest.raises(ValueError):
        get(filters=[{"attribute": "Memory", "op": "OR", "value": 1}])


def test_prompt_fields_exclude_products(get):
    assert retrieval.catalog_fields()["attributes"] == ["GPU", "Memory", "Power Envelope"]
    assert len(get(attributes=["Memory"])) == 2


def test_category_lookup(get):
    with open_catalog(retrieval.DATABASE) as db:
        db.execute("INSERT INTO specifications (product_id, category, attribute, raw_value, page) "
                   "SELECT id, 'Memory', 'Memory Type', 'LPDDR5', 1 FROM active_products")
    assert len(get(attributes=["Memory"])[0]["specs"]) == 1
    assert len(get(attributes=["category:Memory"])[0]["specs"]) == 2
    specs = get(attributes=["compute", "Power Envelope"])[0]["specs"]
    assert {s["attribute"] for s in specs} == {"GPU", "Power Envelope"}


def test_empty_product_selectors(get):
    products = get(attributes=[])
    assert get(product_names=[], product_ids=[], attributes=[]) == products
    assert get(product_names=[], attributes=["Product Line"]) == products
    assert get(product_ids=[], product_names=["A"], attributes=[]) == products[:1]
    assert get(product_names=[], product_ids=[products[1]["id"]], attributes=[]) == products[1:]
    assert get(product_names=["unknown"], product_ids=[]) == []
    assert get(product_names=[], filters=[{"attribute": "Memory", "op": ">=", "value": 16}],
               attributes=[]) == products[:1]


def test_certification_filter(get):
    with open_catalog(retrieval.DATABASE) as db:
        db.execute("INSERT INTO specifications (product_id, category, attribute, raw_value, page) "
                   "SELECT id, 'Compliance', 'Certifications', 'CE, FCC, EN50155, EN50121-3-2', 1 "
                   "FROM active_products WHERE name = 'A'")
    def matches(value):
        return get(filters=[{"attribute": "Certifications", "op": "=", "value": value}])

    for value in ["EN 50155", "en50121-3-2", "CE", "CE, FCC, EN50155, EN50121-3-2"]:
        assert [p["name"] for p in matches(value)] == ["A"]
    for value in ["EN501", "EN50121", "FCC Class A", ""]:
        assert not matches(value)


def test_query(get):
    def search(query=""):
        return get(query=query, attributes=["Memory", "GPU"], include_description=True)

    assert [p["name"] for p in search()] == ["A", "B"]
    assert search("laptop") == []
    assert search("8 GB") == []  # superseded version
    assert search("%") == []
    product, = search("Samp 16 Maxwell")
    assert product["description"] == "Sample"
    assert [s["page"] for s in product["specs"]] == [2, 1]
    assert get(product_ids=[product["id"]])[0]["name"] == "A"
    assert len(search("Power Envelope")) == 2


def test_search_partial_name_and_application(get):
    with open_catalog(retrieval.DATABASE) as db:
        for name in ["Jetson Orin NX 16GB", "Carrier"]:
            save_product(db, name + ".pdf", {
                "name": name, "description": "Railway system with Orin NX",
                "specs": [{"category": "Thermal", "attribute": "Cooling",
                           "value": "Fanless", "page": 2}],
            })
    assert [p["name"] for p in get(query="orin nx")] == [
        "Jetson Orin NX 16GB", "Carrier"]
    assert len(get(query="fanless railway")) == 2

def test_query_with_filters_and_selected_attributes(get):
    filters = [{"attribute": "Memory", "op": ">=", "value": 16, "unit": "GB"}]
    product, = get(query="sample Maxwell", filters=filters, attributes=["Power Envelope"])
    assert product["name"] == "A"
    assert "description" not in product
    assert [s["attribute"] for s in product["specs"]] == ["Power Envelope"]
    assert get(query="Maxwell", filters=filters, product_names=["B"]) == []
    assert get(query="16 gb", attributes=[])[0]["specs"] == []
    with pytest.raises(ValueError):
        get(query=["invalid"])


def test_ranked_partial_query(get):
    with open_catalog(retrieval.DATABASE) as db:
        for name in ("Jetson Nano", "Jetson Orin Nano 8GB", "Carrier"):
            save_product(db, name + ".pdf", {
                "name": name, "description": "Jetson Nano carrier board", "specs": []})
    query = "Jetson Nano carrier board compatibility"
    results = get(query=query, attributes=[])
    assert [p["name"] for p in results] == ["Jetson Nano", "Jetson Orin Nano 8GB", "Carrier"]
    assert all(p["partial_match"] for p in results)
    assert get(query=query, product_names=["A"]) == []
    assert get(query=query, filters=[{"attribute": "Memory", "op": ">=", "value": 16, "unit": "GB"}]) == []
    assert "partial_match" not in get(query="Jetson Nano")[0]


def test_attribute_keywords_and_modes(get):
    with open_catalog(retrieval.DATABASE) as db:
        for label in ["Power Envelope, Super mode", "Memory Bandwidth (GB/s)",
                      "Memory Bandwidth, Super mode (GB/s)"]:
            db.execute("INSERT INTO specifications (product_id, category, attribute, raw_value, page) "
                       "SELECT id, 'Test', ?, '10', 2 FROM active_products", (label,))

    def labels(name):
        return {s["attribute"] for s in get(attributes=[name])[0]["specs"]}

    assert labels("Power Envelope") == {"Power Envelope", "Power Envelope, Super mode"}
    assert labels("bandwidth") == labels("Memory Bandwidth (GB/s)") == {
        "Memory Bandwidth (GB/s)", "Memory Bandwidth, Super mode (GB/s)"}
    assert labels("Power Envelope, Super mode") == {"Power Envelope, Super mode"}
    assert labels("Memory") == {"Memory"}
    assert not labels("band")
