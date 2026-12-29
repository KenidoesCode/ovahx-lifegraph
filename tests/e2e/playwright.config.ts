import { defineConfig } from "@playwright/test";
import path from "node:path";

const root = path.resolve(__dirname, "../..");
const dataDir = path.join(__dirname, ".tmp", "data"); // never the developer's own data
const python = path.join(root, ".venv/bin/python");

export default defineConfig({
  testDir: __dirname,
  testMatch: process.env.CAPTURE ? "capture.shots.ts" : "*.spec.ts",
  workers: 1,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  use: {
    baseURL: "http://127.0.0.1:5199",
    viewport: { width: 1440, height: 900 },
    acceptDownloads: true,
    trace: "off",
    // Browser-level block: every non-loopback connection goes to a dead proxy and names do not resolve.
    proxy: { server: "http://127.0.0.1:9", bypass: "127.0.0.1" },
    launchOptions: {
      args: ["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"],
      ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
    },
  },
  webServer: {
    command: `cd "${root}/backend" && "${python}" -c "from scripts.generate_data import generate; generate()" && "${python}" -m scripts.reset && "${python}" -m scripts.demo`,
    url: "http://127.0.0.1:5199/api/health",
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      PYTHONPATH: path.join(root, "backend"),
      LIFEGRAPH_DATA_DIR: dataDir,
      LIFEGRAPH_REFERENCE_DIR: path.join(root, "data/reference"),
      LIFEGRAPH_API_PORT: "8799",
      LIFEGRAPH_WEB_PORT: "5199",
      NO_OPEN: "1",
    },
  },
});
