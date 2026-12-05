"""Execute frozen changes, applicable rulebook checks, and proof-specific evidence."""

from collections import Counter
from decimal import Decimal
import re
import unicodedata

from .artwork import PACK_SERVINGS, locate_literal_text, locate_text
from .beta import advise
from .quantity import quantity_tokens
from .rulebook import REFERENCES, valid_gtin
from .visual import compare_pages


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())


def elements(artwork, field):
    return [item for item in artwork["elements"] if item["field"] == field]


def display(items):
    return " · ".join(dict.fromkeys(item["text"] for item in items)) or None


def entry(identifier, element, state, expected, observed, reason, source, severity="major",
          evidence=(), original_evidence=(), category="contract", **metadata):
    return {
        "id": identifier, "element": element, "state": state, "expected": expected,
        "observed": observed, "reason": reason, "source": source, "severity": severity,
        "evidence": list(evidence), "original_evidence": list(original_evidence),
        "category": category, "reviewer_decision": None, **metadata,
    }


def _point_in(box, region, padding=7):
    x = (box[0] + box[2]) / 2
    y = (box[1] + box[3]) / 2
    return region[0] - padding <= x <= region[2] + padding and region[1] - padding <= y <= region[3] + padding


def _mapped(ref, maps, proof):
    mapping = maps.get(ref["page"])
    bbox = mapping.proof_bbox(ref["bbox"]) if mapping else None
    if bbox is None:
        return []
    return [dict(ref, id=f"region-{ref['id']}", bbox=bbox, method="registered_region",
                 source=proof["source"], text="Registered proof region")]


def _exact(field, target, actual, method=None):
    wanted, observed = normalized(target), normalized(actual)
    if field == "net_weight":
        wanted_quantities = quantity_tokens(wanted)
        observed_quantities = quantity_tokens(observed)
        if len(wanted_quantities) == 1 and observed_quantities:
            return observed_quantities == wanted_quantities
    if field == "serving_count" and re.fullmatch(r"\d+(?:\.\d+)?", wanted):
        if method == "tesseract_ocr" and (pack_count := PACK_SERVINGS.fullmatch(observed)):
            return pack_count[1] == wanted
        return bool(re.match(r"(?:about\s+)?" + re.escape(wanted) + r"\s+servings?", observed))
    if field == "serving_size":
        return re.sub(r"^serving size\s*[:.]?\s*", "", observed) == re.sub(r"^serving size\s*[:.]?\s*", "", wanted)
    if field == "barcode":
        return valid_gtin(wanted) and valid_gtin(observed) and "".join(wanted.split()).zfill(14) == "".join(observed.split()).zfill(14)
    return wanted.rstrip(".").rstrip() == observed.rstrip(".").rstrip()


def _expected_scope(field, expected, items):
    if field != "net_weight":
        return items
    wanted_units = {unit for _, unit in quantity_tokens(expected)}
    for group in ({"mg", "g", "kg"}, {"oz", "lb"}, {"ml", "cl", "dl", "l"}):
        if wanted_units & group:
            wanted_units.update(group)
    matching = [item for item in items if any(unit in wanted_units for _, unit in quantity_tokens(item["text"]))]
    return matching or items


def _metric_content(items):
    units = {"mg": ("mass", Decimal(".001")), "g": ("mass", 1), "kg": ("mass", 1000),
             "ml": ("volume", 1), "cl": ("volume", 10), "dl": ("volume", 100), "l": ("volume", 1000)}
    values = {(units[unit][0], amount * units[unit][1])
              for item in items for amount, unit in quantity_tokens(item["text"]) if unit in units}
    return next(iter(values)) if len(values) == 1 else None


def _field_items(artwork, row, maps):
    field, target = row["field"], row["target"]
    observed = elements(artwork, field)
    # Slogans and reviewer-authored text may lack a pre-existing field label.
    if target and field in {"slogan", "sweetener"}:
        found = locate_text(artwork, target)
        if field == "slogan":
            observed = observed + [item for item in found if _exact(field, target, item["text"])]
        elif not observed:
            observed = [
                item for item in found
                if any(parent["page"] == item["page"] and _point_in(item["bbox"], parent["bbox"])
                       for parent in elements(artwork, "ingredients"))
            ]
    regions = [crop for ref in row["evidence"] for crop in _mapped(ref, maps, artwork)]
    if field == "slogan":
        scanned_pages = {page["page"] for page in artwork["pages"]
                         if page.get("ocr_status") == "extracted" and not page.get("native_text")}
        if scanned_pages and row.get("current"):
            observed += [item for item in locate_text(artwork, row["current"]) if item["page"] in scanned_pages]
        if not observed:
            # Nearby OCR fragments alone do not establish what slogan is printed.
            observed = [item for item in artwork["lines"] if item["page"] not in scanned_pages and any(
                crop["page"] == item["page"] and _point_in(item["bbox"], crop["bbox"], 28) for crop in regions)]
    return list({item["id"]: item for item in observed}.values()), regions


