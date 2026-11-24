import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const here = path.dirname(fileURLToPath(import.meta.url));

/** The dev proxy target. The port comes from the `port:` line of the repo's agent.yaml. */
function agentPort(): number {
  const file = path.resolve(here, "../../agent.yaml");
  const match = /^port:\s*(\d+)\s*(?:#.*)?$/m.exec(fs.readFileSync(file, "utf8"));
  if (!match) throw new Error(`vite.config.ts: no "port:" line in ${file}`);
  return Number(match[1]);
}

export default defineConfig(({ command }) => {
  // Only the dev server proxies. The Docker web stage has no agent.yaml, and a build needs no port.
  const proxy: Record<string, string> = {};
  if (command === "serve") {
    const target = `http://127.0.0.1:${agentPort()}`;
    proxy["/api"] = target;
    proxy["/healthz"] = target;
  }
  return {
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(here, "src") } },
  server: { proxy },
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"] },
  build: { chunkSizeWarningLimit: 4000, sourcemap: true },
  };
});
