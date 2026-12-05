import { defineConfig } from '@playwright/test';

const outputDir = 'test-results';

export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  outputDir,
  timeout: 540_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [['list'], ['json', { outputFile: `${outputDir}/report.json` }]],
  use: {
    actionTimeout: 30_000,
    baseURL: process.env.SMILE_E2E_BASE_URL ?? 'http://localhost:3000',
    channel: process.env.SMILE_E2E_BROWSER_CHANNEL,
    viewport: { width: 1440, height: 1000 },
    locale: 'vi-VN',
    screenshot: 'only-on-failure',
  },
});
