import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e', workers: 1, timeout: 60000,
  use: { baseURL: process.env.CI_BROWSER_URL ?? 'http://127.0.0.1:5173', trace: 'retain-on-failure' },
})
