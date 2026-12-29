import { expect, type BrowserContext, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

export const SHOTS = path.join(__dirname, ".tmp", "shots"); // test evidence only, not committed
export const DATA = path.join(__dirname, ".tmp", "data");
export const truth = (name: string) => JSON.parse(fs.readFileSync(path.join(DATA, "ground_truth", name), "utf8"));

/** Abort and record anything that is not loopback, and collect page errors. */
export async function guard(context: BrowserContext, page: Page) {
  const external: string[] = [];
  const errors: string[] = [];
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.hostname === "127.0.0.1") return route.continue();
    external.push(url.href);
    return route.abort("internetdisconnected");
  });
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error" && !m.text().includes("Failed to load resource")) errors.push(m.text()); });
  return { external, errors };
}

export async function shot(page: Page, name: string) {
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

export async function waitForRun(page: Page) {
  await expect(page.getByTestId("stage-SCORE")).toContainText("SUCCESS", { timeout: 90_000 });
  await expect(page.getByRole("button", { name: "Load sample dataset" })).toBeEnabled();
}

/** Click a node or edge on the Cytoscape canvas at its real rendered position. */
export async function clickElement(page: Page, id: string) {
  const at = await page.evaluate((elementId) => {
    const el = (window as any).lifegraphCy.getElementById(elementId);
    if (el.isNode()) return el.renderedPosition();
    const a = el.source().renderedPosition(), b = el.target().renderedPosition();
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  }, id);
  const box = (await page.locator(".canvas").boundingBox())!;
  await page.mouse.click(box.x + at.x, box.y + at.y);
}

export const nodeCount = (page: Page) => page.evaluate(() => ((window as any).lifegraphCy?.nodes().length ?? 0) as number);
