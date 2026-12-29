import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = { "/api": { target: `http://127.0.0.1:${process.env.LIFEGRAPH_API_PORT ?? 8000}`, changeOrigin: false } };

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy: api },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true, proxy: api },
  build: { chunkSizeWarningLimit: 900, assetsInlineLimit: 0 },
});
