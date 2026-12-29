import re
from pathlib import Path

DATASHEETS = Path(__file__).resolve().parents[1] / "datasheets"


def local_pdf(filename):
    path = DATASHEETS / filename
    if (path.name == filename and path.suffix.lower() == ".pdf"
            and not path.is_symlink() and path.is_file()):
        return path


def label_sources(products, sources):
    """Give each retrieved PDF page a short reference for this answer."""
    labeled = []
    for product in products:
        if "source_pdf" not in product:
            continue
        item = product.copy()
        filename = item.pop("source_pdf")
        pages = {item["source_page"]} | {s["page"] for s in item["specs"]}
        item["citations"] = {}
        for page in sorted(pages):
            key = (filename, page)
            if key not in sources:
                sources[key] = len(sources) + 1
            item["citations"][f"page {page}"] = f"[{sources[key]}]"
        labeled.append(item)
    return labeled


def format_answer(text, sources):
    # Number only cited pages in the order they appear.
    available = list(sources)
    used = []

    def reference(number):
        index = number - 1
        if not 0 <= index < len(available):
            return "[source unavailable]"
        if index not in used:
            used.append(index)
        return f"[{used.index(index) + 1}]"

    def replace(match):
        numbers = dict.fromkeys(int(n) for n in match[1].split(","))
        return "".join(reference(n) for n in numbers)

    answer = re.sub(r"\[\s*(\d{1,6}(?:\s*,\s*\d{1,6})*)\s*\]", replace, text)
    refs = []
    for index in used:
        filename, page = available[index]
        refs.append({"filename": filename, "page": page, "available": bool(local_pdf(filename))})
    return {"answer": answer, "sources": refs}
