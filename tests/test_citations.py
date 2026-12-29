from app import citations


def test_page_numbers_and_repeated_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(citations, "DATASHEETS", tmp_path)
    (tmp_path / "sample.pdf").touch()
    sources = {}
    product = {"source_pdf": "sample.pdf", "source_page": 1, "specs": [{"page": 2}]}
    labeled = citations.label_sources([product, product], sources)
    assert labeled[1]["citations"]["page 2"] == "[2]"
    result = citations.format_answer("A [2], B [1], C [2]", sources)
    assert result["answer"] == "A [1], B [2], C [1]"
    assert [s["page"] for s in result["sources"]] == [2, 1]
    assert citations.format_answer("[3]", sources)["sources"] == []
    assert citations.local_pdf("../sample.pdf") is None
    assert citations.local_pdf("sample.pdf") == tmp_path / "sample.pdf"


def test_grouped_citations():
    sources = {(f"{i}.pdf", 1): i for i in range(1, 4)}
    sources.update({("Vecow.pdf", 1): 4, ("Vecow.pdf", 2): 5})
    result = citations.format_answer("Railway [4, 5]. Ports [4]. More [5,4,5].", sources)
    assert result["answer"] == "Railway [1][2]. Ports [1]. More [2][1]."
    assert [s["page"] for s in result["sources"]] == [1, 2]
    assert citations.format_answer("[5, 99]", sources)["answer"] == "[1][source unavailable]"
