import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

test("signs up and signs back in with a personal account for each team", async ({ page }) => {
  for (const [team, label, dashboard] of [
    ["design", "Design Team", "Design dashboard"],
    ["product", "Product Team", "Artwork requests"],
  ] as const) {
    const username = `new-${team}-${Date.now()}`;
    const password = "personal password for browser tests";
    await page.goto(`/${team}/login`);
    await page.getByRole("link", { name: "Sign up", exact: true }).click();
    await expect(page.getByRole("heading", { name: `${label} sign-up` })).toBeVisible();
    await page.getByLabel("Username", { exact: true }).fill(username);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByLabel("Team signup code").fill(`${team}-enrollment-for-browser-tests`);
    await page.getByRole("button", { name: "Sign up", exact: true }).click();
    await expect(page.getByRole("heading", { name: dashboard })).toBeVisible();
    const session = await page.request.get(`/api/auth/${team}/session`);
    expect(await session.json()).toEqual({ team, username });

    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await expect(page.getByRole("heading", { name: `${label} sign-in` })).toBeVisible();
    await page.getByLabel("Username", { exact: true }).fill(username);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByRole("heading", { name: dashboard })).toBeVisible();
  }
});

test("holds Design for Product approval, exchanges project messages, and shares the checked proof", async ({ page, context }) => {
  const original = resolve(process.env.ARTWORKIQ_DEMO_DIR ?? "../demo", "berry-crunch.original.pdf");
  const revised = resolve(process.env.ARTWORKIQ_DEMO_DIR ?? "../demo", "proof-b.synthetic.pdf");
  const name = "Berry Crunch product handoff";
  const email = "Hi Design Team, please change the net weight from 480 g to 600 g in the next run.";

  await page.goto("/");
  await page.getByRole("link", { name: /Product Team/ }).click();
  await expect(page).toHaveURL(/\/product\/login$/);
  await expect(page.getByRole("heading", { name: "Product Team sign-in" })).toBeVisible();
  await page.getByLabel("Password", { exact: true }).fill("product-account-for-browser-tests");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Artwork requests" })).toBeVisible();
  await page.getByLabel("Project name").fill(name);
  await page.getByLabel("Original artwork", { exact: true }).setInputFiles(original);
  await page.getByLabel("Change request email").fill(email);
  await page.getByRole("button", { name: "Send to Design Team" }).click();
  await expect(page.getByText(`${name} was sent to the Design Team.`)).toBeVisible();
  const requests = page.getByRole("region", { name: "Submitted requests" });
  const submitted = requests.getByRole("listitem").filter({ hasText: name });
  await expect(submitted).toContainText("Submitted");
  expect((await page.request.get("/api/projects")).status()).toBe(401);

  const designer = await context.newPage();
  await designer.goto("/design");
  await expect(designer).toHaveURL(/\/design\/login$/);
  await designer.getByLabel("Password", { exact: true }).fill("product-account-for-browser-tests");
  await designer.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(designer.getByRole("main").getByRole("alert")).toContainText("incorrect for this workspace");
  await designer.getByLabel("Password", { exact: true }).fill("design-account-for-browser-tests");
  await designer.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(designer.getByRole("heading", { name: "Design dashboard" })).toBeVisible();
  const otherProject = "Second carton design conversation";
  const second = await designer.request.post("/api/projects", { multipart: {
    name: otherProject, email,
    artwork: { name: "second-carton.pdf", mimeType: "application/pdf", buffer: readFileSync(original) },
  } });
  expect(second.ok()).toBeTruthy();
  await designer.getByRole("button", { name: "Project chat", exact: true }).click();
  const conversations = designer.getByRole("region", { name: "Conversations" });
  await conversations.getByRole("button", { name: new RegExp(otherProject) }).click();
  const otherChat = designer.getByRole("region", { name: otherProject, exact: true });
  await expect(otherChat.getByText("Design Team conversation")).toBeVisible();
  await otherChat.getByRole("textbox", { name: "Message", exact: true }).fill("Discuss the second carton here.");
  await otherChat.getByRole("button", { name: "Send message" }).click();
  await expect(otherChat.getByText("Discuss the second carton here.")).toBeVisible();
  await expect(conversations.getByRole("button", { name: new RegExp(otherProject) })).toContainText("Discuss the second carton here.");

  const search = conversations.getByRole("searchbox", { name: "Search project chats" });
  await search.fill(name);
  await expect(conversations.getByRole("button", { name: new RegExp(otherProject) })).toHaveCount(0);
  await conversations.getByRole("button", { name: new RegExp(name) }).click();
  const designChat = designer.getByRole("region", { name, exact: true });
  await expect(designChat.getByText("Discuss the second carton here.")).toHaveCount(0);
  await designChat.getByRole("button", { name: "Open project", exact: true }).click();
  await expect(designer.getByRole("heading", { name })).toBeVisible();
  await designer.getByText("Product Team change email", { exact: true }).click();
  await expect(designer.getByText(email, { exact: true })).toBeVisible();
  await expect(designer.getByRole("region", { name: "Original artwork" }).getByTestId("artwork-canvas")).toBeVisible();
  const brief = designer.getByRole("region", { name: "Revision findings" });
  await brief.getByRole("button", { name: /^Net quantity/ }).click();
  await brief.getByRole("button", { name: "Accept", exact: true }).click();
  await expect(brief.getByRole("button", { name: /^Net quantity.*Accepted/ })).toBeVisible();

  await requests.getByRole("button", { name: "Refresh requests" }).click();
  await expect(submitted).toContainText("In design review");
  await expect(submitted.getByRole("link", { name: "Download report" })).toHaveCount(0);
  await designer.getByRole("button", { name: "Send for Product approval", exact: true }).click();
  await expect(designer.getByText("Review 1 is awaiting Product approval.")).toBeVisible();
  await designer.getByRole("button", { name: "Compliance checker", exact: true }).click();
  await expect(designer.getByRole("heading", { name: "Product approval is needed" })).toBeVisible();
  await expect(designer.getByRole("button", { name: "Verify proof", exact: true })).toHaveCount(0);

  await submitted.getByRole("link", { name: "Review and chat" }).click();
  const changeBrief = page.getByRole("region", { name: "Change brief" });
  await expect(changeBrief.getByText("600 g", { exact: true })).toBeVisible();
  await expect(changeBrief.getByRole("button", { name: "Accept brief" })).toBeEnabled();
  const unavailableApi = /\/api\/projects\/[a-f0-9]{32}\/messages\?after=/;
  await designer.route(unavailableApi, (route) => route.fulfill({ status: 404, json: { detail: "Not found" } }));
  await designer.getByRole("button", { name: `Open chat for ${name}` }).click();
  await expect(designChat.getByText("This conversation is unavailable on the connected backend.")).toBeVisible();
  await expect(designChat.getByText("Loading conversation…")).toHaveCount(0);
  await designer.unroute(unavailableApi);
  await designChat.getByRole("button", { name: "Retry" }).click();
  await expect(designChat.getByRole("textbox", { name: "Message", exact: true })).toBeEnabled();
  await expect(conversations.getByRole("button", { name: new RegExp(name) })).toHaveAttribute("aria-pressed", "true");

  await designer.setViewportSize({ width: 390, height: 844 });
  await expect(designChat).toBeVisible();
  await expect(conversations).toBeHidden();
  await designChat.getByRole("button", { name: "Back to project chats" }).click();
  await expect(conversations).toBeVisible();
  await conversations.getByRole("button", { name: new RegExp(name) }).click();
  await expect(designChat).toBeVisible();
  expect(await designer.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await designer.setViewportSize({ width: 1440, height: 1100 });
  const productChat = page.getByRole("region", { name: "Project chat" });
  await designChat.getByRole("textbox", { name: "Message", exact: true }).fill("Can you confirm 600 g for the next run?");
  await designChat.getByRole("button", { name: "Send message" }).click();
  await page.bringToFront();
  await expect(productChat.getByText("Can you confirm 600 g for the next run?")).toBeVisible();
  await productChat.getByRole("textbox", { name: "Message", exact: true }).fill("Yes, 600 g is confirmed.");
  await productChat.getByRole("button", { name: "Send message" }).click();
  await designer.bringToFront();
  await expect(designChat.getByText("Yes, 600 g is confirmed.")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(productChat.getByText("Yes, 600 g is confirmed.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 1100 });
  await changeBrief.getByRole("button", { name: "Accept brief" }).click();
  await expect(page.getByText("Ready for design", { exact: true })).toBeVisible();
  await designer.bringToFront();
  await designer.getByRole("button", { name: "Revision assistant", exact: true }).click();
  await expect(designer.getByText(/Accepted by Product/)).toBeVisible();
  await designer.getByRole("button", { name: "Open proof checker" }).click();
  await expect(designer.getByText("Product Team can open the revised carton and report after verification.")).toBeVisible();
  await designer.getByLabel("Revised proof", { exact: true }).setInputFiles(revised);
  await designer.getByRole("button", { name: "Verify proof", exact: true }).click();
  await expect(designer.getByRole("link", { name: "Compliance PDF" })).toBeVisible();

  await designer.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(designer).toHaveURL(/\/design\/login$/);
  await page.goto("/product");
  await expect(submitted).toContainText("Proof needs attention");
  await expect(submitted).toContainText("proof-b.synthetic.pdf");
  const cartonLink = submitted.getByRole("link", { name: "Open revised PDF" });
  const carton = await page.request.get((await cartonLink.getAttribute("href"))!);
  expect(carton.ok()).toBeTruthy();
  expect((await carton.body()).subarray(0, 4).toString()).toBe("%PDF");
  const reportLink = submitted.getByRole("link", { name: "Download report" });
  const [download] = await Promise.all([page.waitForEvent("download"), reportLink.click()]);
  expect(download.suggestedFilename()).toBe("proof-verification-report.pdf");

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(cartonLink).toBeVisible();
  await expect(reportLink).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