def _barcode_blank(row, artwork, maps):
    all_barcodes = elements(artwork, "barcode")
    references = row["evidence"]
    if not references:
        return "NEEDS_REVIEW", None, "The original barcode region has no confirmed location.", all_barcodes
    regions = [crop for ref in references for crop in _mapped(ref, maps, artwork)]
    if len(regions) != len(references):
        return "NEEDS_REVIEW", None, "The original barcode region could not be aligned.", all_barcodes
    scoped = [item for item in all_barcodes if any(
        _exact("barcode", ref["text"], item["text"]) for ref in references
    ) or any(item["page"] == crop["page"] and _point_in(item["bbox"], crop["bbox"]) for crop in regions)]
    if scoped:
        return "FAIL", display(scoped), "The retired barcode or a new bar pattern is visible in scope.", scoped
    digits = [item for item in artwork["lines"] if re.fullmatch(r"(?:\d\s*){5,}", item["text"].strip()) and any(
        item["page"] == crop["page"] and _point_in(item["bbox"], crop["bbox"], 0) for crop in regions
    )]
    if digits:
        return "FAIL", display(digits), "Extracted barcode-region digits remain visible.", digits
    if any(ref.get("field") == "barcode_placeholder" for ref in references):
        return "NEEDS_REVIEW", "Barcode placeholder located", "Confirm the entire barcode area. The extracted location covers the placeholder text.", regions
    for ref in references:
        mapping = maps.get(ref["page"])
        inspection = mapping.blank(ref["bbox"]) if mapping else None
        if inspection is None:
            return "NEEDS_REVIEW", None, "The registered barcode area could not be inspected.", regions
        ratio, largest = inspection
        if ratio >= .002 or largest >= 10:
            return "NEEDS_REVIEW", "Marks in the registered region", "The crop contains visible marks that require inspection.", regions
    return "PASS", "Visually blank region", "The aligned crop is clear of printed bars and digits.", regions


def _aligned_copy(item, region):
    if item["page"] != region["page"]:
        return False
    x0, y0, x1, y1 = item["bbox"]
    left, top, right, bottom = region["bbox"]
    # A revised phrase can grow in width, and may retain left, right, or centered alignment.
    same_baseline = min(y1, bottom) - max(y0, top) >= min(y1 - y0, bottom - top) / 2
    same_alignment = min(abs(x0 - left), abs(x1 - right), abs(x0 + x1 - left - right) / 2) <= 7
    return same_baseline and same_alignment


def _placed_addition(item, anchor, placement):
    if item["page"] != anchor["page"]:
        return False
    x0, y0, x1, y1 = item["bbox"]
    left, top, right, bottom = anchor["bbox"]
    same_line = min(y1, bottom) - max(y0, top) >= min(y1 - y0, bottom - top) / 2
    aligned = min(x1, right) >= max(x0, left) or abs(x0 - left) <= 8
    after = same_line and -1 <= x0 - right <= 32
    before = same_line and -1 <= left - x1 <= 32
    below = aligned and -1 <= y0 - bottom <= 24
    above = aligned and -1 <= top - y1 <= 24
    return {"after": after or below, "before": before or above, "below": below, "above": above,
            "next to": after or before, "near": after or before or below or above}.get(placement, False)


def _contains_crop(outer, inner):
    if outer["page"] != inner["page"]:
        return False
    x0, y0, x1, y1 = inner["bbox"]
    left, top, right, bottom = outer["bbox"]
    return left - 1 <= x0 <= x1 <= right + 1 and top - 1 <= y0 <= y1 <= bottom + 1


def _raster_overlap(artwork, regions):
    raster = {page["page"]: page.get("raster_regions", []) for page in artwork["pages"]}
    for region in regions:
        x0, y0, x1, y1 = region["bbox"]
        for left, top, right, bottom in raster.get(region["page"], []):
            overlap = max(0, min(x1, right) - max(x0, left)) * max(0, min(y1, bottom) - max(y0, top))
            if overlap > (x1 - x0) * (y1 - y0) / 8:
                return True
    return False


def _verified_copy(items):
    return [item for item in items if item.get("verification") != "needs_review"]


def _blank_copy(ref, maps):
    inspection = maps[ref["page"]].blank(ref["bbox"])
    return inspection is not None and inspection[0] < .002 and inspection[1] < 10


def _new_visible_copy(item, maps):
    comparison = maps.get(item["page"])
    if comparison is None:
        return False
    bbox = comparison.original_bbox(item["bbox"])
    delta = comparison.protected_delta(bbox) if bbox else None
    return delta is not None and delta[0] >= .009 and delta[1] >= 5


