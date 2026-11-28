import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.DIALDECK_BACKEND ?? "http://localhost:8080";

export default defineConfig({
  // Relative URLs: the server injects <base href> (BASE_PATH), so one build serves any sub-path.
  base: "./",
  define: { __APP_VERSION__: JSON.stringify(process.env.DIALDECK_VERSION || "dev") },
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../static",
    emptyOutDir: true,
    rolldownOptions: { output: { codeSplitting: { groups: [{ name: "sip", test: /node_modules[\\/]sip\.js/ }] } } },
  },
  server: {
    proxy: {
      "/api": backend,
      "/ws-sip": { target: backend.replace(/^http/, "ws"), ws: true },
    },
  },
});
