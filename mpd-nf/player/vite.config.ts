import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { target: "es2026", cssTarget: "chrome111" },
  server: {
    proxy: {
      "^/(?:metadata|metrics|playlist(?:/refresh)?|stream)(?:\\?|$)":
        "http://127.0.0.1:8000",
    },
  },
});
