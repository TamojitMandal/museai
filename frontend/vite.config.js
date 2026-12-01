import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/auth": "http://127.0.0.1:8000",
      "/songs": "http://127.0.0.1:8000",
      "/recommendations": "http://127.0.0.1:8000",
      "/mood": "http://127.0.0.1:8000",
      "/feedback": "http://127.0.0.1:8000",
      "/playback": "http://127.0.0.1:8000",
      "/playlists": "http://127.0.0.1:8000",
      "/groups": "http://127.0.0.1:8000",
      "/discovery": "http://127.0.0.1:8000",
      "/wrapped": "http://127.0.0.1:8000",
      "/profile": "http://127.0.0.1:8000",
      "/analytics": "http://127.0.0.1:8000",
      "/experiments": "http://127.0.0.1:8000",
    },
  },
});
