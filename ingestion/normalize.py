import re
from decimal import Decimal

NUMBER = r"-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
MEASUREMENT = re.compile(
    rf"({NUMBER})(?:\s*[-–]\s*({NUMBER}))?\s*(GB/s|MB|GB|TB|W|V|°C|TOPS|TFLOPS|GbE|g)?"
)


def normalize(attribute, raw_value):
    # Match the whole cell so labels like 5G and LPDDR4 stay text.
    match = MEASUREMENT.fullmatch(raw_value.strip())
    if not match:
        return None, None, None

    low, high, unit = match.groups()
    if not unit and attribute.endswith("(GB/s)"):
        unit = "GB/s"

    # Decimal capacity units. Preserve the original string for source references.
    exponent = {"MB": -3, "TB": 3}.get(unit, 0)
    if exponent:
        unit = "GB"

    def convert(number):
        return float(Decimal(number.replace(",", "")).scaleb(exponent))

    minimum = convert(low)
    maximum = convert(high) if high else minimum
    return minimum, maximum, unit
