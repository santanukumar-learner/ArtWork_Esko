"""Create labeled, synthetic comparison PDFs from the supplied Berry Crunch carton."""

from argparse import ArgumentParser
from pathlib import Path
import re
import sys

import pymupdf as pdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from artworkiq.artwork import get_artwork  # noqa: E402


def _single(analysis, field):
    matches = [item for item in analysis["elements"] if item["field"] == field]
    if len(matches) != 1:
        raise ValueError(f"The demonstration source needs one verified {field} region.")
    return matches[0]


def _region(item, padding=0):
    box = pdf.Rect(item["bbox"])
    return pdf.Rect(box.x0 - padding, box.y0 - padding, box.x1 + padding, box.y1 + padding)


def _wrapped_copy(text, font, size, width):
    lines, current = [], ""
    for word in text.split():
        combined = f"{current} {word}".strip()
        if current and font.text_length(combined, fontsize=size) > width:
            lines.append(current)
            current = word
        else:
            current = combined
    return lines + [current]


def _insert_word_wrap(page, text, bounds, *, size, line_height, centered=False, color=(0.10, 0.10, 0.10)):
    font = pdf.Font("hebo" if centered else "helv")
    lines = _wrapped_copy(text, font, size, bounds.width)
    if (len(lines) - 1) * line_height > bounds.height:
        raise ValueError("Synthetic copy does not fit the measured artwork region.")
    for number, line in enumerate(lines):
        x = bounds.x0
        if centered:
            x += (bounds.width - font.text_length(line, fontsize=size)) / 2
        page.insert_text(
            (x, bounds.y0 + size * 0.85 + number * line_height), line,
            fontname=font.name, fontsize=size, color=color,
        )


def _remove_copy(document, page, net, slogan, corrected):
    """Remove the exact Esko text objects, including glyphs with overlapping bounds."""
    contents = page.get_contents()
    if len(contents) != 1:
        raise ValueError("Expected the original Esko content stream.")
    stream = document.xref_stream(contents[0])
    names = [
        (b"INGREDIENTS:", 12),
        (b"\xfe\xff" + slogan["text"].split(",", 1)[0].encode("utf-16-be"), 3),
    ]
    if corrected:
        names.append((net["text"].encode("ascii"), 1))
    ranges = []
    for name, expected_rows in names:
        token = b"/Esko_Object << /Name (" + name
        start = stream.find(token)
        if start == -1 or stream.find(token, start + len(token)) != -1:
            raise ValueError("Could not uniquely locate a printed text object in this Esko source.")
        block = re.search(rb"(?m)^BT\s*$[\s\S]*?^ET\s*$", stream[start:])
        if block is None or block.start() > 560:
            raise ValueError("The source Esko text object has no reusable text block.")
        rows = list(re.finditer(rb"(?m)^\[[^\r\n]*\]\s+TJ[ \t]*$", block.group()))
        if len(rows) < expected_rows:
            raise ValueError("The measured print-copy rows are missing from the source text object.")
        base = start + block.start()
        # Ingredients share their text object with the allergen statement and
        # dietary copy. The first 12 print runs end before those sections.
        ranges.extend((base + row.start(), base + row.end()) for row in rows[:expected_rows])
    for start, end in sorted(ranges, reverse=True):
        stream = stream[:start] + stream[end:]
    if corrected:
        # The separately reusable X7 form is the only printed barcode object
        # in the sample. Its nonprinting placement guide is in the CAD layer.
        stream, count = re.subn(rb"/X7\s+Do\b", b"", stream)
        if count != 1:
            raise ValueError("Could not isolate the original printed barcode object.")
    document.update_stream(contents[0], stream)


def make_proofs(path, output):
    original = path.read_bytes()
    analysis = get_artwork(original, path.name)
    ingredients = _single(analysis, "ingredients")
    slogan = _single(analysis, "slogan")
    net = _single(analysis, "net_weight")
    oil = _single(analysis, "oil")
    sweetener = _single(analysis, "sweetener")
    barcode = _single(analysis, "barcode")
    logo = next(item for item in analysis["elements"] if item["field"] == "logo" and item["panel"] == "Front upper flap")
    output.mkdir(parents=True, exist_ok=True)
    for label in ("A", "B"):
        corrected = label == "A"
        with pdf.open(stream=original, filetype="pdf") as document:
            page = document[0]
            if page.rotation or not all(item["page"] == 1 for item in (ingredients, slogan, net, oil, sweetener, barcode, logo)):
                raise ValueError("The Berry Crunch fixture generator requires the measured, unrotated first page.")
            _remove_copy(document, page, net, slogan, corrected)
            page = document.reload_page(page)

            replacement = "Sunflower Oil" if corrected else "Coconut Oil"
            recipe = re.sub(re.escape(oil["text"]), replacement, ingredients["text"], count=1, flags=re.I)
            if corrected:
                recipe = re.sub(re.escape(sweetener["text"]), "Date Syrup", recipe, count=1, flags=re.I)
            recipe_box = _region(ingredients)
            _insert_word_wrap(page, recipe, recipe_box, size=6, line_height=7.5)

            copy = ("Berry good mornings start with a splash of crunch" if corrected
                    else "Berry good mornings start with a burst of crunch")
            copy_box = _region(slogan)
            _insert_word_wrap(page, copy, copy_box, size=12, line_height=16, centered=True, color=(0.36, 0.22, 0.57))

            if corrected:
                net_box = _region(net)
                page.insert_text(
                    (net_box.x0, net_box.y1 - 3), "600 g", fontsize=12,
                    fontname="hebo", color=(0.13, 0.13, 0.13),
                )
                blank = _region(barcode, 0.7)
                for drawing in page.get_drawings():
                    if drawing.get("layer") == "UPC A" and drawing["rect"].intersects(blank):
                        blank |= drawing["rect"]
                blank.y1 += 0.7
                page.draw_rect(blank, width=0, fill=(1, 1, 1), overlay=True)
            else:
                logo_box = _region(logo)
                center = pdf.Point((logo_box.x0 + logo_box.x1) / 2, logo_box.y0 + logo_box.height * 0.60)
                page.draw_circle(center, 18, width=1, color=(0.3, 0.12, 0.15), fill=(0.84, 0.28, 0.34), overlay=True)

            # A viewer annotation labels the fixture without becoming printed
            # packaging art or participating in visual comparison.
            page.add_freetext_annot(
                pdf.Rect(31, 36, 437, 64), f"SYNTHETIC DEMO PROOF {label}  /  NOT FOR PRODUCTION",
                fontsize=14, fontname="hebo", text_color=(0.51, 0.11, 0.19),
            )
            metadata = document.metadata
            metadata.update(
                title=f"ArtworkIQ synthetic Berry Crunch proof {label}",
                subject="Synthetic software comparison fixture. Do not use for commercial production.",
            )
            document.set_metadata(metadata)
            document.save(output / f"proof-{label.lower()}.synthetic.pdf", garbage=4, deflate=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "demo" / "berry-crunch.original.pdf")
    parser.add_argument("--output", type=Path, default=ROOT / "demo")
    options = parser.parse_args()
    make_proofs(options.source, options.output)
