import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// En développement, /api est relayé vers l'API locale (comme le fait nginx dans le conteneur).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        rewrite: (chemin) => chemin.replace(/^\/api/, ""),
      },
    },
  },
});
