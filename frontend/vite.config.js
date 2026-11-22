import { defineConfig } from "vite";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  worker: { format: "es", rollupOptions: { output: { entryFileNames: "demo-worker.js" } } },
  plugins: [tailwindcss()],
});