def _copy_check(row, artwork, maps):
    action, target = row["action"], row["target"]
    refs = row["evidence"]
    regions = [crop for ref in refs for crop in _mapped(ref, maps, artwork)]
    old = row.get("old_text") or row.get("current") or ""
    wanted = locate_literal_text(artwork, target or "")
    prior = locate_literal_text(artwork, old)

    def finding(state, reason, evidence=()):
        expected = "Remove the approved text" if action == "remove" else target
        return entry(row["id"], row["element"], state, expected, display(evidence), reason, row["source"],
                     "blocker" if row["required"] else "minor", evidence or regions, refs, field="copy")

    if row.get("decision") == "reject":
        return finding("NOT_ASSESSED", "The reviewer excluded this instruction from the frozen contract.")
    if row.get("status") != "ready" or target is None:
        return finding("NEEDS_REVIEW", "The frozen contract preserves this open item for reviewer approval.")
    if not refs or len(regions) != len(refs):
        return finding("NEEDS_REVIEW", "Every requested source location must be registered to check the printed copy.", wanted or prior)

    if action == "add":
        anchor = row.get("anchor")
        placement = row.get("placement") or "near"
        anchors = _verified_copy(locate_literal_text(artwork, anchor or ""))
        by_region = [[item for item in _verified_copy(wanted) if any(
            _aligned_copy(anchor_item, region) and _placed_addition(item, anchor_item, placement)
            for anchor_item in anchors
        ) and _new_visible_copy(item, maps)] for region in regions]
        if all(by_region):
            return finding("PASS", "The exact requested copy was added at the requested position relative to its registered anchor.",
                           list({item["id"]: item for matches in by_region for item in matches}.values()))
        return finding("NEEDS_REVIEW", "The added copy and its placement could not both be verified at every registered anchor.", wanted)

    target_matches = [[item for item in _verified_copy(wanted) if _aligned_copy(item, region)] for region in regions]
    retained = [item for item in prior if any(_aligned_copy(item, region) for region in regions)
                and not any(_contains_crop(target_item, item) for matches in target_matches for target_item in matches)]
    obsolete = _verified_copy(retained)
    if obsolete:
        return finding("FAIL", "The old copy remains visible in a requested region.", obsolete)
    if action == "remove":
        if all(_blank_copy(ref, maps) for ref in refs):
            return finding("PASS", "The registered regions are visibly clear of the old copy.")
        return finding("NEEDS_REVIEW", "The old copy was not verified, but the mapped regions could not be confirmed clear.", prior)
    if all(target_matches):
        matches = list({item["id"]: item for group in target_matches for item in group}.values())
        if retained or _raster_overlap(artwork, regions):
            return finding("NEEDS_REVIEW", "The requested text is present. Confirm that the old copy is no longer visible in the mapped regions.",
                           matches + retained)
        return finding("PASS", "The exact requested copy is visible at each registered source location.", matches)
    readable = [item for item in _verified_copy(artwork["lines"]) if any(
        not matches and _aligned_copy(item, region) for matches, region in zip(target_matches, regions)
    )]
    uncertain_in_scope = any(item.get("verification") == "needs_review" and any(
        not matches and _aligned_copy(item, region) for matches, region in zip(target_matches, regions)
    ) for item in wanted)
    if not uncertain_in_scope and (readable or any(
        not matches and _blank_copy(ref, maps) for matches, ref in zip(target_matches, refs)
    )):
        return finding("FAIL", "The exact requested copy is missing from a readable or visibly blank source location.", readable)
    return finding("NEEDS_REVIEW", "The exact requested copy could not be verified at every registered source location.", wanted)


def _contract_check(row, artwork, maps, release, *, requested_only=False):
    if row["field"] == "copy":
        return _copy_check(row, artwork, maps)
    if row["field"] == "unresolved":
        return entry(row["id"], row["element"], "NEEDS_REVIEW", row["target"], None,
                     "This request has no executable check. Confirm it against the proof.", row["source"],
                     "blocker" if row["required"] else "minor", original_evidence=row["evidence"], field="unresolved")
    field, target = row["field"], row["target"]
    observed, regions = _field_items(artwork, row, maps)
    if requested_only and regions:
        observed = [item for item in observed if any(
            item["page"] == crop["page"] and (
                _point_in(item["bbox"], crop["bbox"], 7) or _aligned_copy(item, crop)
            ) for crop in regions
        )]
    evidence = observed or regions
    actual = display(observed)
    expected = "Blank region for interim proof" if field == "barcode" and target == "" else target
    if row.get("decision") == "reject":
        state, reason = "NOT_ASSESSED", "The reviewer excluded this instruction from the frozen contract."
    elif row.get("status") != "ready" or target is None:
        state, reason = "NEEDS_REVIEW", "The frozen contract preserves this open item for reviewer approval."
    elif field == "barcode" and target == "" and release == "final":
        state, reason = "NOT_ASSESSED", "This blank-region instruction applies to the interim proof."
    elif field == "barcode" and target == "":
        state, actual, reason, evidence = _barcode_blank(row, artwork, maps)
    elif not observed:
        state, reason = "NEEDS_REVIEW", "The target field could not be read or spatially verified."
    elif row["action"] == "remove":
        retained = locate_text(artwork, row.get("current") or "")
        evidence = retained or evidence
        state = "FAIL" if retained else "NEEDS_REVIEW"
        reason = "The obsolete copy remains visible." if retained else "An exact old-copy match was not found. Confirm the scope and intended removal."
    else:
        considered = _expected_scope(field, target, observed)
        matches = [item for item in considered if _exact(field, target, item["text"], item.get("method"))]
        obsolete = []
        if field == "slogan" and row.get("current"):
            obsolete = locate_text(artwork, row["current"])
        if obsolete or not matches or len(matches) != len(considered):
            state, reason = "FAIL", "Readable proof evidence differs from the approved value or contains obsolete copy."
            evidence = list({item["id"]: item for item in [*observed, *obsolete]}.values())
        elif requested_only and any(item.get("verification") == "needs_review" for item in matches):
            state, reason = "NEEDS_REVIEW", "The target was found in extracted text that requires visual confirmation."
        elif len(regions) != len(row["evidence"]):
            state, reason = "NEEDS_REVIEW", "The target is present, but one or more required artwork regions could not be registered."
        elif not regions:
            state, reason = "NEEDS_REVIEW", "The target is present, but the frozen instruction has no source region to verify."
        elif not all(any(
            item["page"] == crop["page"] and _point_in(item["bbox"], crop["bbox"], padding=27)
            for item in matches
        ) for crop in regions):
            state, reason = "NEEDS_REVIEW", "The target text is present, but its placement differs from the original field region."
        else:
            state, reason = "PASS", "The proof matches the approved target and no conflicting value was found in scope."
    return entry(row["id"], row["element"], state, expected, actual, reason, row["source"],
                 "blocker" if row["required"] else "minor", evidence, row["evidence"], field=field)


