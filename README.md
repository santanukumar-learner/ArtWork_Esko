# ArtworkIQ

ArtworkIQ turns a packaging change email into a reviewable revision brief, then uses the frozen checklist to verify a revised PDF. The Berry Crunch demo uses the supplied carton and draft content sheet alongside two synthetic proofs.

- **Revision Assistant** extracts requested changes, locates artwork evidence, checks reference cells, and opens questions about dependent values. Reviewers can accept, edit, reject, or request clarification before freezing a versioned checklist.
- **Compliance Checker** verifies the checklist against a new proof, compares protected regions, and evaluates the applicable company rules and regulatory checks. Findings link to artwork evidence and use `PASS`, `FAIL`, `NEEDS_REVIEW`, or `NOT_ASSESSED`.

[115-second demo](docs/demo.md) · [Architecture and evidence notes](docs/architecture.md) · [QA audit and scorecard](docs/qa-audit.md)

## Run locally

Use Python 3.12+ and Node.js 22.13+. Open two PowerShell terminals in the project directory.

**Backend**

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m uvicorn artworkiq.api:app --app-dir backend --host 127.0.0.1 --port 8000
```

**Frontend**

```powershell
Set-Location frontend
npm ci
npm run dev
```

Set distinct `ARTWORKIQ_PRODUCT_SIGNUP_CODE` and `ARTWORKIQ_DESIGN_SIGNUP_CODE` values in `.env` or in `team-access.env` inside the storage folder. Give each code to the corresponding team. Choose **Sign up** on the team sign-in page to create a personal username and a password of at least 15 characters.

Existing shared team logins use the usernames `product` and `design` with their corresponding `ARTWORKIQ_PRODUCT_PASSWORD` and `ARTWORKIQ_DESIGN_PASSWORD` settings. Both team sessions can be active in separate tabs.

- **Product Team** submits the original packaging artwork PDF, change request email, and optional workbook. Open the request under **Submitted requests** to read the reviewed changes, accept the brief, or request changes. The same request shows the latest revised artwork and verification report after Design checks the proof.
- **Design Team** reviews the requested changes, accepts the supported rows, and sends the brief for Product approval. Product's acceptance freezes that version and enables proof verification. Choose **Open Berry Crunch demo** to open the standalone sample from the Design dashboard.
- **Project chat** keeps a separate conversation for each project. Design can switch between projects in the sidebar inbox or open the exact conversation with the chat icon in the project toolbar. Product sees the conversation on its request page. Design-only projects have a Design Team conversation.

The frontend proxies API calls to `http://127.0.0.1:8000` by default. Set `ARTWORKIQ_BACKEND_URL` before starting Next.js to change that destination. [Local workspace](http://127.0.0.1:3000) · [Product sign-in](http://127.0.0.1:3000/product/login) · [Design sign-in](http://127.0.0.1:3000/design/login)

The backend stores project history, decisions, and contract versions in SQLite. Original and proof bytes are stored locally by content hash under `ARTWORKIQ_DATA`, which defaults to `.artworkiq`. Keep that folder to retain local projects across restarts.

## Write a change request

Give each requested edit its own line. Quote exact wording for artwork text and name the printed declaration for quantities.

- `Change the net contents from 500 mL to 750 mL.`
- `Replace the warning "Disconnect power before opening" with "Switch off power before opening".`
- `Remove "Promotional pack".`
- `Add "Batch code on base" below "Model RP-100".`

Design can confirm or edit each row before approval. A request that needs visual judgment or lacks a verifiable location stays open for review. A proof comparison may also flag visible differences outside the approved edit areas.

## Proof inputs and exports

Choose the frozen checklist version and whether the proof is for an interim or final release. New projects check the approved request and any supplied compliance sources. Add a compatible JSON rulebook under **Additional compliance sources** to run applicable company rules. Keep `version`, `active_version`, rule approval, applicable country and product current. The bundled sample uses the [Dancing Fish demonstration rulebook](backend/artworkiq/dancing-fish.rules.json).

