import { defineConfig } from '@playwright/test'

const smoke = process.env.DCO_TEST_MODE === 'smoke'
const origin = new URL((smoke ? process.env.DCO_SMOKE_ORIGIN : process.env.QA_BASE_URL) ?? '')
if (origin.href !== origin.origin + '/' || origin.username || origin.password
    || !(origin.protocol === 'http:' && origin.hostname === '127.0.0.1' && origin.port !== '8080'
      || smoke && origin.protocol === 'https:')) {
  throw new Error('Invalid Playwright origin')
}

export default defineConfig({
  testDir: '.',
  testMatch: smoke ? 'e2e-ops/service.spec.ts' : [
    'e2e/system.spec.ts', 'e2e-training/phase4.spec.ts', 'e2e/companion-actions.spec.ts',
  ],
  grepInvert: smoke ? undefined : /지연된 회차 응답 뒤에도|Nginx는 상태 점검을 제한하고/,
  outputDir: '/artifacts/test-results',
  reporter: [['json', { outputFile: '/artifacts/results.json' }], ['list']],
  workers: 1,
  retries: smoke ? 1 : 0,
  timeout: smoke ? 45_000 : 60_000,
  globalTimeout: smoke ? 115_000 : 720_000,
  use: {
    baseURL: origin.origin, browserName: 'chromium', headless: true, serviceWorkers: 'block',
    screenshot: smoke ? 'off' : 'only-on-failure', trace: smoke ? 'off' : 'retain-on-failure',
    ...(smoke ? { actionTimeout: 8_000, navigationTimeout: 12_000 } : {}),
  },
})
