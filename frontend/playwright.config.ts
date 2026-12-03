import { existsSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { defineConfig } from "@playwright/test";

const root = resolve(process.cwd(), "..");
const localPython = process.platform === "win32"
  ? join(root, ".venv", "Scripts", "python.exe")
  : join(root, ".venv", "bin", "python");
const python = process.env.ARTWORKIQ_PYTHON ?? (existsSync(localPython) ? localPython : "python");
const backendURL = "http://127.0.0.1:8100";
const frontendURL = "http://127.0.0.1:3100";

export default defineConfig({
  testDir: "./tests",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: frontendURL,
    browserName: "chromium",
    channel: process.env.ARTWORKIQ_PLAYWRIGHT_CHANNEL,
    viewport: { width: 1440, height: 1100 },
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: `"${python}" -m uvicorn artworkiq.api:app --app-dir backend --host 127.0.0.1 --port 8100`,
      cwd: root,
      url: `${backendURL}/docs`,
      timeout: 90_000,
      env: { ARTWORKIQ_DATA: mkdtempSync(join(tmpdir(), "artworkiq-playwright-")), ARTWORKIQ_LLM_BASE_URL: "",
        ARTWORKIQ_PRODUCT_PASSWORD: "product-account-for-browser-tests", ARTWORKIQ_DESIGN_PASSWORD: "design-account-for-browser-tests",
        ARTWORKIQ_PRODUCT_SIGNUP_CODE: "product-enrollment-for-browser-tests",
        ARTWORKIQ_DESIGN_SIGNUP_CODE: "design-enrollment-for-browser-tests" },
    },
    {
      command: "npm run dev -- --port 3100",
      url: frontendURL,
      timeout: 90_000,
      env: { ARTWORKIQ_BACKEND_URL: backendURL, ARTWORKIQ_NEXT_DIST_DIR: ".next-e2e" },
    },
  ],
});
