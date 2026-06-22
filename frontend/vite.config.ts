import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In docker-compose the backend is reachable at host "backend"; allow an
// override so the same config also works when run outside containers.
// Read via globalThis so we don't need @types/node just for this one line.
const apiTarget =
  (globalThis as { process?: { env?: Record<string, string> } }).process?.env
    ?.VITE_API_PROXY_TARGET ?? "http://backend:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true, // listen on 0.0.0.0 so the container port is reachable
    port: 5173,
    // File events don't cross the Windows host -> Linux container bind mount
    // reliably, so HMR misses edits. Polling makes the watcher detect them.
    watch: { usePolling: true, interval: 300 },
    // Proxy API calls to the backend so the browser only ever talks to :5173.
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true },
    },
  },
});
