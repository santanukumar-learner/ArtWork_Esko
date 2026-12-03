# ArtworkIQ architecture

```mermaid
flowchart TB
  subgraph Intake
    A[Original artwork PDF]
    E[Change email]
    W[Reference workbook]
    B[Revised proof PDF]
  end
  A --> I[Source intake and SHA-256 versioning]
  E --> I
  W --> I
  B --> I
  I --> D[PDF text, word boxes, rendered crops and workbook cells]
  D --> Alpha[Alpha · exact text, field and dependency checks]
  D --> Beta[Beta · selective OCR, barcode and visual comparison]
  Beta --> Advisory[Optional visual model · observations on uncertain crops]
  I --> L[Optional semantic email extraction]
  L --> V[Pydantic validation and source-span validation]
  V --> Alpha
  Alpha --> R[Reconcile findings with source evidence]
  Beta --> R
  R --> M1[Revision Assistant · rows, conflicts and questions]
  M1 --> H[Reviewer decisions and answers]
  H --> C[Versioned revision contract]
  C --> M2[Compliance Checker · verify authorized changes]
  R --> M2
  Advisory --> M2
  Rules[Company rules and sourced checks] --> M2
  M2 --> Reports[Findings, readiness, PDF and JSON]
  H --> S[(SQLite history and reviewer cases)]
  Reports --> S
  S --> F[Local similarity lookup for reviewed cases]
```

## Evidence and decisions

| Area | Approach |
| --- | --- |
| Document intelligence | PyMuPDF extracts positioned text. Artwork evidence uses one-based page numbers and PDF-point rectangles. Selective OCR and crops support hard-to-read or graphical regions. `openpyxl` transcribes reference labels and values with sheet and cell addresses. |
| Change dependencies | Explicit operations link to related review tasks. For example, net quantity links to serving count and the GS1 decision. Oil and sweetener replacements link to ingredient order, nutrition, claims, and allergen review. |
| Source reconciliation | Observed carton text establishes the baseline. Email quotations establish the requested changes. The reference workbook contributes its own values and approval status. Reviewer answers attach approved values to the relevant rows. |
| Verification | The approved contract records the version and target values. Proof checks compare those targets with observed text and inspect protected regions in the original and revised artwork. The checker evaluates rule scope and evaluation mode before producing a finding. |
| Model choice | The optional provider helps interpret informal email. A typed graph and exact evidence checks establish what can be acted on. Potential model impacts are constrained by the graph. A local similarity lookup retrieves prior reviewer cases for context. |

## Berry Crunch source inspection

The supplied PDF contains a single carton dieline. The back panel carries the printed `480g`, the rapeseed/sunflower oil wording, `Honey (1%)`, the old slogan, and barcode `1 20000 00003 6`. The visible Nutrition Facts on the left panel reads `8 servings per container`. The extracted serving-size text reads `Serving size 85`, with its unit and household measure still requiring confirmation. The PDF also contains text covered by the visible Nutrition Facts panel, so rendered evidence matters when selecting the baseline.

The workbook status is `Draft / In Review` in `Content Sheet - US!E3`. `B26` records `Honey (9%)`, uses different berry wording, repeats sunflower seeds, and omits ingredients visible in the PDF including walnuts, flax seeds, dried strawberries, and pumpkin seeds. The visible panel's `66g` total carbohydrate differs from `15g` at `B53`. The `480g` at `D46` is a formula scenario header. The workbook gives no approved recipe, serving quantities, or nutrition declaration for the revised pack.

The email authorizes `600 g`, sunflower oil only, date syrup, the exact replacement slogan, and a blank barcode region for the interim proof. Date-syrup wording or percentage, full ingredients, serving details, nutrition, and formulation-dependent claims are review questions. The draft workbook's `9%` and the artwork's `1%` describe the competing honey baselines.

## Sources for the US review

- A fixed-weight retail pack ordinarily requires both U.S. customary and SI net quantity on the principal display panel, with applicable placement and declaration rules. The prototype can surface an absent unit or a placement question and keeps the approved statement and production review with the reviewer. [15 U.S.C. § 1453(a)(2)–(3)](https://uscode.house.gov/us/usc/119-120/t15/s1453/) · [21 CFR § 101.7](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-B/part-101/subpart-A/section-101.7)
- The existing “No Added Sugar” claim requires review against the revised ingredients. The regulation applies conditions where a sugar-containing ingredient functions as added sugar. The date-syrup email gives a reason to review the claim and nutrition data with the approved formulation. [21 CFR § 101.60(c)(2)](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-B/part-101/subpart-D/section-101.60#p-101.60(c)(2))
- Changing the declared net content of a trade item requires a new GTIN under the cited GS1 allocation rule. The interim barcode can remain blank by request. Final review requires the actual replacement and artwork. [GS1 GTIN Management Standard v1.1, § 2.3](https://ref.gs1.org/standards/gtin-management/1.1.0/#page=12)

The regulatory checks support review of this US example. Production approval, source formulation verification, color targets, physical type size, and scanner performance remain with the appropriate reviewers and print controls. The bundled Dancing Fish policies are demonstration company rules. Novel dielines depend on evidence quality and available anchors for panel and crop comparisons.
