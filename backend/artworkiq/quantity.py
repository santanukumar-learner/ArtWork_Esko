"""Parse declared package quantities without conflating mass and volume."""

from decimal import Decimal
import re
import unicodedata


_NUMBER = r"\d+(?:[.,]\d+)?"
_MASS_UNIT = r"kg|mg|g|kilograms?|milligrams?|grams?|oz|ounces?|lbs?|pounds?"
_VOLUME_UNIT = (
    r"fl\.?\s*oz|fluid\s+ounces?|ml|cl|dl|[lℓ]|millilit(?:er|re)s?|"
    r"centilit(?:er|re)s?|decilit(?:er|re)s?|lit(?:er|re)s?"
)
_QUANTITY_UNIT = rf"{_VOLUME_UNIT}|{_MASS_UNIT}"
_UNIT_END = rf"(?!\w|\s*[/⁄]\s*(?:{_QUANTITY_UNIT})(?!\w))"
MASS_PATTERN = rf"{_NUMBER}\s*(?:{_MASS_UNIT}){_UNIT_END}"
QUANTITY_PATTERN = rf"{_NUMBER}\s*(?:{_QUANTITY_UNIT}){_UNIT_END}"
QUANTITY_LABEL_PATTERN = r"\bnet\s*(?:wt\.?|weight|mass|quantity|contents?|vol(?:ume)?\.?)(?!\w)"

MASS_RE = re.compile(rf"(?<![\w.,+-]){MASS_PATTERN}", re.I)
QUANTITY_RE = re.compile(rf"(?<![\w.,+-])({_NUMBER})\s*({_QUANTITY_UNIT}){_UNIT_END}", re.I)
QUANTITY_LABEL_RE = re.compile(QUANTITY_LABEL_PATTERN, re.I)

_UNIT_ALIASES = {
    "kg": "kg", "kilogram": "kg", "kilograms": "kg",
    "mg": "mg", "milligram": "mg", "milligrams": "mg",
    "g": "g", "gram": "g", "grams": "g",
    "oz": "oz", "ounce": "oz", "ounces": "oz",
    "lb": "lb", "lbs": "lb", "pound": "lb", "pounds": "lb",
    "floz": "fl oz", "fluidounce": "fl oz", "fluidounces": "fl oz",
    "ml": "ml", "milliliter": "ml", "milliliters": "ml", "millilitre": "ml", "millilitres": "ml",
    "cl": "cl", "centiliter": "cl", "centiliters": "cl", "centilitre": "cl", "centilitres": "cl",
    "dl": "dl", "deciliter": "dl", "deciliters": "dl", "decilitre": "dl", "decilitres": "dl",
    "l": "l", "ℓ": "l", "liter": "l", "liters": "l", "litre": "l", "litres": "l",
}


def quantity_tokens(text: str) -> list[tuple[Decimal, str]]:
    quantities = []
    for match in QUANTITY_RE.finditer(unicodedata.normalize("NFKC", text or "")):
        amount, unit = match.groups()
        # An isolated comma with three trailing digits may be a decimal or a
        # thousands separator. Do not equate it to a different printed value.
        if re.fullmatch(r"[1-9]\d{0,2},\d{3}", amount):
            continue
        unit = _UNIT_ALIASES[re.sub(r"[\s.]+", "", unit.casefold())]
        quantities.append((Decimal(amount.replace(",", ".")), unit))
    return quantities


def quantity_dimension(unit: str) -> str | None:
    if unit in {"kg", "mg", "g", "oz", "lb"}:
        return "mass"
    if unit in {"ml", "cl", "dl", "l", "fl oz"}:
        return "volume"
    return None