def _approved_spec(spec, key):
    if not spec or not spec["approved"]:
        return None
    values = spec["fields"].get(key, [])
    return values[0] if len(values) == 1 else None


def _protected(original, proof, contract, maps):
    findings = []
    for index, ref in enumerate(contract["protected"], start=1):
        mapping = maps.get(ref["page"])
        stats = mapping.protected_delta(ref["bbox"]) if mapping else None
        delta, cluster = stats if stats is not None else (None, 0)
        evidence = _mapped(ref, maps, proof)
        text_candidates = [item for item in elements(proof, ref["field"])
                           if item["method"] == "native_pdf" and any(
                               item["page"] == region["page"] and _point_in(item["bbox"], region["bbox"], 2)
                               for region in evidence)]
        if delta is None:
            state, reason = "NEEDS_REVIEW", "The source region could not be registered in the revised proof."
        elif ref["method"] == "native_pdf" and text_candidates and all(
            normalized(item["text"]) != normalized(ref["text"]) for item in text_candidates
        ):
            state, reason = "FAIL", "The registered region contains different protected text."
            evidence = text_candidates
        elif delta >= .03:
            state, reason = "FAIL", "The registered crop shows a material visual difference in a protected region."
        elif delta >= .009 or cluster >= 16:
            state, reason = "NEEDS_REVIEW", "The registered crop shows small differences that may be rendering or artwork changes."
        else:
            state, reason = "PASS", "The registered visible crop matches within the render tolerance."
        findings.append(entry(
            f"PROT-{index:02d}", ref["text"], state, "Preserve the original region",
            f"{delta:.1%} of pixels differ" if delta is not None else None,
            reason, f"{original['source']} · page {ref['page']} · {ref['panel']}", "major",
            evidence, [ref], "protected", field=ref["field"],
        ))
    return findings


def _presence(artwork, items, field):
    if items:
        if all(item.get("verification") == "needs_review" for item in items):
            return "NEEDS_REVIEW", "The field has a candidate location that requires confirmation."
        return "PASS", "The field is visible in the parsed proof."
    if field in {"logo", "certification", "slogan", "barcode"} or not all(
        page["readable"] and not page.get("raster_regions") for page in artwork["pages"]
    ):
        return "NEEDS_REVIEW", "The available extraction does not establish whether this field is present."
    return "FAIL", "The mandatory field was not located in the readable text of the supplied proof."


def _gtin(artwork, spec, release, contract_gtin=None):
    items = elements(artwork, "barcode")
    value = _approved_spec(spec, "gtin") or contract_gtin
    decoded = [item for item in items if item["method"] == "barcode_decode" and item.get("symbology") in {
        "UPC-A", "EAN-8", "EAN-13", "ITF", "ITF-14"
    } and valid_gtin(item["text"])]
    if not items:
        state = "FAIL" if release == "final" else "NEEDS_REVIEW"
        reason = "Final print release requires an approved, verified GTIN. No verifiable barcode was detected."
    elif not value:
        state, reason = "NEEDS_REVIEW", "A barcode exists. Obtain the assigned GTIN from an approved specification before release."
    elif not valid_gtin(value["value"]):
        state, reason = "NEEDS_REVIEW", "The supplied GTIN is malformed or failed its check digit."
    elif any(not _exact("barcode", value["value"], item["text"]) for item in decoded):
        state, reason = "FAIL", "A decoded retail GTIN differs from the approved value."
    elif len(decoded) != len(items):
        state, reason = "NEEDS_REVIEW", "At least one barcode candidate lacks a supported, valid retail GTIN decode."
    else:
        state, reason = "PASS", "Decoded retail GTIN matches the approved value."
    return state, reason, items, value


