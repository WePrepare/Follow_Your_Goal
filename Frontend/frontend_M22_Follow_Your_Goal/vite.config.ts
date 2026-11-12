import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

/**
 * M22 — Follow Your Goal, on its reserved port 5222 (PORTS.txt).
 *
 * `/v1/goals` is this module's backend on 8122. Starting a goal interview
 * also calls M06 (`/v1/interviews`, 8106), so that is proxied too; in the
 * shell both go through its own proxy by first path segment.
 */
const API_TARGET = process.env.VITE_API_BASE ?? "http://127.0.0.1:8122";
const M06_TARGET = process.env.VITE_M06_BASE ?? "http://127.0.0.1:8106";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  optimizeDeps: { exclude: ["@ai/core"] },
  server: {
    port: 5222,
    strictPort: true,
    proxy: {
      "/v1/interviews": { target: M06_TARGET, changeOrigin: true },
      "/v1": { target: API_TARGET, changeOrigin: true },
      "/health": { target: API_TARGET, changeOrigin: true },
    },
  },
  preview: { port: 5222, strictPort: true },
});
