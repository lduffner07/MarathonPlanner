import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 60000,
  expect: { timeout: 6000 },
  use: {
    baseURL: "http://127.0.0.1:5188",
    timezoneId: "America/New_York",
    viewport: { width: 1440, height: 980 },
  },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 5188 --strictPort",
    env: { VITE_API_BASE_URL: "/api/v1", API_PROXY: "http://127.0.0.1:8198" },
    url: "http://127.0.0.1:5188",
  },
});
