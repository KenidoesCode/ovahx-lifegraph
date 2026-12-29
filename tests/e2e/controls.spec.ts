// Every remaining control, plus the error, empty and small-screen states.
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { clickElement, DATA, guard, nodeCount, shot, waitForRun } from "./helpers";

/** The later tests need the sample data; load it through the API so each test can run alone. */
async function ensureSample(page: Page) {
  const started = await (await page.request.post("/api/ingest/sample", { data: { dataset: "sample" } })).json();
  await expect.poll(async () => (await (await page.request.get(`/api/ingest/runs/${started.run_id}`)).json()).status).toBe("SUCCESS");
}

test("ingest: uploads, errors, review queue, preview, history, clear", async ({ page, context }) => {
  const { external, errors } = await guard(context, page);
  await page.goto("/ingest");
  const clear = page.getByRole("button", { name: "Clear data" });
  if (await clear.isEnabled()) {
    await clear.click();
    await page.getByRole("dialog").getByRole("button", { name: "Clear data" }).click();
    await expect(page.getByText("No data yet.")).toBeVisible();
  }
  await expect(page.getByRole("button", { name: "Load additional demonstration dataset" })).toBeDisabled();

  const picker = page.getByLabel("Choose files to upload");
  await picker.setInputFiles({ name: "scan.pdf", mimeType: "application/pdf", buffer: Buffer.from("x") });
  await expect(page.getByRole("alert")).toContainText("Unsupported format");
  await picker.setInputFiles({ name: "bundle.json", mimeType: "application/json", buffer: Buffer.from("{broken") });
  await expect(page.getByRole("alert")).toContainText("Malformed JSON");
  await shot(page, "10-ingest-error");

  const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.getByRole("button", { name: "Browse files" }).click()]);
  await chooser.setFiles(["ehr_bundle_a.json", "lab_north.csv"].map((f) => path.join(DATA, "generated", f)));
  await waitForRun(page);

  // Drag and drop the remaining sources.
  for (const f of ["ehr_bundle_b.json", "lab_city.csv", "lab_metro.csv", "clinical_notes.txt"]) {
    const content = fs.readFileSync(path.join(DATA, "generated", f), "utf8");
    const transfer = await page.evaluateHandle(([name, text]) => {
      const dt = new DataTransfer();
      dt.items.add(new File([text], name, { type: name.endsWith("csv") ? "text/csv" : name.endsWith("json") ? "application/json" : "text/plain" }));
      return dt;
    }, [f, content]);
    await page.locator(".drop").dispatchEvent("drop", { dataTransfer: transfer });
    await expect(page.getByLabel("Processing log")).toContainText(f);
    await waitForRun(page);
  }

  await page.getByRole("button", { name: "Next note" }).click();
  await expect(page.getByText(/^2 \/ \d+$/)).toBeVisible();
  await page.getByRole("button", { name: "Previous note" }).click();
  await expect(page.getByText(/^1 \/ \d+$/)).toBeVisible();

  const queue = page.getByRole("region", { name: "Match review queue" });
  const pending = async () => Number((await page.getByTestId("pending-count").innerText()).split(" ")[0]);
  const before = await pending();
  expect(before).toBeGreaterThan(1);
  await queue.getByRole("button", { name: "Link records" }).first().click();
  await expect.poll(pending).toBeLessThan(before);
  const mid = await pending();
  await queue.getByRole("button", { name: "Keep separate" }).first().click();
  await expect.poll(pending).toBeLessThan(mid);
  await queue.scrollIntoViewIfNeeded();
  await shot(page, "11-ingest-review");

  await page.getByRole("button", { name: "View run 1", exact: true }).click();
  await expect(page.getByText("Run 1 · upload")).toBeVisible();
  await page.getByText("Scoring method").click();
  await expect(page.getByText("unweighted mean")).toBeVisible();
  await page.getByRole("link", { name: "Explore graph" }).click();
  await expect(page).toHaveURL(/graph/);

  await page.getByRole("link", { name: /Ingest/ }).click();
  await clear.click();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("count-patients")).toBeVisible();
  await page.getByRole("button", { name: "Load sample dataset" }).click(); // already imported files are recognised
  await waitForRun(page);
  expect(external).toEqual([]);
  expect(errors.filter((e) => !e.includes("422"))).toEqual([]);
});

