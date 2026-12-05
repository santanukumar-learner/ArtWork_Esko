from collections import defaultdict
import csv
from html import escape
from io import BytesIO, StringIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle


INK = colors.HexColor("#172A2C")
MUTED = colors.HexColor("#516265")
LINE = colors.HexColor("#DAE2E1")
TEAL = colors.HexColor("#257458")
WASH = colors.HexColor("#F1F6F4")
HEADINGS = ("Element", "Current value on artwork", "New value", "Location on artwork", "Reason for change", "Source (email line or user answer)")
STYLES = {
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=26, leading=31, textColor=INK, spaceAfter=5),
    "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=10, leading=14, textColor=MUTED, spaceAfter=12),
    "section": ParagraphStyle("section", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=INK, spaceBefore=10, spaceAfter=5, keepWithNext=1),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=13, textColor=INK, spaceAfter=5),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8, leading=10.5, textColor=INK, splitLongWords=1),
    "header": ParagraphStyle("header", fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=colors.white),
    "right": ParagraphStyle("right", fontName="Helvetica", fontSize=7, leading=9, textColor=MUTED, alignment=TA_RIGHT),
}


def text(value):
    return str(value if value is not None else "Pending").replace("\u2011", "-").replace("\u2014", " - ").replace("\u2013", "-")


def paragraph(value, style="body"):
    return Paragraph(escape(text(value)).replace("\n", "<br/>"), STYLES[style])


def excerpt(value, limit):
    if not value or len(value) <= limit:
        return value
    return value[:limit].rsplit(" ", 1)[0] + " …"


