import { resolve } from 'node:path'
import { defineConfig } from '@playwright/test'
import qa from './playwright.config'

const out = resolve(process.env.DCO_REPORT_DIR ?? 'test-results/post-recovery')

export default defineConfig({
  ...qa,
  testDir: './e2e-post',
  outputDir: resolve(out, 'test-results'),
  reporter: [['list'], ['json', { outputFile: resolve(out, 'results.json') }]],
  timeout: 150_000,
  use: {
    ...qa.use,
    actionTimeout: 10_000,
    navigationTimeout: 15_000,
    channel: process.env.PHASE41_BROWSER_CHANNEL || undefined,
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
})