test("graph: every toolbar and panel control", async ({ page, context }) => {
  const { errors } = await guard(context, page);
  await ensureSample(page);
  await page.goto("/graph");
  await page.getByRole("button", { name: "Type 2 diabetes cohort" }).click();
  await expect.poll(() => nodeCount(page)).toBe(13);
  await expect(page.getByText("more neighbours not shown")).toBeVisible();
  await page.getByRole("button", { name: "Reset view" }).click();
  await expect.poll(() => nodeCount(page)).toBe(0);
  await page.getByRole("button", { name: "Gene: INS" }).click();
  await expect.poll(() => nodeCount(page)).toBeGreaterThan(3);
  await page.getByRole("button", { name: "Reset view" }).click();
  await page.getByRole("button", { name: "First patient" }).click();
  await expect.poll(() => nodeCount(page)).toBeGreaterThan(1);
  await page.getByLabel("Start from a condition").selectOption("condition:CKD");
  await expect.poll(() => nodeCount(page)).toBeGreaterThan(10);
  await shot(page, "12-graph-cohort");

  await page.getByRole("button", { name: "Relationship labels" }).click();
  await expect.poll(() => page.evaluate(() => (window as any).lifegraphCy.edges(".labelled").length)).toBeGreaterThan(5);
  await page.getByRole("button", { name: "Relationship labels" }).click();
  await page.getByRole("button", { name: "Fit to screen" }).click();

  const zoom = () => page.evaluate(() => (window as any).lifegraphCy.zoom() as number);
  const z = await zoom();
  const box = (await page.locator(".canvas").boundingBox())!;
  await page.mouse.move(box.x + 30, box.y + 30);
  await page.mouse.wheel(0, -300);
  await expect.poll(zoom).toBeGreaterThan(z);
  const pan = () => page.evaluate(() => (window as any).lifegraphCy.pan().x as number);
  const x = await pan();
  await page.mouse.down();
  await page.mouse.move(box.x + 130, box.y + 30, { steps: 5 });
  await page.mouse.up();
  expect(await pan()).not.toBe(x);
  await page.getByRole("button", { name: "Fit to screen" }).click();

  for (const type of ["Patient", "Condition", "Lab result", "Medication", "Gene", "Protein", "Pathway"]) {
    const check = page.getByRole("checkbox", { name: type });
    await check.uncheck();
    await check.check();
  }
  await page.getByRole("checkbox", { name: "Patient" }).uncheck();
  expect(await page.evaluate(() => (window as any).lifegraphCy.nodes('[type="patient"]').filter(".hidden").length)).toBeGreaterThan(0);
  await page.getByRole("checkbox", { name: "Patient" }).check();

  const edgeId = await page.evaluate(() => (window as any).lifegraphCy.edges('[type="HAS_CONDITION"]')[0].id());
  await clickElement(page, edgeId);
  await expect(page.getByRole("complementary", { name: "Details" })).toContainText("Has condition");

  await page.getByLabel("Limit search to a node type").selectOption("gene");
  await page.getByLabel("Search the graph").fill("TGFB1");
  await page.getByLabel("Search the graph").press("Enter");
  await expect(page.getByRole("complementary", { name: "Details" })).toContainText("gene:TGFB1");
  await clickElement(page, "gene:TGFB1");
  await expect(page.getByRole("complementary", { name: "Details" })).toContainText("ILLUSTRATIVE").catch(async () => expect(page.getByRole("complementary", { name: "Details" })).toContainText("VERIFIED"));
  await shot(page, "13-graph-gene");

  const full = await nodeCount(page);
  await page.getByRole("button", { name: "Collapse neighbours" }).click();
  await expect.poll(() => nodeCount(page)).toBeLessThan(full);
  await page.getByRole("complementary", { name: "Details" }).locator(".related button").first().click();
  await expect(page.getByRole("complementary", { name: "Details" })).not.toContainText("gene:TGFB1");
  await page.getByLabel("Search the graph").fill("zzzz");
  await expect(page.getByText("No matches")).toBeVisible();
  await page.getByLabel("Search the graph").press("Escape");
  expect(errors).toEqual([]);
});

