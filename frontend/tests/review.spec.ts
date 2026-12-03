import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { resolve } from "node:path";

const demoFile = (name: string) => resolve(process.env.ARTWORKIQ_DEMO_DIR ?? "../demo", name);
const sha256 = (filename: string) => createHash("sha256").update(readFileSync(filename)).digest("hex");

test.beforeEach(async ({ page }) => {
  const login = await page.request.post("/api/auth/design/login", { data: { username: "design", password: "design-account-for-browser-tests" } });
  expect(login.ok()).toBeTruthy();
});

test("reviews the original carton, checks both synthetic proofs and downloads a report", async ({ page }) => {
  await page.goto("/design");
  await page.getByRole("button", { name: "Open Berry Crunch demo" }).click();
  await expect(page).toHaveURL(/project=/);
  const changes = page.getByRole("region", { name: "Revision findings" });
  await expect(changes.getByRole("heading", { name: "Change brief" })).toBeVisible();
  await expect(page.getByText(/Artwork declares Honey \(1%\).*Honey \(9%\)/).first()).toBeVisible();
  const carton = page.getByRole("region", { name: "Original artwork" });
  await expect(carton.getByTestId("artwork-canvas")).toBeVisible();

  async function accept(element: RegExp) {
    await changes.getByRole("button", { name: element }).click();
    await changes.getByRole("button", { name: "Accept", exact: true }).click();
    await expect(changes.getByRole("button", { name: element }).filter({ hasText: "Accepted" })).toBeVisible();
  }

  await expect(carton.getByRole("button", { name: "Locate Net quantity" })).toHaveAttribute("aria-pressed", "true");
  await accept(/^Net quantity/);
  await accept(/^Ingredient declaration.*oil/i);
  await accept(/^Marketing slogan/);
  await accept(/^Barcode and human-readable digits/);
  await page.getByRole("button", { name: "Freeze checklist" }).click();
  await expect(page.getByText(/Checklist v\d+ frozen/)).toBeVisible();
  await page.getByRole("button", { name: "Open proof checker" }).click();
  await page.getByLabel("Verification stage").selectOption("interim");
  await page.getByRole("button", { name: "Check proof A" }).click();
  const findings = page.getByRole("region", { name: "Verification findings" });
  const proofSelector = page.getByLabel("Select verification run");
  await expect(proofSelector.locator("option:checked")).toHaveText(/proof-a/i);
  await expect(findings.getByRole("button", { name: /net quantity.*pass/i }).first()).toBeVisible();
  await expect(findings.getByRole("button", { name: /barcode.*pass/i }).first()).toBeVisible();

  await page.getByLabel("Verification stage").selectOption("final");
  await page.getByRole("button", { name: "Check proof B" }).click();
  await expect(proofSelector.locator("option:checked")).toHaveText(/proof-b/i);
  await expect(findings.getByRole("button", { name: /net quantity.*fail/i }).first()).toBeVisible();
  await expect(findings.getByRole("button", { name: /logo.*fail/i }).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Revised artwork" }).getByTestId("artwork-canvas")).toBeVisible();

  const reportPath = await page.getByRole("link", { name: "Compliance PDF" }).getAttribute("href");
  expect(reportPath).toBeTruthy();
  const pdf = await page.request.get(reportPath!);
  expect(pdf.ok()).toBeTruthy();
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
  expect((await pdf.body()).subarray(0, 4).toString()).toBe("%PDF");
});

test("uploads the supplied source files, freezes approved rows, and holds final print without an approved GTIN", async ({ page }) => {
  const original = demoFile("berry-crunch.original.pdf");
  const workbook = demoFile("berry-crunch.draft.xlsx");
  const email = readFileSync(demoFile("email.txt"), "utf8").replace(/^\uFEFF/, "").trim();
  await page.goto("/design");
  await page.getByRole("button", { name: "New project", exact: true }).first().click();
  await page.getByLabel("Project name").fill("Berry Crunch browser QA");
  await page.getByLabel("Original artwork", { exact: true }).setInputFiles(original);
  await page.getByLabel("Reference content sheet").setInputFiles(workbook);
  await page.getByLabel("Change request email").fill(email);
  await page.getByRole("button", { name: "Analyze artwork" }).click();
  await expect(page.getByRole("heading", { name: "Berry Crunch browser QA" })).toBeVisible();

  const project = new URL(page.url()).searchParams.get("project");
  expect(project).toBeTruthy();
  const base = `/api/projects/${project}`;
  const revision = await (await page.request.get(base)).json();
  expect(revision.email).toBe(email);
  expect(revision.original.sha256).toBe(sha256(original));
  expect(revision.workbook.sha256).toBe(sha256(workbook));
  expect(revision.revision.instructions).toHaveLength(5);
  for (const instruction of revision.revision.instructions) expect(email).toContain(instruction.quote);

  const brief = page.getByRole("region", { name: "Revision findings" });
  const freeze = page.getByRole("button", { name: "Freeze checklist", exact: true });
  await expect(freeze).toBeDisabled();
  await expect(page.getByRole("region", { name: "Original artwork" }).getByTestId("artwork-canvas")).toBeVisible();
  await brief.getByRole("button", { name: /ingredient declaration.*sweetener/i }).click();
  await expect(brief.getByRole("button", { name: "Accept", exact: true })).toBeDisabled();
  await expect(brief.getByText("Honey (1%)", { exact: true }).first()).toBeVisible();
  await expect(brief.getByText("Content Sheet - US!B26", { exact: true })).toBeVisible();
  await expect(brief.getByText(/Honey \(9%\)/).first()).toBeVisible();
  await expect(brief.getByText(/berry-crunch\.draft\.xlsx/).first()).toBeVisible();
  await expect(brief.getByText(/PDF points/).first()).toBeVisible();

  await brief.getByRole("button", { name: /^Net quantity/ }).click();
  await brief.getByRole("button", { name: "Accept", exact: true }).click();
  await expect(freeze).toBeEnabled();
  await freeze.click();
  await expect(page.getByText("Checklist v1 frozen")).toBeVisible();
  let contract = await (await page.request.get(`${base}/exports/contract.json?contract_version=1`)).json();
  expect(contract.rows.filter((row: { decision?: string }) => row.decision === "accept")).toHaveLength(1);
  expect(contract.rows.find((row: { field: string }) => row.field === "sweetener").status).toBe("needs_review");

  await page.getByRole("button", { name: /Accept ready rows \(\d+\)/ }).click();
  await expect(page.getByText("Ready rows accepted. Open questions still need review.")).toBeVisible();
  await page.getByRole("button", { name: "Freeze new version" }).click();
  await expect(page.getByText("Checklist v2 frozen")).toBeVisible();
  contract = await (await page.request.get(`${base}/exports/contract.json?contract_version=2`)).json();
  expect(contract.rows.filter((row: { decision?: string }) => row.decision === "accept")).toHaveLength(4);
  expect(contract.rows.find((row: { field: string }) => row.field === "sweetener").status).toBe("needs_review");

  await page.getByRole("button", { name: "Open proof checker" }).click();
  await page.getByLabel("Revised proof", { exact: true }).setInputFiles({
    name: "damaged.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7\ntruncated proof"),
  });
  await page.getByRole("button", { name: "Verify proof", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: /PDF could not be read/i })).toBeVisible();
  await expect(page.getByLabel("Select verification run")).toHaveCount(0);

  await page.getByLabel("Revised proof", { exact: true }).setInputFiles(demoFile("proof-b.synthetic.pdf"));
  await page.getByRole("button", { name: "Verify proof", exact: true }).click();
  const selector = page.getByLabel("Select verification run");
  const findings = page.getByRole("region", { name: "Verification findings" });
  await expect(selector.locator("option:checked")).toHaveText(/proof-b.*v2.*Interim/i);
  await findings.getByRole("button", { name: /net quantity.*revision contract.*fail/i }).click();
  await expect(findings.getByText("480g", { exact: true }).first()).toBeVisible();
  await expect(findings.getByRole("heading", { name: "Original evidence" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Revised artwork" }).getByRole("button", { name: "Locate Net quantity" })).toBeVisible();
  await findings.getByLabel("Reviewer decision").selectOption("accept");
  await findings.getByLabel("Reviewer note").fill("Confirmed the obsolete weight from the proof.");
  await findings.getByRole("button", { name: "Save finding decision" }).click();
  await expect(findings.getByText(/Accept recorded.*obsolete weight/)).toBeVisible();
  await expect(findings.getByRole("button", { name: /net quantity.*revision contract.*fail/i })).toBeVisible();
  await expect(findings.getByRole("button", { name: /logo.*protected artwork.*fail/i }).first()).toBeVisible();

  await page.getByLabel("Verification stage").selectOption("final");
  await page.getByLabel("Revised proof", { exact: true }).setInputFiles(demoFile("proof-a.synthetic.pdf"));
  await page.getByRole("button", { name: "Verify proof", exact: true }).click();
  await expect(selector.locator("option:checked")).toHaveText(/proof-a.*v2.*Final/i);
  await expect(page.getByText("Final print release on hold.")).toBeVisible();
  await findings.getByRole("button", { name: /GS1.*industry standard.*fail/i }).click();
  await expect(findings.getByRole("link", { name: "Open source document" })).toHaveAttribute("href", /gs1\.org/);
  await expect(findings.getByRole("button", { name: /net quantity.*revision contract.*pass/i })).toBeVisible();

  await page.reload();
  await page.getByRole("button", { name: "Compliance checker", exact: true }).click();
  await page.getByLabel("Select verification run").selectOption({ label: "proof-b.synthetic.pdf · v2 · Interim" });
  await findings.getByRole("button", { name: /net quantity.*revision contract.*fail/i }).click();
  await expect(findings.getByText(/Accept recorded.*obsolete weight/)).toBeVisible();
});
