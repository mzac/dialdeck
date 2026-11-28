import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.DIALDECK_BACKEND ?? "http://localhost:8080";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: "../static", emptyOutDir: true },
  server: {
    proxy: {
      "/api": backend,
      "/ws-sip": { target: backend.replace(/^http/, "ws"), ws: true },
    },
  },
});
