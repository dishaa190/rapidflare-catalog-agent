import pdfplumber


def extract_pdf(file):
    with pdfplumber.open(file) as pdf:
        # The first line is the product name. The description ends at the table heading.
        text = pdf.pages[0].extract_text()
        intro, _ = text.split("\nSpecifications\n", 1)
        name, _, description = intro.partition("\n")

        specs = []
        for page in pdf.pages:
            rows = page.extract_table()
            if not rows or rows[0] != ["Spec type", "Attribute", "Value"]:
                raise ValueError(f"Unexpected table on page {page.page_number}")

            for category, attribute, value in rows[1:]:
                specs.append({
                    "category": category,
                    "attribute": attribute.replace("\n", " "),
                    "value": value.replace("\n", " "),
                    "page": page.page_number,
                })

    return {
        "name": name,
        "description": description.replace("\n", " "),
        "specs": specs,
    }