test("ask and export: typed questions, paging, blocked export, small screen", async ({ page, context }) => {
  const { errors } = await guard(context, page);
  await ensureSample(page);
  await page.goto("/ask");
  await shot(page, "14-ask-empty");
  const box = page.getByLabel("Type a supported question");
  await box.fill("What should this patient be prescribed?");
  await page.getByRole("button", { name: "Interpret and run" }).click();
  await expect(page.getByRole("alert")).toContainText("I couldn't map that question");
  await shot(page, "15-ask-unsupported");
  await box.fill("Which patients with hypertension are on amlodipine?");
  await box.press("Enter");
  await expect(page.getByTestId("evidence").first()).toContainText("Amlodipine");
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.getByText(/page 2 \//)).toBeVisible();
  await page.getByRole("button", { name: "Previous page" }).click();
  await page.getByText(/Not counted \(/).click();
  await box.fill("Which genes are associated with hypertension?");
  await box.press("Enter");
  await page.getByRole("link", { name: "Show path" }).first().click();
  await expect(page).toHaveURL(/graph/);

  await page.getByRole("link", { name: /Export/ }).click();
  await shot(page, "16-export-empty");
  await page.getByLabel("Condition").selectOption("T2DM");
  await page.getByLabel("Medication").selectOption("Metformin");
  await page.getByLabel("Age band").selectOption("60–69");
  await page.getByRole("button", { name: "Preview export" }).click();
  await expect(page.getByTestId("clean")).toBeVisible();
  await page.getByLabel("Condition").selectOption("");
  await page.getByLabel("Medication").selectOption("");
  await page.getByLabel("Age band").selectOption("");
  await page.getByLabel("Include redacted notes").check();
  await page.getByRole("button", { name: "Preview export" }).click();
  await expect(page.getByTestId("blocked")).toBeVisible();
  await expect(page.getByRole("button", { name: "Download CSV" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Download JSON" })).toBeDisabled();
  await shot(page, "17-export-blocked");
  await page.getByRole("button", { name: "Exclude flagged records and rescan" }).click();
  await expect(page.getByTestId("clean")).toBeVisible();
  await page.getByRole("button", { name: "Restore them" }).click();
  await page.getByRole("button", { name: "Preview export" }).click();
  const [dictionary] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download data dictionary" }).click()]);
  expect(fs.readFileSync((await dictionary.path())!, "utf8")).toContain("transformation");

  await page.setViewportSize({ width: 1280, height: 800 });
  for (const route of ["ingest", "graph", "ask", "export"]) {
    await page.goto(`/${route}`);
    if (route === "ingest") await expect(page.getByTestId("count-patients")).toBeVisible();
    if (route === "graph") await page.getByRole("button", { name: "Type 2 diabetes cohort" }).click();
    if (route === "ask") await page.getByRole("button", { name: "Run question 1" }).click();
    if (route === "export") await page.getByRole("button", { name: "Preview export" }).click();
    await page.waitForTimeout(700);
    expect(await page.evaluate(() => document.querySelector(".main")!.scrollWidth - document.querySelector(".main")!.clientWidth)).toBeLessThanOrEqual(1);
    await shot(page, `1280-${route}`);
  }
  await page.setViewportSize({ width: 800, height: 700 });
  await page.goto("/ingest");
  await shot(page, "800-ingest");

  // Server unreachable: an explicit error, not a silent or successful state.
  await context.route("**/api/**", (r) => r.abort());
  await page.goto("/ask");
  await expect(page.getByRole("alert")).toContainText("Cannot reach the local LifeGraph server");
  expect(errors.filter((e) => !e.includes("422") && !e.includes("ERR_FAILED"))).toEqual([]);
});
