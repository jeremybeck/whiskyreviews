import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests/browser", workers: 1,
  use: { baseURL: "http://localhost:3192", viewport: { width: 390, height: 844 }, browserName: "chromium" },
  webServer: {
    command: "npm run dev -- --hostname 127.0.0.1 --port 3192",
    url: "http://localhost:3192/api/health", reuseExistingServer: false, timeout: 90000,
    env: { DRAMMERLY_E2E: "1", AUTH_SECRET: "offline-fixture-only-never-a-real-secret-123456789",
      AUTH_GOOGLE_ID: "fixture-client", AUTH_GOOGLE_SECRET: "fixture-not-used", AUTH_TRUST_HOST: "true", AUTH_URL: "http://localhost:3192" },
  },
});