def _regulatory(artwork, country, release, spec, original, rows, *, only_gtin=False, contract_gtin=None):
    findings = []
    for field, label in [
        ("net_weight", "Net quantity statement"),
        ("dual_units", "U.S. net-quantity units and placement"),
        ("ingredients", "Ingredient declaration"),
        ("nutrition", "Nutrition Facts and serving basis"),
        ("manufacturer", "Manufacturer identity and place of business"),
        ("allergens", "Allergen declaration review"),
        ("claims", "No Added Sugar claim"),
        ("gtin", "GS1 assignment and final barcode"),
    ]:
        if only_gtin and field != "gtin":
            continue
        citation, url = REFERENCES[field]
        items = elements(artwork, {"dual_units": "net_weight", "gtin": "barcode"}.get(field, field))
        original_evidence = []
        expected = "Review applicability and verify the declared information"
        severity = "major"
        if country != "US" and field != "gtin":
            state, reason = "NOT_ASSESSED", "The selected market is outside the scope of these U.S. checks."
        elif field == "gtin":
            state, reason, items, approved = _gtin(artwork, spec, release, contract_gtin)
            prior = elements(original, "barcode")
            prior_mass = _metric_content(elements(original, "net_weight"))
            proof_mass = _metric_content(elements(artwork, "net_weight"))
            contract_mass = _metric_content([{"text": row["target"]} for row in rows
                                            if row["field"] == "net_weight" and row["status"] == "ready"
                                            and row.get("decision") != "reject" and row["target"]])
            changed = prior_mass is not None and any(
                mass is not None and mass != prior_mass for mass in (proof_mass, contract_mass)
            )
            if changed:
                original_evidence = prior + elements(original, "net_weight")
                retired = [item for item in items if item["method"] == "barcode_decode" and any(
                    _exact("barcode", item["text"], barcode["text"]) for barcode in prior
                )]
                if retired and release == "final":
                    state, reason = "FAIL", "The original GTIN remains on the final proof after the declared net content changed."
                    items = retired + elements(artwork, "net_weight")
            if approved:
                source = approved["source"] if "source" in approved else f"{spec['filename']} · {approved['cell']}"
                expected = f"Assigned GTIN {approved['value']} · {source}"
            else:
                expected = "Approved GTIN for final release, with reassignment if required"
            severity = "blocker"
        elif field == "dual_units":
            actual = normalized(display(items))
            customary = re.search(r"\b\d+(?:\.\d+)?\s*(?:oz|lbs?|ounces?|pounds?)\b", actual)
            metric = re.search(r"\b\d+(?:\.\d+)?\s*(?:kg|g)\b", actual)
            state = "NEEDS_REVIEW"
            reason = ("Both unit systems are visible. Confirm placement, format, and principal display panel."
                      if customary and metric else
                      "Both unit systems were not verified. Confirm the customary equivalent, placement and any applicable exception.")
            expected = "Metric and U.S. customary quantity declarations where applicable"
        elif field == "claims":
            items = [item for item in items if "no added sugar" in normalized(item["text"])]
            ingredients = elements(artwork, "ingredients")
            direct_sugar = [item for item in ingredients if item.get("method") == "native_pdf" and re.search(
                r"(?:^ingredients\s*:|,)\s*((?:coconut|cane|brown|white)\s+sugar|sugar)(?=\s*(?:[,.;()]|$))",
                normalized(item["text"]),
            )]
            syrup = bool(re.search(r"\b(?:date syrup|honey)\b", normalized(display(ingredients))))
            state = "NEEDS_REVIEW" if items else "NOT_ASSESSED"
            reason = ("The claim is visible alongside a sweetening ingredient. A regulatory reviewer must check the conditions of use."
                      if items and syrup else "Claim eligibility depends on the approved formulation and process."
                      if items else "The specific claim was not identified in extracted proof text.")
            if direct_sugar and any(item.get("method") == "native_pdf" for item in items):
                state, reason = "FAIL", "The printed No Added Sugar claim conflicts with sugar explicitly listed as a direct ingredient."
                severity = "blocker"
            items = items + (direct_sugar or ingredients) if items else []
        elif field in {"nutrition", "allergens"}:
            state = "NEEDS_REVIEW"
            reason = ("Check the serving basis and all declared values against approved formulation data." if field == "nutrition"
                      else "Confirm ingredient-specific allergen and cross-contact declarations from the approved formulation.")
            if field == "nutrition":
                sizes = elements(artwork, "serving_size")
                if any(re.fullmatch(r"serving size\s*[:.]?\s*\d+(?:\.\d+)?", normalized(item["text"])) for item in sizes):
                    reason = "The extracted serving size is unitless. Confirm the required household measure, metric equivalent and serving basis."
                    items = sizes + items
        elif field == "manufacturer" and items:
            state, reason = "NEEDS_REVIEW", "The business identity is visible. Verify the place-of-business declaration and any address omission allowance."
            expected = "Name and place of business"
        else:
            state, reason = _presence(artwork, items, field)
            expected = "Required field visible in the proof"
            if state == "PASS":
                reason += " This check is limited to presence."
        findings.append(entry(
            f"REG-{field}", label, state, expected, display(items), reason, citation, severity, items,
            original_evidence=original_evidence,
            category="regulatory" if field != "gtin" else "industry_standard", source_url=url, field=field,
        ))
    return findings


