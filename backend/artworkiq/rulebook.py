from io import BytesIO
import json
from pathlib import Path
import re
from typing import Literal

from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
    requirement: str
    scope: str
    validation: Literal["presence", "contract", "protected", "minimum_font", "manual", "barcode"]
    field: str
    severity: Literal["blocker", "major", "minor"]
    country: str
    product: str
    source: str
    status: Literal["approved", "draft", "archived"]
    effective_version: int = Field(ge=1)
    human_review: bool
    threshold: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def font_threshold(self):
        if self.validation == "minimum_font" and self.threshold is None:
            raise ValueError("The font check requires a point-size threshold")
        if re.match(r"^(?:R\d+(?:-|$)|(?:PROT|REG|ALIGN|DIFF|SPEC)-)", self.id, re.I):
            raise ValueError("Company rule ID collides with a generated finding namespace")
        return self


class Rulebook(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    version: int = Field(ge=1)
    active_version: int = Field(ge=1)
    kind: Literal["demonstration company rules", "company rules"]
    rules: list[Rule] = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError("Rule IDs must be unique")
        return self


def default_book() -> Rulebook:
    path = Path(__file__).with_name("dancing-fish.rules.json")
    return Rulebook.model_validate_json(path.read_text(encoding="utf-8"))


def specification(data: bytes, filename: str) -> dict:
    """Read a reviewer-issued field/value workbook. Its declaration of approval is retained."""
    book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    try:
        sheet = book["Approved Specifications"] if "Approved Specifications" in book else book.active
        rows = sheet.iter_rows(max_row=500, max_col=2, values_only=True)
        fields = {}
        for number, (key, value) in enumerate(rows, start=1):
            if key is not None and value is not None:
                normalized = str(key).strip().casefold().replace(" ", "_")
                fields.setdefault(normalized, []).append({"value": str(value).strip(), "cell": f"{sheet.title}!B{number}"})
        status = fields.get("status", [])
        approved = len(status) == 1 and status[0]["value"].casefold() == "approved"
        return {"filename": filename, "approved": approved, "fields": fields}
    finally:
        book.close()


def read_book(raw: bytes | None) -> Rulebook:
    if raw is None:
        return default_book()
    return Rulebook.model_validate(json.loads(raw.decode("utf-8-sig")))


def valid_gtin(value: str) -> bool:
    digits = "".join(value.split())
    if not re.fullmatch(r"(?:[0-9]{8}|[0-9]{12}|[0-9]{13}|[0-9]{14})", digits):
        return False
    return sum(int(digit) * (3 if offset % 2 else 1)
               for offset, digit in enumerate(reversed(digits))) % 10 == 0


ECFR = "https://www.ecfr.gov/current/title-21/chapter-I/subchapter-B/part-101/"
REFERENCES = {
    "net_weight": ("21 CFR § 101.7", ECFR + "subpart-A/section-101.7"),
    "dual_units": ("15 U.S.C. § 1453(a)(2)–(3)", "https://uscode.house.gov/us/usc/119-120/t15/s1453/"),
    "ingredients": ("21 CFR § 101.4(a)", ECFR + "subpart-A/section-101.4"),
    "manufacturer": ("21 CFR § 101.5", ECFR + "subpart-A/section-101.5"),
    "nutrition": ("21 CFR § 101.9(b), (c), (d)", ECFR + "subpart-A/section-101.9"),
    "claims": ("21 CFR § 101.60(c)(2)", ECFR + "subpart-D/section-101.60"),
    "allergens": ("FDA Food Allergies / FD&C Act § 403(w)", "https://www.fda.gov/food/nutrition-food-labeling-and-critical-foods/food-allergies"),
    "gtin": ("GS1 GTIN Management Standard v1.1, § 2.3", "https://ref.gs1.org/standards/gtin-management/1.1.0/#page=12"),
}
