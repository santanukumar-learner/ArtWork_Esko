# ArtworkIQ QA and hackathon scorecard

## Scope and verdict

The Revision Assistant meets the supplied Berry Crunch brief as a review workflow. The Compliance Checker meets the prototype brief for source-linked, versioned proof verification over the tested carton. Production sign-off and broader regulatory coverage remain incomplete. The supplied architecture report states that the official second challenge text was unavailable. The compliance assessment uses the Module 2 requirements in the pasted project brief. [Supplied architecture report](../../Packaging_Framework_Architecture_Report.pdf)

## Evidence and workflow

| Check | Result |
| --- | --- |
| Original inputs | Uploaded the original PDF and actual workbook through multipart intake. SHA-256 matched both files. Independently read the workbook status at `Content Sheet - US!E3` and the recipe at `B26`. Verified all five extracted email offsets against the submitted string. |
| Change brief | Identified 600 g, sunflower oil, date syrup, exact replacement slogan, and interim blank barcode. The original oil wording and sunflower seeds remain distinct. The Honey (1%) versus draft Honey (9%) conflict retains both sources. |
| Dependencies | The weight change raises serving count, serving size, U.S. quantity declaration, and GTIN questions. Ingredient changes raise formulation, nutrition, allergen, and claim questions. The carbohydrate comparison includes the workbook’s different basis at B46 when available, so B53 is a reconciliation question. |
| Reviewer approval | Freeze requires at least one deliberate row approval. Unreviewed rows stay open in the frozen snapshot. Invalid replacement inputs are rejected, and a later source answer leaves rejected rows excluded. Version 1 remains byte-identical as an exported contract object after edits and a version 2 freeze. |
| Proof A, interim | The four approved updates pass, including visually empty barcode artwork. The same proof is blocked on the printed “No Added Sugar” claim alongside an explicitly named added sugar in the visible ingredients. Final barcode approval stays open. [21 CFR § 101.60(c)(2)](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-B/part-101/subpart-D/section-101.60#p-101.60(c)(2)) · [GS1 § 2.3](https://ref.gs1.org/standards/gtin-management/1.1.0/#page=12) |
| Proof B, interim | Fails old 480 g, coconut oil, retained honey, wrong slogan, old UPC, and an altered front logo. Company-policy and contract checks can both report the same underlying defect. |
| Additional negative | Used a clipped front-panel excerpt of Proof A containing visible 600 g text. The exact text is observed and the weight check remains `NEEDS_REVIEW` because the source region cannot be registered. Clipped form glyphs are excluded from the evidence. |
| Further negatives | Rotated proof, retained barcode fragments, contradictory and malformed email inputs, stale or out-of-market rules, retired GTIN in an approved workbook, corrupt PDF, and final review of a renamed synthetic proof on a superseded checklist have regression coverage. |

The live QA run exercised the production frontend’s API proxy. It traced **187 findings and 369 artwork evidence references** across four proof runs. The check verified source names and reasons, evidence bounds and extraction methods, a localized proof reference for every pass, and official URLs on regulatory and GS1 findings. Source bytes and document hashes were compared independently. [Trace summary](../output/audit/qa-source-trace.json) · [Reproduction script](../scripts/qa_sources.py)

The final run passed **34 pytest cases**, **2 Chrome Playwright workflows**, and the Next.js production build with TypeScript validation. The Playwright suite covered real source upload, rejected malformed input, the reviewer workflow, both proof fixtures, visible evidence, saved reviewer notes after reload, and PDF download. The Python test client emitted one dependency deprecation warning.

| Proof | Stage | Pass | Fail | Needs review | Not assessed | Readiness |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| A | Interim | 27 | 1 | 17 | 0 | Blocked |
| B | Interim | 16 | 13 | 20 | 0 | Blocked |
| Clipped carton | Interim | 1 | 0 | 44 | 1 | Review required |
| Renamed A | Final | 25 | 5 | 16 | 1 | Blocked |

## Defects fixed

- Packed quantity and ingredient quantities are now distinguished in email extraction. Mixed or conditional oils and invalid GTIN strings stay open for review.
- Freeze requires an explicit row or bulk approval. Untouched, rejected, and open rows retain separate states. Reviewer-entered placeholders, unitless quantities, and invalid GTIN check digits are rejected.
- A matching string without a registered artwork region can no longer pass the location check. The PDF parser screens clipped form text before emitting evidence. Missing fields amid raster content are treated as uncertain.
- Interim barcode verification checks residual marks. Final checks reject a retired GTIN on a declared quantity change and block a superseded or unresolved checklist and a declared synthetic proof.
- The sugar-claim finding links the visible claim and the ingredients to the exact cited rule. Manufacturer identity alone now triggers manual review of place-of-business details.
- The proof viewer shows finding category, source filename, extraction method, PDF bounds, workbook cell, and an official source link where applicable. Failed edit and answer submissions preserve the draft input. Interim is the default proof stage.

## Seven-criterion score

| Criterion | Score | Reason |
| --- | ---: | --- |
| Problem understanding | **14/15** | Identifies what the packaging reviewer can act on, what production must confirm, and how the source hierarchy resolves conflicts. Second challenge coverage is assessed against the available Module 2 brief. |
| Innovation | **13/15** | An immutable, executable handoff links the change email to proof checks. Dependency findings, protected regions, and prior decisions survive that handoff. |
| Technical execution | **17/20** | Full local pipeline, browser source upload, versioned reviews, proof negatives, and report exports. Automatic interpretation is still limited on unfamiliar layouts and additional regulatory documents. |
| Meaningful AI usage | **9/15** | Structured email inference and bounded crop advice have validation tests. The demonstrated run was local and deterministic, with live model accuracy unmeasured. |
| Trust, evidence, reliability | **13/15** | Exact email spans, source hashes, real cells and artwork coordinates, approval history, and explicit uncertainty. Novel graphical regions and legal applicability still require review. |
| User experience | **8/10** | Reviewer actions, localized evidence, proof filters, and downloads work in Chrome. Dedicated panel navigation and self-service rulebook editing remain limited. |
| Demo quality | **9/10** | A timed 115-second path demonstrates the fresh brief, freeze, both proofs, independent compliance, and export with real sample inputs. A live delivery rehearsal with a presenter remains unverified. |
| **Total** | **83/100** | Independent QA score for the submitted prototype and the available rubric. |

## Remaining limits

- Regulatory coverage is a curated set of U.S. checks. An arbitrary uploaded regulatory PDF is retained with its file hash and `NOT_ASSESSED` until mapped to a vetted executable rule. The app does not establish production compliance.
- Approved date-syrup wording, serving measures, nutrition, claim eligibility, and the replacement GTIN require source approval. Print calibration, barcode grade, and physical typography need production measurements.
- Outlined seller and certification marks in the sample use measured, fingerprint-scoped reference crops. Unknown carton layouts may require manual region confirmation. OCR quality and accuracy across a wider packaging corpus remain unmeasured.
- Review history is local. The prototype lacks authenticated reviewer roles and signatures. Rulebooks can be uploaded and inspected, while in-app rule authoring and regulatory lifecycle automation remain incomplete.
- The model adapters were exercised with simulated responses. No live model, broad market validation, or accessibility conformance is claimed.
