// The six-minute founder demonstration, end to end, with external network access blocked.
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import { clickElement, guard, nodeCount, shot, truth, waitForRun } from "./helpers";

test("demonstration flow", async ({ page, context }) => {
  const { external, errors } = await guard(context, page);

  await page.request.post("/api/system/reset", { data: { confirm: true } });

  // Negative control: prove the block is really in force.
  await page.goto("/");
  await expect(page).toHaveURL(/ingest/);
  const reachable = await page.evaluate(() => fetch("https://example.com", { mode: "no-cors" }).then(() => true).catch(() => false));
  expect(reachable).toBe(false);
  external.length = 0;
  errors.length = 0;

  await expect(page.locator(".sidebar .synthetic")).toHaveText("SYNTHETIC DATA");
  await expect(page.getByText("No data yet.")).toBeVisible();
  await shot(page, "01-ingest-empty");

  await page.getByRole("button", { name: "Load sample dataset" }).click();
  await waitForRun(page);
  for (const stage of ["READ", "MATCH", "DE-IDENTIFY", "STANDARDISE", "CONNECT", "SCORE"]) {
    await expect(page.getByTestId(`stage-${stage}`)).toContainText("SUCCESS");
  }
  await expect(page.getByTestId("count-patients")).toHaveText("207");
  expect(Number(await page.getByTestId("quality-after").innerText())).toBeGreaterThan(Number(await page.getByTestId("quality-before").innerText()));
  await expect(page.getByTestId("deid-All")).toContainText("%");
  await expect(page.getByTestId("original")).toContainText("Patient:");
  await expect(page.getByTestId("processed")).toContainText("[PERSON]");
  await shot(page, "02-ingest");
  await page.getByText("De-identification evaluation").scrollIntoViewIfNeeded();
  await shot(page, "03-ingest-scorecards");

  await page.getByRole("link", { name: /Graph/ }).click();
  await expect(page.getByText("Choose a starting point.")).toBeVisible();
  await page.getByLabel("Search the graph").fill("OVH-P-0005");
  await page.getByRole("button", { name: /OVH-P-0005/ }).click();
  await expect(page.getByRole("complementary", { name: "Details" }).getByText("patient:OVH-P-0005")).toBeVisible();
  const first = await nodeCount(page);
  expect(first).toBeGreaterThan(2);
  await clickElement(page, "condition:T2DM").catch(() => undefined);
  await page.getByRole("button", { name: "Expand neighbours" }).click();
  await expect.poll(() => nodeCount(page)).toBeGreaterThanOrEqual(first);

  await page.getByRole("link", { name: /Ask/ }).click();
  const expected = truth("expected_queries.json");
  await page.getByRole("button", { name: "Run question 1" }).click();
  await expect(page.getByTestId("count")).toHaveText(String(expected.kidney.match.length));
  await expect(page.getByText("Demo rule only — not clinical guidance.")).toBeVisible();
  const evidence = page.getByTestId("evidence").first();
  await expect(evidence).toContainText("Earliest creatinine");
  await expect(evidence).toContainText("Increase");
  await shot(page, "04-ask-kidney");

  await evidence.getByRole("link", { name: "Show path in graph" }).click();
  await expect(page.getByRole("link", { name: "Back to query" })).toBeVisible();
  await expect.poll(() => nodeCount(page)).toBe(4);
  expect(await page.evaluate(() => (window as any).lifegraphCy.nodes(".path").length)).toBe(4);
  await shot(page, "05-graph-evidence-path");
  await page.getByRole("button", { name: "Expand neighbours" }).click();
  await expect.poll(() => nodeCount(page)).toBeGreaterThan(4);
  await page.getByRole("link", { name: "Back to query" }).click();
  await expect(page.getByTestId("count")).toHaveText("13");

  await page.getByLabel("Medication").selectOption("Losartan");
  await page.getByRole("button", { name: "Run question 2" }).click();
  await expect(page.getByTestId("count")).toHaveText(String(expected.medication.Losartan.length));
  await page.getByLabel("Condition").selectOption("CKD");
  await page.getByRole("button", { name: "Run question 3" }).click();
  await expect(page.getByTestId("evidence").first()).toContainText("Published research association");
  await shot(page, "06-ask-biology");

  await page.getByRole("button", { name: "Run question 1" }).click();
  await expect(page.getByTestId("count")).toHaveText("13");
  await page.getByRole("link", { name: /Ingest/ }).click();
  await page.getByRole("button", { name: "Load additional demonstration dataset" }).click();
  await waitForRun(page);
  await expect(page.getByTestId("count-patients")).toHaveText("210");
  await page.getByRole("link", { name: /Ask/ }).click();
  await expect(page.getByTestId("change")).toContainText("dataset changed");
  await page.getByRole("button", { name: "Run question 1" }).click();
  await expect(page.getByTestId("count")).toHaveText("14");
  await expect(page.getByTestId("change")).toContainText("Answer changed: 13 → 14");
  await shot(page, "07-ask-after-upload");

  await page.getByRole("link", { name: /Graph/ }).click();
  await page.getByRole("button", { name: "Show newly imported" }).click();
  await expect(page.getByText("arrived with the latest import")).toBeVisible();
  await page.waitForTimeout(600);
  await shot(page, "08-graph-new");

  await page.getByRole("link", { name: /Export/ }).click();
  await page.getByLabel("Base").selectOption("kidney");
  await page.getByRole("button", { name: "Preview export" }).click();
  await expect(page.getByTestId("clean")).toBeVisible();
  await expect(page.getByTestId("export-patients")).toHaveText("14");
  await shot(page, "09-export");
  for (const [button, check] of [["Download CSV", "PK"], ["Download JSON", "{"]] as const) {
    const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: button }).click()]);
    const body = fs.readFileSync((await file.path())!);
    expect(body.subarray(0, check.length).toString()).toBe(check);
    if (check === "{") expect(JSON.parse(body.toString()).tables.patients).toHaveLength(14);
  }

  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});
