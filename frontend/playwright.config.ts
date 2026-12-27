import { defineConfig } from '@playwright/test';

// Starts the real server and worker on an empty test database, with every outside service off.
// See e2e/serve.sh. CHROMIUM_PATH can point at a browser that is already installed.
export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  timeout: 90_000,
  use: {
    baseURL: 'http://localhost:8077', viewport: { width: 390, height: 800 }, locale: 'en-IN', serviceWorkers: 'allow',
    launchOptions: { executablePath: process.env.CHROMIUM_PATH || undefined, args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] },
    screenshot: 'only-on-failure',
  },
  webServer: { command: 'bash e2e/serve.sh', url: 'http://localhost:8077/api/health', timeout: 60_000, stdout: 'pipe' },
});
