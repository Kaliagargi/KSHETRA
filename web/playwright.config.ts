import { defineConfig, devices } from "@playwright/test";

// Runs against a started local stack with made-up weather. See docs/run-locally.md.
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 60_000,
  use: {
    ...devices["Pixel 7"],
    baseURL: process.env.E2E_URL ?? "http://localhost:3000",
    locale: "en-IN",
    timezoneId: "Asia/Kolkata",
  },
});
