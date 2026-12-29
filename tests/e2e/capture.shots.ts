// Regenerates docs/images from the running application: `make screenshots`.
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { nodeCount, waitForRun } from "./helpers";

const OUT = path.resolve(__dirname, "../../docs/images");
const FRAMES = path.join(__dirname, ".tmp", "frames");

test.use({ deviceScaleFactor: 2, viewport: { width: 1440, height: 900 } });

const region = async (page: Page, name: string, file: string) => {
  const panel = page.getByRole("region", { name, exact: true });
  await panel.scrollIntoViewIfNeeded();
  await panel.screenshot({ path: path.join(OUT, `${file}.png`) });
};

let frame = 0;
const view = async (page: Page, file: string) => {
  await page.screenshot({ path: path.join(OUT, `${file}.png`) });
  fs.copyFileSync(path.join(OUT, `${file}.png`), path.join(FRAMES, `${String(++frame).padStart(2, "0")}.png`));
};

test("capture documentation images", async ({ page }) => {
  fs.mkdirSync(OUT, { recursive: true });
  fs.rmSync(FRAMES, { recursive: true, force: true });
  fs.mkdirSync(FRAMES, { recursive: true });
  await page.request.post("/api/system/reset", { data: { confirm: true } });

  await page.goto("/ingest");
  await page.getByRole("button", { name: "Load sample dataset" }).click();
  await waitForRun(page);
  await expect(page.getByTestId("processed")).toContainText("[PERSON]");
  await view(page, "ingest-overview");
  await region(page, "Pipeline", "pipeline");
  await region(page, "Data quality", "quality-score");
  await region(page, "De-identification evaluation", "deidentification-evaluation");
  await region(page, "Before and after", "before-after");
  await region(page, "Match review queue", "match-review");

  await page.getByRole("link", { name: /Ask/ }).click();
  await page.getByRole("button", { name: "Run question 1" }).click();
  await expect(page.getByTestId("count")).toHaveText("13");
  await view(page, "ask-answer");
  await page.getByTestId("evidence").first().screenshot({ path: path.join(OUT, "evidence-card.png") });

  await page.getByRole("link", { name: "Show path in graph" }).first().click();
  await expect.poll(() => nodeCount(page)).toBe(4);
  await page.waitForTimeout(400);
  await view(page, "graph-evidence-path");

  await page.getByRole("button", { name: "Reset view" }).click();
  await page.getByLabel("Start from a condition").selectOption("condition:CKD");
  await expect.poll(() => nodeCount(page)).toBeGreaterThan(10);
  await page.waitForTimeout(400);
  await view(page, "graph-biology");

  await page.getByRole("link", { name: /Ask/ }).click();
  await page.getByRole("combobox", { name: "Condition", exact: true }).selectOption("CKD");
  await page.getByRole("button", { name: "Run question 3" }).click();
  await region(page, "Gene, protein and pathway associations", "verification-labels");
  await page.getByRole("button", { name: "Run question 1" }).click();
  await expect(page.getByTestId("count")).toHaveText("13");

  await page.getByRole("link", { name: /Ingest/ }).click();
  await page.getByRole("button", { name: "Load additional demonstration dataset" }).click();
  await waitForRun(page);
  await page.getByRole("link", { name: /Ask/ }).click();
  await page.getByRole("button", { name: "Run question 1" }).click();
  await expect(page.getByTestId("change")).toContainText("13 → 14");
  await view(page, "answer-changed");

  await page.getByRole("link", { name: /Export/ }).click();
  await page.getByLabel("Include redacted notes").check();
  await page.getByRole("button", { name: "Preview export" }).click();
  await expect(page.getByTestId("blocked")).toBeVisible();
  await view(page, "export-blocked");
});