def table(headings, rows, widths):
    document_rows = [[paragraph(label, "header") for label in headings]]
    document_rows += [[item if isinstance(item, Paragraph) else paragraph(item, "cell") for item in row] for row in rows]
    result = LongTable(document_rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, WASH]),
        ("LINEBELOW", (0, 0), (-1, -1), .4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return result


def _pdf(title, subtitle, contents):
    output = BytesIO()
    size = landscape(A4)
    document = SimpleDocTemplate(output, pagesize=size, leftMargin=34, rightMargin=34, topMargin=39, bottomMargin=34,
                                 title=title, author="ArtworkIQ")

    def frame(canvas, doc):
        width, _ = size
        canvas.setStrokeColor(LINE)
        canvas.line(34, 27, width-34, 27)
        canvas.setFillColor(TEAL)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.drawString(34, 14, "ArtworkIQ")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(width-34, 14, f"{title}  /  {doc.page}")

    document.build([paragraph(title, "title"), paragraph(subtitle, "sub"), *contents], onFirstPage=frame, onLaterPages=frame)
    return output.getvalue()


def _brief_rows(contract):
    for row in contract["rows"]:
        if row.get("decision") == "reject":
            target = "Excluded by reviewer"
        elif row["status"] != "ready":
            target = f"Pending approval. Requested: {row['target']}" if row["target"] else "Pending approval"
        else:
            target = "Blank barcode area for interim proof" if row["target"] == "" else row["target"]
        yield row["element"], row["current"] or "Not located", target, row["location"], row["reason"], row["source"]


def brief_csv(contract):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(HEADINGS)
    for row in _brief_rows(contract):
        values = (str(value or "") for value in row)
        writer.writerow(["'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value for value in values])
    return output.getvalue().encode("utf-8-sig")


def _location(evidence, limit=3):
    regions = list(dict.fromkeys(
        f"{item.get('panel', 'Page')} p.{item['page']} [{', '.join(f'{x:.1f}' for x in item['bbox'])}]"
        for item in evidence if item.get("bbox")
    ))
    if not regions:
        return "No localized region"
    if len(regions) > limit:
        regions = regions[:limit] + [f"+{len(regions) - limit} in audit"]
    return " | ".join(regions)


def brief_pdf(project, contract):
    displayed = [(element, excerpt(current, 240), excerpt(target, 200), excerpt(location, 220), excerpt(reason, 420), excerpt(source, 460))
                 for element, current, target, location, reason, source in _brief_rows(contract)]
    contents = [
        paragraph("Full extracted values, source hashes and row metadata are available in the JSON audit export."),
        table(HEADINGS, displayed, [76, 120, 108, 93, 167, 206]),
    ]
    contents.append(paragraph("Protected artwork", "section"))
    protected = [(item["text"], _location([item])) for item in contract["protected"]]
    if protected:
        contents.append(table(["Element", "Original evidence"], protected, [330, 440]))
    else:
        contents.append(paragraph("No protected regions were identified. Reviewer mapping is required."))
    contents.append(paragraph("Open review questions", "section"))
    for question in contract.get("questions", []):
        if not question["answer"]:
            contents.append(paragraph(f"{question['id']} · {question['text']}"))
    contents.extend([
        Spacer(1, 5),
        paragraph(f"Contract SHA-256 {contract['sha256']}"),
    ])
    return _pdf("Revision brief", f"{project['name']}  /  Contract v{contract['version']}  /  {contract['status'].title()}  /  {contract['approved_at']}", contents)


def compliance_pdf(project, proof, *, include_audit_reference=True):
    counts = " · ".join(f"{value} {state.replace('_', ' ').lower()}" for state, value in proof["counts"].items())
    info = [paragraph(f"{proof['readiness'].replace('_', ' ').title()} · {counts}")]
    if proof.get("review_scope") == "requested":
        info.append(paragraph("Scope covers requested artwork changes and supplied review sources."))
    if proof["final_print_hold"]:
        info.append(paragraph("Final print hold is open for barcode approval."))
    elif any(item["id"] == "REG-gtin" and item["state"] == "PASS" for item in proof["findings"]):
        info.append(paragraph("The approved GTIN check has passed."))
    info.extend([
        paragraph("Synthetic proof for workflow demonstration." if proof["synthetic"] else f"Proof file {proof['filename']}"),
        paragraph(f"Proof SHA-256 {proof['sha256']}"),
    ])
    if include_audit_reference:
        info.append(paragraph("Full extracted values and evidence metadata are available in the JSON audit export."))
    categories = defaultdict(list)
    for item in proof["findings"]:
        categories[item["category"]].append(item)
    rows = []
    for category, reports in categories.items():
        for index, item in enumerate(reports):
            source = excerpt(item["source"], 340)
            if item.get("source_url"):
                source = Paragraph(f'<link href="{escape(item["source_url"], quote=True)}" color="#257458">{escape(source)}</link>', STYLES["cell"])
            location = _location(item["evidence"])
            if item["original_evidence"] and item["category"] != "protected":
                location += "\nOriginal " + _location(item["original_evidence"], limit=2)
            reason = item["reason"]
            if item.get("reviewer_decision"):
                reason += "\nReviewer: " + item["reviewer_decision"] + (" · " + excerpt(item["reviewer_note"], 180) if item.get("reviewer_note") else "")
            label = escape(f"{item['id']} · {item['element']}")
            if index == 0:
                section = escape(category.replace("_", " ").title())
                label = f'<font color="#257458"><b>{section}</b></font><br/>{label}'
            rows.append((Paragraph(label, STYLES["cell"]), f"{item['state'].replace('_', ' ')}\n{item['severity']}",
                         excerpt(item["expected"], 170) or "Pending", excerpt(item["observed"], 185) or "Unavailable",
                         location, reason, source))
    info.append(table(["Finding", "Result", "Expected", "Observed", "Evidence", "Reason / review", "Source"],
                      rows, [101, 68, 85, 99, 115, 150, 152]))
    return _pdf("Proof verification report",
                f"{project['name']}  /  Contract v{proof['contract_version']}  /  {proof['release'].title()}  /  {proof['created_at']}", info)


def casebook_pdf(project):
    contents = []
    groups = defaultdict(list)
    for item in project["history"]:
        case = item.get("case")
        if case and case["decision"] in {"accept", "edit", "reject"}:
            groups[case["field"] or "review"].append((item, case))
    if not groups:
        contents.append(paragraph("Reviewed decisions will appear here as they are recorded."))
    for field, cases in groups.items():
        contents.append(paragraph(field.replace("_", " ").title(), "section"))
        rows = [(item["at"], excerpt(case["element"], 160), case["decision"],
                 "Blank region" if case["target"] == "" else excerpt(case["target"], 170), excerpt(case["detail"], 220),
                 _location(case["evidence"]) + "\n" + case["source_version"]) for item, case in cases]
        contents.append(table(["Recorded", "Element", "Decision", "Target", "Reviewer note", "Versioned evidence"],
                              rows, [93, 107, 63, 104, 145, 258]))
    return _pdf("Review casebook", project["name"], contents)
