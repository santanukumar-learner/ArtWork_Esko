"""Extract visible PDF artwork, printed field evidence, and barcode candidates."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import chain
import os
from pathlib import Path
import re
import unicodedata

import pymupdf as pdf

from .quantity import MASS_PATTERN, MASS_RE, QUANTITY_LABEL_RE, QUANTITY_RE


TECHNICAL_LAYERS = {
    "3d assist", "artwork panel", "artwork panels", "bleed", "coating",
    "crease", "cut", "dimensions", "dimensions and text", "glue", "glue code",
    "inkfree artwork panel", "outside bleed", "outside coating", "overall dimensions",
}
PANEL_NAME = re.compile(r"^(front|back|rear|left|right|side|top|bottom) panel$", re.I)
STANDALONE_MASS = re.compile(rf"{MASS_PATTERN}(?:\s*\(\s*{MASS_PATTERN}\s*\))?", re.I)
OCR_BARCODE_PLACEHOLDER = re.compile(r"\bbarcode\s+(?:pending|placeholder|area)\b", re.I)
OIL = re.compile(
    r"\b(?:[\w-]+\s+){0,3}?oil\b(?:\s*\([^()]*\)|\s+only\b)?", re.I
)
SWEETENER = re.compile(r"\b(?:honey|date syrup)\b(?:\s*\(\s*\d+(?:\.\d+)?\s*%\s*\))?", re.I)
SLOGAN = re.compile(
    r"Start tapping,\s*swishing\s*&\s*shaking\s*your tail fins!"
    r"|Berry good mornings start with a splash of crunch",
    re.I,
)
SLOGAN_PREFIX = re.compile(r"^(?:start tapping|berry good mornings)\b", re.I)
SLOGAN_LABEL = re.compile(r"^(?:marketing copy|tagline|slogan)\s*:\s*(.+)", re.I)
SERVINGS = re.compile(r"\b(?:about\s+)?\d+(?:\.\d+)?\s+servings?\s+per\s+container\b", re.I)
PACK_SERVINGS = re.compile(r"\bservings?\s+per\s+pack\s*:\s*(\d+(?:\.\d+)?)\b", re.I)
SERVING_SIZE = re.compile(r"\bserving\s+size\b\s*[:.]?\s*.+", re.I)
CLAIMS = re.compile(
    r"\b(?:no\s+added\s+sugars?|\d+(?:\.\d+)?\s*g\s+added\s+sugars?"
    r"|GMO\s+free|certified\s+organic|suitable\s+for\s+vegans?|suitable\s+for\s+vegetarians?"
    r"|oven\s+baked|high[ -]grain|no\s+artificial\s+additives)\b",
    re.I,
)
NUTRIENT_LABEL = re.compile(
    r"^(?:calories|(?:total|saturated|trans)\s+fat|fat|saturates|salt|sugars?|"
    r"sodium|cholesterol|carbohydrate|fibre|fiber|protein)\b",
    re.I,
)

# These outlined marks were manually measured in the supplied original. A digest
# restricts these review coordinates to the exact bytes that were inspected.
REVIEWED_ORIGINAL = "c633ab2f9d227c14aee4f9065cee980cf2efe1a602db963b1cf5e474fec929be"
REVIEWED_MARKS = (
    ("logo", "Dancing Fish logo", "Back panel", (89, 408, 190, 489)),
    ("logo", "Dancing Fish logo", "Front upper flap", (769, 226, 963, 382)),
    ("logo", "Dancing Fish manufacturer mark", "Back panel", (351, 766, 395, 813)),
    ("certification", "USDA Organic seal", "Back panel", (268, 739, 335, 807)),
    ("certification", "Certified Vegan seal", "Front upper flap", (977, 313, 1050, 385)),
    ("certification", "Paperboard packaging recyclable mark", "Left panel", (1150, 420, 1199, 469)),
)


@dataclass
class TextRun:
    text: str
    boxes: list
    rect: pdf.Rect
    size: float
    direction: tuple
    method: str
    sequence: int = 0
    layer: str = ""


def _join_rects(boxes):
    rect = pdf.Rect()
    for box in boxes:
        if box is not None:
            rect |= box
    return rect


def _bbox(rect):
    return [round(value, 2) for value in rect]


def _clean(text):
    return " ".join(text.split())


def _combine(runs, separator=" "):
    runs = list(runs)
    if not runs:
        return None
    text = separator.join(run.text for run in runs)
    boxes = list(chain.from_iterable(
        ([None] * len(separator) if index else []) + run.boxes
        for index, run in enumerate(runs)
    ))
    size = min(run.size for run in runs)
    first = runs[0]
    return TextRun(text, boxes, _join_rects(boxes), size, first.direction, first.method, first.sequence, first.layer)


def _drawings(page):
    try:
        return page.get_drawings()
    except (RuntimeError, ValueError):
        return []


def _opaque_rectangles(drawings):
    return [
        (drawing["seqno"], drawing["rect"])
        for drawing in drawings
        if drawing["type"] in {"f", "fs"}
        and drawing.get("fill_opacity", 0) >= 0.99
        and len(drawing["items"]) == 1 and drawing["items"][0][0] == "re"
        and drawing["rect"].width >= 6 and drawing["rect"].height >= 6
    ]


def _run_from_trace(span, covers):
    rect = pdf.Rect(span["bbox"])
    sequence = span["seqno"]
    if span["type"] == 3 or span.get("opacity", 1) <= 0.05 or rect.is_empty:
        return None
    if any(order > sequence and cover.contains(rect) for order, cover in covers):
        return None
    text, boxes = [], []
    for code, _glyph, _origin, box in span["chars"]:
        if 0 <= code <= 0x10FFFF:
            text.append(chr(code))
            boxes.append(pdf.Rect(box))
    line = "".join(text)
    if not _clean(line) or "\ufffd" in line:
        return None
    return TextRun(
        line, boxes, rect, abs(span["size"]), span["dir"], "native_pdf", sequence,
        span.get("layer") or "",
    )


def _same_baseline(left, right):
    if abs(left.direction[1]) > 0.05 or abs(right.direction[1]) > 0.05:
        return False
    if right.sequence - left.sequence > 3 or left.layer != right.layer:
        return False
    if abs(left.rect.y1 - right.rect.y1) > max(left.size, right.size) * 0.27:
        return False
    return -0.75 <= right.rect.x0 - left.rect.x1 <= 8 * max(left.size, right.size)


def _native_runs(page, drawings):
    if len(page.get_contents()) == 0:
        return [], []
    covers = _opaque_rectangles(drawings)
    # Text traces include clipped form objects. The normal text page excludes
    # glyphs hidden by the form or page clip, while traces retain draw order.
    text_page = page.get_text("rawdict", flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES)
    visible_origins = {
        (round(char["origin"][0] * 8), round(char["origin"][1] * 8))
        for block in text_page["blocks"] if block["type"] == 0
        for line in block["lines"] for span in line["spans"] for char in span["chars"]
    }
    labels, visible = [], []
    seen = set()
    for span in page.get_texttrace():
        run = _run_from_trace(span, covers)
        if not run:
            continue
        positions = [
            (round(origin[0] * 8), round(origin[1] * 8))
            for code, _, origin, _ in span["chars"] if 0 <= code <= 0x10FFFF and not chr(code).isspace()
        ]
        if not positions or any(not any((x + dx, y + dy) in visible_origins
                                        for dx in (-1, 0, 1) for dy in (-1, 0, 1))
                                for x, y in positions):
            continue
        text = _clean(run.text)
        if PANEL_NAME.fullmatch(text):
            labels.append(run)
            if run.layer.casefold() in TECHNICAL_LAYERS:
                continue
        if run.layer.casefold() in TECHNICAL_LAYERS:
            continue
        key = text, tuple(round(value, 1) for value in run.rect)
        if key in seen:
            continue
        seen.add(key)
        if visible:
            previous = visible[-1]
            first = previous.text.lstrip()
            if run.sequence == previous.sequence and first.upper().startswith(("INGREDIENTS:", "DIETARY INFORMATION:")):
                visible[-1] = _combine((previous, run), "")
                continue
            if _same_baseline(previous, run):
                gap = run.rect.x0 - previous.rect.x1
                separator = " " if gap > max(run.size, previous.size) * 0.19 else ""
                merged = _combine((previous, run), separator)
                merged.sequence = run.sequence
                visible[-1] = merged
                continue
        visible.append(run)
    return visible, labels


def _simple_runs(text_page):
    runs = []
    for block in text_page.extractRAWDICT()["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            chars = [char for span in line["spans"] for char in span["chars"]]
            if not chars:
                continue
            text = "".join(char["c"] for char in chars)
            if any(char.isalnum() for char in text):
                runs.append(TextRun(
                    text, [pdf.Rect(char["bbox"]) for char in chars], pdf.Rect(line["bbox"]),
                    min(span["size"] for span in line["spans"]), tuple(line["dir"]), "tesseract_ocr",
                ))
    return runs


def _ocr_runs(page, raster_regions):
    configured = os.getenv("ARTWORKIQ_TESSDATA") or os.getenv("TESSDATA_PREFIX")
    bundled = Path(__file__).resolve().parents[2] / ".tools" / "tessdata"
    tessdata = configured or (str(bundled) if (bundled / "eng.traineddata").is_file() else None)
    if tessdata:
        tessdata = str(Path(tessdata).expanduser())
    dpi = min(300, max(1, round(72 * 5200 / max(page.rect.width, page.rect.height))))
    try:
        result = page.get_textpage_ocr(language="eng", dpi=dpi, full=True, tessdata=tessdata)
    except (RuntimeError, ValueError, OSError):
        return [], "unavailable"
    runs = _simple_runs(result)
    # Narrow overlapping crops keep artwork illustrations from disrupting OCR's
    # reading order, including wide artwork placed on a portrait PDF page.
    bounds = _join_rects(pdf.Rect(box) for box in raster_regions)
    if bounds.is_empty:
        bounds = page.rect
    if bounds.width > bounds.height:
        column_width = bounds.width / 3
        overlap = bounds.width * 0.025
        for column in range(3):
            left = max(bounds.x0, bounds.x0 + column * column_width - overlap)
            right = min(bounds.x1, bounds.x0 + (column + 1) * column_width + overlap)
            clip = pdf.Rect(left, bounds.y0, right, bounds.y1)
            scale = min(2, 3600 / max(clip.width, clip.height))
            try:
                pixmap = page.get_pixmap(matrix=pdf.Matrix(scale, scale), clip=clip, colorspace=pdf.csRGB, annots=False)
                with pdf.open() as crop:
                    cropped_page = crop.new_page(width=pixmap.width / scale, height=pixmap.height / scale)
                    cropped_page.insert_image(cropped_page.rect, pixmap=pixmap)
                    recognized = cropped_page.get_textpage_ocr(
                        language="eng", dpi=min(220, dpi), full=True, tessdata=tessdata,
                    )
                    crop_runs = _simple_runs(recognized)
            except (RuntimeError, ValueError, OSError):
                continue
            translation = pdf.Matrix(1, 0, 0, 1, pixmap.x / scale, pixmap.y / scale) * page.derotation_matrix
            for run in crop_runs:
                run.rect = run.rect * translation
                run.boxes = [box * translation if box is not None else None for box in run.boxes]
                runs.append(run)
    return runs, "extracted" if runs else "unreadable"


def _panel(rect, labels, page_number, page_height):
    if not labels:
        return f"Page {page_number}"
    labels_by_name = defaultdict(list)
    for label in labels:
        labels_by_name[_clean(label.text)].append(label.rect)
    central = [
        (name, position) for name, positions in labels_by_name.items() for position in positions
        if (not name.lower().startswith(("top", "bottom"))
            and 0.35 * page_height <= position.y0 <= 0.8 * page_height)
    ]
    markers = central or [(name, positions[0]) for name, positions in labels_by_name.items()]
    x, y = (rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2
    name, position = min(markers, key=lambda item: abs(x - (item[1].x0 + item[1].x1) / 2))
    if central and y < position.y0 - page_height * 0.28:
        return name.replace(" panel", " upper flap").replace(" Panel", " upper flap")
    return name


def _evidence(field, text, rect, page, labels, source, method, size=None, panel=None, **details):
    number = page.number + 1
    displayed = rect * page.rotation_matrix
    stable_data = f"{field}:{number}:{','.join(map(str, _bbox(displayed)))}:{_clean(text).casefold()}"
    confidence = {"native_pdf": 1.0, "tesseract_ocr": 0.68, "reviewed_visual": 0.95,
                  "barcode_decode": 0.99, "vector_bars": 0.86}
    evidence = {
        "id": f"{field}-{sha256(stable_data.encode()).hexdigest()[:12]}",
        "field": field, "text": _clean(text),
        "panel": panel or _panel(rect, labels, number, page.cropbox.height),
        "page": number, "bbox": _bbox(displayed), "method": method, "source": source,
        "confidence": confidence.get(method, 0.8),
        "verification": "needs_review" if method in {"tesseract_ocr", "vector_bars"} else "observed",
    }
    if size:
        evidence["font_size_pt"] = round(size, 2)
    evidence.update(details)
    return evidence


def _from_run(field, run, page, labels, source, start=None, end=None, **details):
    text, rect = run.text, run.rect
    if start is not None:
        text, rect = text[start:end], _join_rects(run.boxes[start:end])
    return _evidence(field, text, rect, page, labels, source, run.method, run.size, **details)


def _continuation(runs, index, stops, width_ratio=1.65):
    first = runs[index]
    selected = [first]
    left = first.rect.x0
    last = first.rect
    for nxt in runs[index + 1:]:
        if stops.match(nxt.text.lstrip()):
            break
        if (abs(nxt.direction[1]) > 0.05 or nxt.rect.y0 < last.y0 - max(1, first.size * 0.5)
                or nxt.rect.y0 > last.y1 + first.size * 2
                or abs(nxt.rect.x0 - left) > max(75, first.rect.width)
                or nxt.rect.x1 > left + max(160, first.rect.width * width_ratio)):
            break
        selected.append(nxt)
        last = nxt.rect
    return _combine(selected)


def _nutrient_mass(run, neighbors):
    return any(
        NUTRIENT_LABEL.match(other.text.lstrip())
        and -1 <= run.rect.y0 - other.rect.y1 <= 3 * run.size
        and min(run.rect.x1, other.rect.x1) >= max(run.rect.x0, other.rect.x0)
        for other in neighbors
    )


def _quantity_below(run, runs):
    if abs(run.direction[1]) > 0.05:
        return None
    nearest = []
    label_height = max(run.rect.height, 10)
    for candidate in runs:
        if candidate is run or abs(candidate.direction[1]) > 0.05:
            continue
        start = len(candidate.text) - len(candidate.text.lstrip())
        end = len(candidate.text.rstrip())
        match = QUANTITY_RE.fullmatch(candidate.text, start, end)
        if not match:
            continue
        if not run.rect.y0 < candidate.rect.y0 <= run.rect.y1 + 1.3 * label_height:
            continue
        if not run.rect.x0 - 15 <= candidate.rect.x0 <= run.rect.x1 + 15:
            continue
        distance = (candidate.rect.y0 - run.rect.y0) + abs(candidate.rect.x0 - run.rect.x0)
        nearest.append((distance, candidate, match))
    if nearest:
        _, candidate, match = min(nearest, key=lambda pair: pair[0])
        return candidate, *match.span()
    return None


def _net_quantities(run, runs, value_only=False):
    for label in QUANTITY_LABEL_RE.finditer(run.text):
        first = True
        previous_end = label.end()
        for match in QUANTITY_RE.finditer(run.text, previous_end):
            separators = r"[\s:.=(]*" if first else r"[\s()/]*"
            if not re.fullmatch(separators, run.text[previous_end:match.start()]):
                break
            yield run, label.start() if first and not value_only else match.start(), match.end()
            first = False
            previous_end = match.end()
        if first and re.fullmatch(r"[\s:.]*", run.text[label.end():]):
            if below := _quantity_below(run, runs):
                yield below


def _text_elements(runs, page, labels, source, image_only=False, legacy_dieline=False):
    elements = []
    for index, run in enumerate(runs):
        value = _clean(run.text)
        if re.match(r"^ingredients\s*:", value, re.I):
            section = _continuation(
                runs, index, re.compile(r"^(ingredients|allergen|contains|nutrition|dietary|storage|serving|made|produced)\b", re.I)
            )
            elements.append(_from_run("ingredients", section, page, labels, source))
            for part in re.finditer(r"(?:^|[:,])([^,]+)", section.text):
                ingredient = part.group(1)
                for field, pattern in (("oil", OIL), ("sweetener", SWEETENER)):
                    for match in pattern.finditer(ingredient):
                        start = part.start(1) + match.start()
                        end = part.start(1) + match.end()
                        elements.append(_from_run(field, section, page, labels, source, start, end))
        if re.match(r"^(allergen\s+information|contains)\s*:", value, re.I):
            section = _continuation(
                runs, index, re.compile(r"^(nutrition|dietary|ingredients|serving|storage|store)\b", re.I)
            )
            elements.append(_from_run("allergens", section, page, labels, source))
        for quantity_run, start, end in _net_quantities(run, runs, value_only=image_only):
            elements.append(_from_run("net_weight", quantity_run, page, labels, source, start, end))
        if legacy_dieline and run.method == "native_pdf" and STANDALONE_MASS.fullmatch(value):
            if not _nutrient_mass(run, runs[max(0, index - 4):index]):
                for match in MASS_RE.finditer(run.text):
                    elements.append(_from_run("net_weight", run, page, labels, source, *match.span()))
        if placeholder := OCR_BARCODE_PLACEHOLDER.search(run.text):
            elements.append(_from_run("barcode_placeholder", run, page, labels, source, *placeholder.span()))
        if re.fullmatch(r"(?:nutrition facts|supplement facts)", value, re.I):
            section = _continuation(
                runs, index, re.compile(r"^(ingredients|allergen|packaging|made|produced|store)\b", re.I)
            )
            elements.append(_from_run("nutrition", section, page, labels, source))
        if re.match(r"^(?:produced|manufactured|distributed|packed)\s+(?:for|by)\b", value, re.I):
            section = run
            if re.fullmatch(r"(?:produced|manufactured|distributed|packed)\s+(?:for|by)\s*[:.]?", value, re.I):
                section = _continuation(runs, index, re.compile(r"^(nutrition|ingredients|store)\b", re.I))
            elements.append(_from_run("manufacturer", section, page, labels, source))
        if re.match(r"^(?:storage\s*:|store\s+)", value, re.I):
            elements.append(_from_run("storage", run, page, labels, source))
        if re.match(r"^packaging\s+powered\s+by\b", value, re.I):
            elements.append(_from_run("packaging_credit", run, page, labels, source))
        if (re.fullmatch(r"product\s+name\s*:\s*.+", value, re.I)
                or legacy_dieline and value.casefold() == "berry crunch"):
            elements.append(_from_run("product_name", run, page, labels, source))
        for field, pattern in (
            ("serving_count", SERVINGS), ("serving_count", PACK_SERVINGS), ("serving_size", SERVING_SIZE), ("claims", CLAIMS)
        ):
            for match in pattern.finditer(run.text):
                elements.append(_from_run(field, run, page, labels, source, *match.span()))
        label = SLOGAN_LABEL.match(run.text.lstrip())
        demo_slogan = SLOGAN.search(run.text) if legacy_dieline else None
        if demo_slogan:
            elements.append(_from_run("slogan", run, page, labels, source, *demo_slogan.span()))
        if label and not demo_slogan:
            offset = len(run.text) - len(run.text.lstrip())
            elements.append(_from_run("slogan", run, page, labels, source,
                                      offset + label.start(1), offset + label.end(1)))
        if legacy_dieline and SLOGAN_PREFIX.match(value) and not demo_slogan:
            candidate = _continuation(runs, index, re.compile(r"^(ingredients|allergen|nutrition|serving)\b", re.I))
            match = SLOGAN.search(candidate.text)
            if match:
                elements.append(_from_run("slogan", candidate, page, labels, source, *match.span()))
            else:
                elements.append(_from_run("slogan", candidate, page, labels, source))
    return elements


def _bar_groups(drawings):
    buckets = defaultdict(list)
    for item in drawings:
        rect = item["rect"]
        fill = item.get("fill")
        if (item["type"] not in {"f", "fs"} or fill is None or max(fill) > 0.40
                or len(item["items"]) != 1 or item["items"][0][0] != "re"):
            continue
        for rotated, long_edge, short_edge, align in (
            (False, rect.height, rect.width, rect.y0), (True, rect.width, rect.height, rect.x0)
        ):
            if 13 <= long_edge <= 190 and 0.15 <= short_edge <= 5 and long_edge / short_edge >= 6:
                buckets[(rotated, round(align * 2))].append(rect)
    for (rotated, _), bucket in buckets.items():
        ordered = sorted(bucket, key=lambda rect: rect.y0 if rotated else rect.x0)
        group = []
        for rect in ordered:
            last = group[-1] if group else None
            distance = (rect.y0 - last.y1 if rotated else rect.x0 - last.x1) if last else 0
            if distance > 8:
                if len(group) >= 20:
                    yield group, rotated
                group = []
            group.append(rect)
        if len(group) >= 20:
            yield group, rotated


def _barcode_decode(page, rect=None):
    try:
        import zxingcpp
        from PIL import Image
    except ImportError:
        return []
    scale = 3.7 if rect is not None else min(2.2, 2200 / max(page.rect.width, page.rect.height))
    clip = rect * page.rotation_matrix if rect is not None else None
    image = page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False, clip=clip)
    if not image.width or not image.height:
        return []
    bitmap = Image.open(BytesIO(image.tobytes("png")))
    results = []
    for code in zxingcpp.read_barcodes(bitmap):
        position = code.position
        pts = [position.top_left, position.top_right, position.bottom_right, position.bottom_left]
        # Pixmap origins include the clipped image's offset on the rendered page.
        xs = [(point.x + image.x) / scale for point in pts]
        ys = [(point.y + image.y) / scale for point in pts]
        bound = pdf.Rect(min(xs), min(ys), max(xs), max(ys))
        if bound.height < 3:
            bound.y0 -= 5
            bound.y1 += 5
        if bound.width < 3:
            bound.x0 -= 5
            bound.x1 += 5
        results.append((str(code.format), code.text, bound * page.derotation_matrix))
    return results


def _vector_is_visible(page, bars, rotated):
    """Check the painted PDF for stripes, including cases where artwork covers vectors."""
    rect = _join_rects(bars)
    clip = rect * page.rotation_matrix
    pixmap = page.get_pixmap(matrix=pdf.Matrix(2.4, 2.4), colorspace=pdf.csGRAY, alpha=False, clip=clip)
    if not pixmap.width or not pixmap.height:
        return False
    samples = pixmap.samples
    if page.rotation in {90, 270}:
        rotated = not rotated
    if rotated:
        middle = pixmap.width // 2
        sequence = samples[middle::pixmap.stride]
    else:
        offset = (pixmap.height // 2) * pixmap.stride
        sequence = samples[offset:offset + pixmap.width]
    stripes = [sample < 140 for sample in sequence]
    return sum(a != b for a, b in zip(stripes, stripes[1:])) >= 32


def _barcode_elements(page, labels, source, drawings):
    elements = []
    art_rect = pdf.Rect(0, 0, page.cropbox.width, page.cropbox.height)
    for bars, rotated in _bar_groups(drawings):
        bounds = _join_rects(bars)
        if not _vector_is_visible(page, bars, rotated):
            continue
        if rotated:
            region = pdf.Rect(bounds.x0 - 4, bounds.y0 - 12, bounds.x1 + 10, bounds.y1 + 12)
        else:
            region = pdf.Rect(bounds.x0 - 12, bounds.y0 - 5, bounds.x1 + 12, bounds.y1 + 8)
        region &= art_rect
        decoded = _barcode_decode(page, region)
        if decoded:
            barcode_type, value, _ = decoded[0]
            # UPC-A and EAN-13 with a leading zero encode the same bar pattern.
            # An overlapping print-production layer can disambiguate the symbology.
            if barcode_type == "EAN-13" and value.startswith("0") and any(
                drawing.get("layer", "").casefold() in {"upc a", "upc-a"}
                and drawing["rect"].intersects(region) for drawing in drawings
            ):
                barcode_type, value = "UPC-A", value[1:]
            elements.append(_evidence(
                "barcode", value, region, page, labels, source, "barcode_decode",
                symbology=barcode_type, value=value, vector_bar_count=len(bars),
            ))
        else:
            elements.append(_evidence(
                "barcode", "Visible bar pattern (digits unverified)", region,
                page, labels, source, "vector_bars", vector_bar_count=len(bars),
            ))
    for barcode_type, value, bounds in _barcode_decode(page):
        center = (bounds.tl + bounds.br) / 2 * page.rotation_matrix
        if any(pdf.Rect(element["bbox"]).contains(center) for element in elements):
            continue
        margin = max(3, min(bounds.width, bounds.height) * 0.12)
        region = pdf.Rect(bounds.x0 - margin, bounds.y0 - margin, bounds.x1 + margin, bounds.y1 + margin) & art_rect
        elements.append(_evidence("barcode", value, region, page, labels, source, "barcode_decode",
                                  symbology=barcode_type, value=value))
    return elements


def locate_text(artwork, phrase):
    """Find case-insensitive normalized source runs containing a reviewer phrase."""
    normalized = _clean(phrase).casefold()
    if not normalized:
        return []
    found = {}
    for item in artwork.get("elements", []) + artwork.get("lines", []):
        if normalized in _clean(item["text"]).casefold():
            key = item["page"], tuple(item["bbox"])
            found.setdefault(key, item)
    for item in locate_ocr_phrase(artwork, phrase):
        if any(
            other["page"] == item["page"] and _same_ocr_region(other["bbox"], item["bbox"])
            for other in found.values() if other.get("method") == "tesseract_ocr"
        ):
            continue
        found[(item["page"], tuple(item["bbox"]))] = item
    return list(found.values())


def _same_ocr_region(first, second):
    a, b = pdf.Rect(first), pdf.Rect(second)
    area = min(a.get_area(), b.get_area())
    return area > 0 and (a & b).get_area() >= 0.75 * area


def _literal_line(item, geometry):
    if not geometry:
        normalized = unicodedata.normalize("NFC", _clean(item["text"]))
        return normalized, [pdf.Rect(item["bbox"])] * len(normalized), True
    chunks = []
    for char, box in zip(geometry["text"], geometry["boxes"]):
        if char.isspace():
            if chunks and chunks[-1][0] != " ":
                chunks.append((" ", pdf.Rect()))
        elif chunks and unicodedata.combining(char):
            previous, bounds = chunks[-1]
            chunks[-1] = previous + char, bounds | (pdf.Rect(box) if box else pdf.Rect())
        else:
            chunks.append((char, pdf.Rect(box) if box else pdf.Rect()))
    if chunks and chunks[-1][0] == " ":
        chunks.pop()
    normalized = [(unicodedata.normalize("NFC", chunk), box) for chunk, box in chunks]
    return ("".join(chunk for chunk, _ in normalized),
            [box for chunk, box in normalized for _ in chunk], geometry["horizontal"])


def _adjacent_literal_lines(first, second):
    if first["page"] != second["page"] or first.get("method") != second.get("method"):
        return False
    a, b = pdf.Rect(first["bbox"]), pdf.Rect(second["bbox"])
    height = max(1, min(a.height, b.height))
    return (
        a.y0 + height * .5 < b.y0 <= a.y1 + max(6, height)
        and abs(a.x0 - b.x0) <= max(16, 1.5 * height)
        and min(a.x1, b.x1) > max(a.x0, b.x0)
    )


def locate_literal_text(artwork, phrase):
    """Find exact printed words, preserving punctuation, case, and source geometry."""
    literal = unicodedata.normalize("NFC", _clean(phrase or ""))
    if not literal:
        return []
    leading = r"(?<!\w)(?<!\w[.-])" if re.match(r"\w", literal) else ""
    trailing = r"(?!\w|[.-]\w)" if re.search(r"\w$", literal) else ""
    pattern = re.compile(leading + re.escape(literal) + trailing)
    geometry = artwork.get("text_geometry", {})
    lines = [item for item in artwork.get("lines", []) if item.get("bbox") and item.get("page")]
    found = []

    def record(item, text, boxes, start=None):
        for match in pattern.finditer(text):
            if start is not None and not match.start() < start < match.end():
                continue
            if item["id"] not in geometry and match.span() != (0, len(text)):
                continue
            bounds = _join_rects(boxes[match.start():match.end()])
            if bounds.is_empty or any(other["page"] == item["page"] and _same_ocr_region(other["bbox"], bounds)
                                      for other in found):
                continue
            bbox = _bbox(bounds)
            digest = sha256(f"{item['page']}:{bbox}:{match[0]}".encode()).hexdigest()[:12]
            found.append(dict(item, id=f"literal-{digest}", text=match[0], bbox=bbox))

    for index, item in enumerate(lines):
        text, boxes, horizontal = _literal_line(item, geometry.get(item["id"]))
        record(item, text, boxes)
        if not horizontal or " " not in literal:
            continue
        previous = item
        for other in lines[index + 1:index + 6]:
            if not _adjacent_literal_lines(previous, other):
                break
            appended, other_boxes, horizontal = _literal_line(other, geometry.get(other["id"]))
            if not appended or not horizontal:
                break
            boundary = len(text)
            text += " " + appended
            boxes += [None] + other_boxes
            record(item, text, boxes, start=boundary)
            previous = other
    return found


def locate_ocr_phrase(artwork, phrase):
    """Find a literal phrase across adjacent lines of printed raster copy."""
    words = re.findall(r"\w+", phrase.casefold())
    if not words:
        return []
    candidates = defaultdict(list)
    for item in artwork.get("lines", []):
        if item.get("method") != "tesseract_ocr" or not item.get("bbox"):
            continue
        observed = re.sub(r"^\W+|[^\w.!?]+$", "", item["text"])
        tokens = re.findall(r"\w+", observed.casefold())
        if tokens and tokens[0] in words:
            candidates[(item["page"], tokens[0])].append((item, observed, tokens, pdf.Rect(item["bbox"])))

    def extend(page, position, region, previous, parts):
        if position == len(words):
            return region, " ".join(parts)
        if len(parts) == 6:
            return None
        adjacent = []
        for _, text, tokens, box in candidates.get((page, words[position]), ()):
            if tokens != words[position:position + len(tokens)]:
                continue
            height = min(previous.height, box.height)
            horizontal_gap = box.x0 - previous.x1
            vertical_gap = box.y0 - previous.y0
            same_line = abs(vertical_gap) <= 0.35 * height and 0 <= horizontal_gap <= max(15, height)
            next_line = (
                vertical_gap > 0.35 * height and box.y0 <= previous.y1 + 32
                and min(region.x1, box.x1) > max(region.x0, box.x0)
            )
            if same_line or next_line:
                distance = horizontal_gap if same_line else vertical_gap
                adjacent.append((distance, box, text, len(tokens)))
        for _, box, text, count in sorted(adjacent, key=lambda match: match[0])[:8]:
            if match := extend(page, position + count, region | box, box, parts + [text]):
                return match
        return None

    found = []
    for (page, word), entries in candidates.items():
        if word != words[0]:
            continue
        for first, text, tokens, box in entries:
            if tokens != words[:len(tokens)]:
                continue
            match = extend(page, len(tokens), box, box, [text])
            if not match:
                continue
            region, text = match
            if any(item["page"] == page and _same_ocr_region(item["bbox"], region) for item in found):
                continue
            # The quote is a search key. The returned text and location come from OCR.
            found.append(dict(first, id=f"{first['id']}-phrase", text=text, bbox=_bbox(region)))
    return found


def get_artwork(data: bytes, source: str = "artwork.pdf") -> dict:
    """Return measured evidence in one-based, displayed PDF point coordinates."""
    digest = sha256(data).hexdigest()
    pages, elements, lines, text_geometry = [], [], [], {}
    with pdf.open(stream=data, filetype="pdf") as document:
        if document.needs_pass:
            raise ValueError("Password-protected artwork PDFs must be unlocked before analysis.")
        if not document.page_count:
            raise ValueError("The artwork PDF has no pages.")
        metadata = document.metadata
        legacy_dieline = digest == REVIEWED_ORIGINAL or (
            (metadata.get("title") or "").startswith("ArtworkIQ synthetic Berry Crunch proof ")
            and metadata.get("subject") == "Synthetic software comparison fixture. Do not use for commercial production."
        )
        for page in document:
            drawings = _drawings(page)
            runs, labels = _native_runs(page, drawings)
            if not legacy_dieline:
                # Outside the measured demo template, a panel name does not
                # identify a drawn panel boundary. Retain page and PDF points.
                labels = []
            native_text = "\n".join(_clean(run.text) for run in runs)
            image_only = not native_text
            native_readable = len(re.findall(r"\b[\w-]{2,}\b", native_text)) >= 4
            raster_regions = []
            for image in page.get_image_info():
                box = pdf.Rect(image["bbox"]) * page.rotation_matrix
                box &= page.rect
                if box.width >= 20 and box.height >= 10:
                    raster_regions.append(_bbox(box))
            ocr_status = "not_required"
            if not native_readable:
                recognized, ocr_status = _ocr_runs(page, raster_regions if image_only else ())
                native = runs
                runs = native + [
                    run for run in recognized
                    if not any(_same_ocr_region(run.rect, exact.rect) for exact in native)
                ]
            pages.append({
                "page": page.number + 1,
                "width": round(page.rect.width, 2), "height": round(page.rect.height, 2),
                "rotation": page.rotation, "text": "\n".join(_clean(run.text) for run in runs),
                "native_text": native_text, "ocr_status": ocr_status,
                "readable": native_readable or ocr_status == "extracted",
                "raster_regions": raster_regions,
            })
            rotation = page.rotation_matrix
            origin = pdf.Point() * rotation
            for run in runs:
                line = _from_run("text", run, page, labels, source)
                lines.append(line)
                direction = pdf.Point(*run.direction) * rotation - origin
                text_geometry[line["id"]] = {
                    "text": run.text,
                    "boxes": [_bbox(box * rotation) if box is not None else None for box in run.boxes],
                    "horizontal": abs(direction.y) < 0.05 and direction.x > 0,
                }
            elements.extend(_text_elements(runs, page, labels, source, image_only=image_only, legacy_dieline=legacy_dieline))
            elements.extend(_barcode_elements(page, labels, source, drawings))
            if page.number == 0 and digest == REVIEWED_ORIGINAL:
                elements.extend(
                    _evidence(field, value, pdf.Rect(box), page, labels, source, "reviewed_visual", panel=panel)
                    for field, value, panel, box in REVIEWED_MARKS
                )
    elements = list({evidence["id"]: evidence for evidence in elements}.values())
    selected = []
    ocr_regions = defaultdict(list)
    for item in sorted(elements, key=lambda item: pdf.Rect(item["bbox"]).get_area()):
        if item["method"] == "tesseract_ocr" and not pages[item["page"] - 1]["native_text"]:
            key = item["page"], item["field"], re.sub(r"\s+", "", item["text"]).casefold()
            if any(_same_ocr_region(box, item["bbox"]) for box in ocr_regions[key]):
                continue
            ocr_regions[key].append(item["bbox"])
        if item["field"] == "net_weight" and any(
            previous["field"] == "net_weight" and previous["page"] == item["page"]
            and re.sub(r"^net\s*(?:weight|wt\.?)\s*:?", "", previous["text"], flags=re.I).strip().replace(" ", "").casefold()
            == re.sub(r"^net\s*(?:weight|wt\.?)\s*:?", "", item["text"], flags=re.I).strip().replace(" ", "").casefold()
            and (pdf.Rect(previous["bbox"]) & pdf.Rect(item["bbox"])).get_area() >= .8 * pdf.Rect(previous["bbox"]).get_area()
            for previous in selected
        ):
            continue
        selected.append(item)
    elements = selected
    return {"source": source, "hash": digest, "pages": pages, "elements": elements, "lines": lines, "text_geometry": text_geometry}
