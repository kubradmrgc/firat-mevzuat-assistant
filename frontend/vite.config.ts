import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// İki sayfa üretilir: tam sayfa asistan (index.html) ve siteye gömülen pencere (widget.html).
// public/widget.js olduğu gibi kopyalanır; sitedeki tek satırlık <script> onu yükler.
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: {
    rollupOptions: { input: { main: "index.html", widget: "widget.html" } },
  },
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: { environment: "jsdom" },
});