def _rule_applies(rule, country, product):
    product_key = re.sub(r"^product name\s*:\s*", "", normalized(product))
    return rule.country.strip().upper() in {"*", country} and (rule.product == "*" or normalized(rule.product) == product_key)


def _active_rule(rule, book):
    return book.version == book.active_version and rule.effective_version == book.version and rule.status == "approved"


def _company(artwork, book, country, product, contracted, protected, regulatory, interim_release):
    findings = []
    for rule in book.rules if book else ():
        items = elements(artwork, rule.field)
        observed = display(items)
        if not _active_rule(rule, book):
            state, reason = "NOT_ASSESSED", "This rulebook or entry is outside its approved active version."
        elif not _rule_applies(rule, country, product):
            state, reason = "NOT_ASSESSED", "The rule does not apply to the selected market/product."
        elif rule.validation == "manual":
            state, reason = "NEEDS_REVIEW", "Company policy requires a reviewer to confirm the supporting specification."
        elif rule.validation == "presence":
            state, reason = _presence(artwork, items, rule.field)
        elif rule.validation == "contract":
            candidates = [item for item in contracted if item["field"] == rule.field and item["state"] != "NOT_ASSESSED"]
            if candidates:
                assessment = min(candidates, key=lambda item: {"FAIL": 0, "NEEDS_REVIEW": 1, "PASS": 2}[item["state"]])
                state, reason, items, observed = (assessment[key] for key in ("state", "reason", "evidence", "observed"))
            else:
                state, reason = "NEEDS_REVIEW", "The job has no approved target for this field."
        elif rule.validation == "barcode":
            barcode = next((item for item in contracted if item["field"] == "barcode"
                            and item["state"] != "NOT_ASSESSED"), None) if interim_release else None
            assessment = barcode or next((item for item in regulatory if item["field"] == "gtin"), None)
            if assessment:
                state, reason, items, observed = (assessment[key] for key in ("state", "reason", "evidence", "observed"))
            else:
                state, reason = "NEEDS_REVIEW", "The job has no barcode assessment for this policy."
        elif rule.validation == "protected":
            fields = {"certification", "symbol", "recycling"} if rule.field == "symbols" else {rule.field}
            candidates = [item for item in protected if rule.field == "protected" or item["field"] in fields]
            states = {item["state"] for item in candidates}
            state = "FAIL" if "FAIL" in states else "PASS" if states == {"PASS"} else "NEEDS_REVIEW"
            reason = f"{len(candidates)} scoped regions compared with the original."
            items = [region for item in candidates for region in item["evidence"]]
            observed = f"{sum(item['state'] == 'PASS' for item in candidates)} of {len(candidates)} matched"
        else:
            sizes = [item["font_size_pt"] for item in items if item.get("method") == "native_pdf" and item.get("font_size_pt")]
            observed = f"{min(sizes):.1f} PDF pt" if sizes else None
            state = ("PASS" if min(sizes) >= rule.threshold else "FAIL") if sizes else "NEEDS_REVIEW"
            reason = "The proof's native PDF type size is compared with the demonstration policy." if sizes else "A measurable native PDF text size is unavailable."
        if rule.human_review and state == "PASS":
            state, reason = "NEEDS_REVIEW", reason + " Company policy also requires human sign-off."
        findings.append(entry(rule.id, rule.requirement, state, rule.requirement, observed, reason,
                              f"{rule.source} · {book.kind} v{book.version}", rule.severity, items,
                              category="company", field=rule.field))
    return findings


def _substitute_ingredient(declaration, value, field):
    pattern = r"([,:])\s*" + re.escape(normalized(value)) + r"(?=\s*(?:[,.;]|$))"
    recipe, count = re.subn(pattern, lambda match: f"{match[1]} [{field}]", declaration)
    return recipe if count == 1 else declaration


