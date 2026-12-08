import { resolve } from 'node:path'
import { defineConfig } from '@playwright/test'
import qa from './playwright.config'

const out = process.env.DCO_REPORT_DIR ?? '/artifacts'

export default defineConfig({
  ...qa,
  testDir: '.',
  testMatch: ['e2e/*.spec.ts', 'e2e-training/*.spec.ts'],
  outputDir: resolve(out, 'test-results'),
  reporter: [['json', { outputFile: resolve(out, 'results.json') }], ['list']],
  globalTimeout: 720_000,
  use: { ...qa.use, screenshot: 'only-on-failure' },
})
