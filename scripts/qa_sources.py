"""Trace source evidence through a running ArtworkIQ API."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

import httpx
from openpyxl import load_workbook
import pymupdf


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"


def cropped_proof():
    with pymupdf.open(DEMO / "proof-a.synthetic.pdf") as carton, pymupdf.open() as excerpt:
        page = excerpt.new_page(width=300, height=300)
        page.show_pdf_page(pymupdf.Rect(0, 0, 300, 255), carton, 0, clip=pymupdf.Rect(735, 392, 1055, 650))
        page.insert_text((16, 283), "NET WEIGHT 600 g", fontsize=13)
        return excerpt.tobytes()


def check_regions(refs, pages, source):
    dimensions = {page["page"]: (page["width"], page["height"]) for page in pages}
    for ref in refs:
        width, height = dimensions[ref["page"]]
        x0, y0, x1, y1 = ref["bbox"]
        assert -1 <= x0 < x1 <= width + 1 and -1 <= y0 < y1 <= height + 1, ref
        assert ref["source"] == source and ref["method"], ref
    return len(refs)


def run(args):
    email = (DEMO / "email.txt").read_text(encoding="utf-8-sig").strip()
    pdf, xlsx = args.artwork.read_bytes(), args.workbook.read_bytes()
    with httpx.Client(base_url=args.api, timeout=60) as client:
        response = client.post("/projects", data={"name": "Berry Crunch QA", "email": email}, files={
            "artwork": (args.artwork.name, pdf), "workbook": (args.workbook.name, xlsx),
        })
        project = response.raise_for_status().json()
        base = f"/projects/{project['id']}"
        assert project["original"]["sha256"] == sha256(pdf).hexdigest()
        assert project["workbook"]["sha256"] == sha256(xlsx).hexdigest()
        workbook = load_workbook(args.workbook, read_only=True, data_only=True)
        try:
            sheet = workbook["Content Sheet - US"]
            assert sheet["E3"].value == project["workbook"]["status"] and "Honey (9%)" in sheet["B26"].value
        finally:
            workbook.close()
        instructions = project["revision"]["instructions"]
        assert len(instructions) == 5
        assert all(item["quote"] == email[item["start"]:item["end"]] for item in instructions)
        assert client.post(f"{base}/approve").status_code == 409
        client.post(f"{base}/rows/accept-ready").raise_for_status()
        contract = client.post(f"{base}/approve").raise_for_status().json()["contracts"][0]
        assert contract["status"] == "interim"
        assert sum(row.get("decision") == "accept" for row in contract["rows"]) == 4
        summary = {"project": project["id"], "findings_traced": 0, "regions_traced": 0, "proofs": []}
        a = (DEMO / "proof-a.synthetic.pdf").read_bytes()
        b = (DEMO / "proof-b.synthetic.pdf").read_bytes()
        for name, data, stage in (
            ("proof-a.synthetic.pdf", a, "interim"), ("proof-b.synthetic.pdf", b, "interim"),
            ("partial-carton.pdf", cropped_proof(), "interim"), ("renamed-print-proof.pdf", a, "final"),
        ):
            proof = client.post(f"{base}/verify", data={"release": stage}, files={"proof": (name, data)}).raise_for_status().json()["proofs"][-1]
            assert proof["sha256"] == sha256(data).hexdigest()
            findings = proof["findings"]
            assert Counter(item["state"] for item in findings) == Counter({k:v for k,v in proof["counts"].items() if v})
            for item in findings:
                assert item["source"] and item["reason"], item
                if item["category"] in {"regulatory", "industry_standard"}:
                    assert re.match(r"https://(www\.ecfr\.gov|uscode\.house\.gov|www\.fda\.gov|ref\.gs1\.org)/", item["source_url"])
                if item["state"] == "PASS":
                    assert item["evidence"], item
                summary["regions_traced"] += check_regions(item["evidence"], proof["pages"], name)
                summary["regions_traced"] += check_regions(item["original_evidence"], project["original"]["pages"], args.artwork.name)
            weight = next(item for item in findings if item["category"] == "contract" and item["field"] == "net_weight")
            if name == "partial-carton.pdf":
                assert weight["state"] == "NEEDS_REVIEW" and weight["observed"] == "NET WEIGHT 600 g"
            if stage == "final":
                assert proof["synthetic"] and proof["readiness"] == "BLOCKED"
            report = client.get(f"{base}/exports/compliance.pdf", params={"proof_id": proof["id"]}).raise_for_status()
            assert report.content.startswith(b"%PDF")
            summary["findings_traced"] += len(findings)
            summary["proofs"].append({"file": name, "stage": stage, "readiness": proof["readiness"],
                                      "counts": proof["counts"], "weight": weight["state"]})
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artwork", type=Path)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--api", default="http://127.0.0.1:8000/api")
    run(parser.parse_args())