def _authorized_ingredient_reflow(original, proof, rows, maps):
    changes = [
        row for row in rows if row["field"] in {"oil", "sweetener"} and row["action"] == "replace"
        and row.get("decision") not in {"reject", "clarify"} and not row.get("freeze_reason") and row["target"]
    ]
    if not changes:
        return []
    regions = []
    for before in elements(original, "ingredients"):
        expected = _mapped(before, maps, proof)
        if not expected:
            continue
        declarations = [
            item for item in elements(proof, "ingredients")
            if item["page"] == before["page"] and _point_in(item["bbox"], expected[0]["bbox"], padding=14)
        ]
        if len(declarations) != 1:
            continue
        after = declarations[0]
        left, right = normalized(before["text"]), normalized(after["text"])
        applied = False
        for row in changes:
            field = row["field"]
            old = [item for item in row["evidence"] if item["page"] == before["page"]
                   and _point_in(item["bbox"], before["bbox"], padding=0)]
            new = [item for item in elements(proof, field) if item["page"] == after["page"]
                   and _point_in(item["bbox"], after["bbox"], padding=0)]
            if len(old) != 1 or len(new) != 1 or not _exact(field, row["target"], new[0]["text"]):
                continue
            changed_left = _substitute_ingredient(left, old[0]["text"], field)
            changed_right = _substitute_ingredient(right, new[0]["text"], field)
            if changed_left != left and changed_right != right:
                left, right = changed_left, changed_right
                applied = True
        if applied and left == right:
            regions.append(before)
    return regions


def _requested_protected(original, contract, rules):
    fields = {rule.field for rule in rules if rule.validation == "protected"}
    if "protected" in fields:
        return contract["protected"] or original["elements"]
    if "symbols" in fields:
        fields.update({"certification", "symbol", "recycling"})
    return [item for item in original["elements"] if item["field"] in fields]


def _approved_crops(rows, findings, page, mapping, requested_only):
    approved = [row for row in rows if row["action"] in {"replace", "remove", "add"}
                and row.get("decision") not in {"reject", "clarify"} and not row.get("freeze_reason")
                and (not requested_only or row["status"] == "ready")]
    source = [ref["bbox"] for row in approved if row["action"] != "add" for ref in row["evidence"] if ref["page"] == page]
    if not requested_only:
        return source
    # A passing replacement or addition may extend beyond the old text. Mask only evidence from
    # verified copies, never their surrounding line, and map it back into the original coordinates.
    ids = {row["id"] for row in approved if row["action"] != "remove"}
    for finding in findings:
        if finding["id"] not in ids or finding["state"] != "PASS":
            continue
        for ref in finding["evidence"]:
            if ref["page"] == page and (bbox := mapping.original_bbox(ref["bbox"])):
                source.append(bbox)
    return source