An optional approved-specification workbook uses two columns, with the field key in column A and the approved value in B. Use the `Approved Specifications` sheet and a `status` row whose value is `Approved`. Common field keys include `net_weight`, `ingredients`, `serving_size`, `serving_count`, and `gtin`. Keep one approved value per key and retain the exact approved wording. Enter the GTIN as text to preserve leading zeros. The included draft content sheet belongs with the original artwork in the Revision Assistant.

A regulatory PDF can accompany the proof as reviewer evidence. The report records the source as `NOT_ASSESSED` until an executable check has been reviewed and mapped to it.

Open **Evidence & reports** to download the revision brief PDF or CSV, the frozen contract JSON, the compliance report PDF, the JSON audit record, and the reviewer casebook PDF.

## Models and evidence

PyMuPDF extracts visible, positioned text from the dieline. PDF rendering and pixel-based comparison cover graphical regions such as logos, certification marks, and barcode artwork. OpenCV supports image comparison, and ZXing decodes supported barcode symbols. Tesseract language data enables the optional OCR fallback for difficult PDF pages. Set `ARTWORKIQ_TESSDATA` to the language-data directory when using it.

The default email extractor is local. To enable the optional semantic extraction pass, set `ARTWORKIQ_LLM_BASE_URL` and `ARTWORKIQ_LLM_MODEL`. Set `ARTWORKIQ_LLM_API_KEY` if the provider requires authentication. The adapter accepts OpenAI-compatible chat-completions endpoints. When enabled, it sends the email text to the configured endpoint. `.env.example` lists the settings.

To enable the optional proof-crop advisory, set `ARTWORKIQ_BETA_MODEL` to an image-capable model at that endpoint. This sends up to two cropped images for uncertain visual findings and records the model's observations in the audit record. The advice leaves the finding state and release readiness unchanged.

The model proposes typed changes and possible dependencies. Pydantic validates its response, and the application checks each quotation and value against the original email. A model-only proposal requires reviewer confirmation. The local extractor remains available when model output fails validation or the provider is unavailable. Exact text, approved values, rule scope, and pixel evidence determine the checks that can be automated.

The application tracks the draft workbook's status alongside its cell evidence. Conflicts and unspecified values remain open for review. A blank area can satisfy the interim barcode instruction while a missing approved GS1 replacement still blocks final print release. Demo company rules are identified separately from sourced labeling and GS1 checks.

## Test the application

Run from the project directory with the backend dependencies installed.

```powershell
& .\.venv\Scripts\python.exe -m pytest
```

Run the browser test from `frontend/`. Playwright starts separate services on ports 3100 and 8100 and uses a temporary database. Set `ARTWORKIQ_PYTHON` if the backend virtual environment is in a different location.

```powershell
npx playwright install chromium
npm run test:e2e
```

To use an installed Chrome browser, set `$env:ARTWORKIQ_PLAYWRIGHT_CHANNEL = "chrome"` and run the browser test.

The two test proofs live in `demo/`. Regenerate them from the project directory with `python scripts/make_proofs.py` using the environment that has the backend dependencies. Both proofs are labeled synthetic and intended for review practice.

Run `python scripts/export_demo.py` in the same environment to regenerate the sample briefs, contract, casebook, proof reports, and audit record in `output/`.

### Verified demo results

The QA run exercised fresh source uploads, row and bulk approval, contract version history, both synthetic proofs, evidence rendering, and reports. It also checked a cropped proof that shows the right weight without an alignable artwork region. [Full QA audit](docs/qa-audit.md)

| Proof | Pass | Fail | Needs review | Readiness |
| --- | ---: | ---: | ---: | --- |
| A · Interim | 27 | 1 | 17 | Blocked |
| B · Interim | 16 | 13 | 20 | Blocked |

Live model credentials and production print validation were outside the demo run. Model-response validation and fallback are exercised with simulated responses.
