import { defineConfig, devices } from '@playwright/test'

const live = process.env.KITE_E2E_SUITE === 'live'
const port = live ? 4180 : 4178
const baseURL = `http://127.0.0.1:${port}`

export default defineConfig({
  testMatch: live ? 'live.e2e.ts' : 'journey.e2e.ts',
  outputDir: live ? 'test-results/live' : 'test-results/mocked',
  use: { ...devices['Desktop Chrome'], baseURL, channel: process.env.KITE_E2E_CHANNEL, contextOptions: { reducedMotion: 'reduce' }, trace: live ? 'off' : 'retain-on-failure' },
  webServer: { command: `npm run dev -- --host 127.0.0.1 --port ${port} --strictPort`, url: baseURL, reuseExistingServer: false, timeout: 90000 },
})