def verify_proof(original_data, proof_data, original, artwork, contract, book, country, product,
                 release, spec=None, regulations=None, *, requested_only=False):
    rows = contract["rows"]
    if requested_only:
        rows = [row for row in rows if row.get("category", "explicit") in {"explicit", "manual"} and row.get("decision") != "reject"]
    maps = compare_pages(original_data, proof_data)
    contracted = [_contract_check(row, artwork, maps, release, requested_only=requested_only) for row in rows]
    for row in rows if not requested_only else ():
        if row["field"] != "sweetener" or row.get("decision") == "reject" or row["status"] == "ready":
            continue
        # The authorization to replace honey is clear even while the new percentage is pending.
        retained = [item for item in elements(artwork, "sweetener") if re.match(r"^honey\b", item["text"], re.I)]
        if retained and "honey" in normalized(row.get("current")) and "date syrup" in normalized(row.get("target")):
            contracted.append(entry(
                f"{row['id']}-OBSOLETE", "Obsolete honey declaration", "FAIL", "Remove honey from the ingredient declaration",
                display(retained), "The prior sweetener remains visible. Approved date-syrup wording is tracked separately.",
                row["source"], "blocker", retained, row["evidence"], field="sweetener",
            ))
    rules = [rule for rule in book.rules if _active_rule(rule, book) and _rule_applies(rule, country, product)] if book else []
    protected_contract = dict(contract, protected=_requested_protected(original, contract, rules)) if requested_only else contract
    protected = _protected(original, artwork, protected_contract, maps)
    barcode_rows = [row for row in rows if row["field"] == "barcode"]
    assess_gtin = barcode_rows or (spec and spec["fields"].get("gtin")) or any(rule.validation == "barcode" for rule in rules)
    approved_gtins = {row["target"] for row in barcode_rows if row["status"] == "ready" and row["target"]
                      and valid_gtin(row["target"])}
    contract_gtin = None
    if requested_only and len(approved_gtins) == 1:
        contract_gtin = {"value": next(iter(approved_gtins)), "source": "Approved revision checklist"}
    regulatory = _regulatory(artwork, country, release, spec, original, rows, only_gtin=requested_only,
                             contract_gtin=contract_gtin) if not requested_only or assess_gtin else []
    company = _company(artwork, book, country, product, contracted, protected, regulatory, release == "interim")
    ingredient_reflow = _authorized_ingredient_reflow(original, artwork, rows, maps)
    requested_pages = {ref["page"] for row in rows for ref in row["evidence"]}
    extra = []
    for page in original["pages"]:
        page_num = page["page"]
        mapping = maps.get(page_num)
        if mapping is None:
            if not requested_only or page_num in requested_pages:
                extra.append(entry(f"ALIGN-{page_num}", "Visual alignment", "NEEDS_REVIEW", "Comparable registered panels",
                                   None, "The proof page is missing or reliable page anchors were unavailable.",
                                   "OpenCV page registration", category="visual"))
            continue
        authorized = _approved_crops(rows, contracted, page_num, mapping, requested_only)
        authorized.extend(ref["bbox"] for ref in ingredient_reflow if ref["page"] == page_num)
        for index, (pixels, bbox) in enumerate(mapping.unexpected(authorized, margin=4 if requested_only else 10), start=1):
            actual = mapping.proof_bbox(bbox)
            if actual is None:
                continue
            crop = {"id": f"diff-{page_num}-{index}", "field": "unexpected", "panel": "Aligned artwork", "page": page_num,
                    "bbox": actual, "text": "Candidate change outside the requested areas", "source": artwork["source"],
                    "method": "registered_pixel_diff", "verification": "needs_review"}
            extra.append(entry(f"DIFF-{page_num}-{index}", "Unexpected visual change", "NEEDS_REVIEW", "Unchanged artwork",
                               f"{pixels} changed render pixels", "The grouped difference is outside the approved edit crops.",
                               "OpenCV registered raster comparison", "minor", [crop], category="visual"))
    if len(artwork["pages"]) > len(original["pages"]):
        extra.append(entry("ALIGN-NEW", "Extra proof pages", "NEEDS_REVIEW", "Mapped artwork pages", str(len(artwork["pages"])),
                           "Additional pages lack original anchors.", "Page inventory", category="visual"))
    if requested_only and len(artwork["pages"]) < len(original["pages"]):
        extra.append(entry("ALIGN-MISSING", "Missing proof pages", "NEEDS_REVIEW", str(len(original["pages"])),
                           str(len(artwork["pages"])), "The revised proof has fewer pages than the original artwork.",
                           "Page inventory", category="visual"))
    if regulations:
        extra.append(entry("REG-upload", "Supplied regulatory document", "NOT_ASSESSED", "Validated applicability and mapping",
                           regulations["filename"], "The reference is recorded for review. It has no vetted executable rule mapping.",
                           regulations["filename"], category="regulatory"))
    specification_fields = ("net_weight", "oil", "sweetener", "slogan", "serving_count", "serving_size",
                            "ingredients", "nutrition")
    if requested_only:
        specification_fields += ("allergens", "claims", "manufacturer", "product_name", "storage")
    if spec and spec["approved"]:
        for field in specification_fields:
            approved = _approved_spec(spec, field)
            values = spec["fields"].get(field, [])
            if len(values) > 1:
                extra.append(entry(f"SPEC-{field}", f"Approved specification · {field.replace('_', ' ')}",
                                   "NEEDS_REVIEW", "One approved value", " · ".join(item["value"] for item in values),
                                   "Multiple workbook values are recorded for this field.",
                                   " · ".join([spec["filename"], *(item["cell"] for item in values)]),
                                   "blocker", category="specification", field=field))
            if not approved:
                continue
            items = _expected_scope(field, approved["value"], elements(artwork, field))
            state = ("PASS" if all(_exact(field, approved["value"], item["text"], item.get("method"))
                                   for item in items) else "FAIL") if items else "NEEDS_REVIEW"
            extra.append(entry(f"SPEC-{field}", f"Approved specification · {field.replace('_', ' ')}", state, approved["value"],
                               display(items), "Compare the observed field with the reviewer-issued workbook value.",
                               f"{spec['filename']} · {approved['cell']}", "blocker", items, category="specification"))
    if (spec is not None or not requested_only) and (
        not spec or not spec["approved"] or not any(_approved_spec(spec, field) for field in (*specification_fields, "gtin"))
    ):
        extra.append(entry("SPEC-status", "Approved product specification", "NEEDS_REVIEW", "Approved exact product values", None,
                           "The uploaded materials do not establish a revised approved specification.",
                           "Product specification intake", "blocker", category="specification"))
    findings = contracted + protected + regulatory + company + extra
    advise(proof_data, findings)
    counts = dict.fromkeys(("PASS", "FAIL", "NEEDS_REVIEW", "NOT_ASSESSED"), 0) | dict(Counter(item["state"] for item in findings))
    readiness = ("BLOCKED" if counts["FAIL"] else "REVIEW_REQUIRED" if counts["NEEDS_REVIEW"] else "READY_FOR_SIGN_OFF")
    gtin = next((item for item in regulatory if item["field"] == "gtin"), None)
    final_print_hold = gtin is not None and gtin["state"] != "PASS"
    if release == "final" and final_print_hold:
        readiness = "BLOCKED"
    if release == "final" and readiness == "READY_FOR_SIGN_OFF" and any(
        item["category"] == "company" and item["severity"] in {"blocker", "major"}
        and item["state"] == "NOT_ASSESSED" and item["reason"] != "The rule does not apply to the selected market/product."
        for item in company
    ):
        readiness = "REVIEW_REQUIRED"
    return {"findings": findings, "counts": counts, "readiness": readiness, "release": release,
            "rulebook_version": book.version if book else None, "rulebook_name": book.name if book else None,
            "review_scope": "requested" if requested_only else "legacy", "final_print_hold": final_print_hold}
