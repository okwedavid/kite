import { expect, test } from '@playwright/test'

const signal = { id: 's1', title: 'River crossing closure', description: 'A public detour is posted.', location: 'Northbank', category: 'mobility', status: 'VERIFIED', precision: 'point', lat: 12.5, lon: 77.2, observed_at: '2026-01-05T08:00:00Z', retrieved_at: '2026-01-05T09:00:00Z', source: 'Public transport office' }
const brief = { id: 'b1', title: 'Crossing investigation', category: 'mobility', status: 'COMPLETED', area: 'Northbank', evidence: [{ title: 'Detour notice', source: 'Transport office' }], trace: [{ tool: 'signal lookup', status: 'ok', evidence_ids: ['e1'] }] }
const pageOf = (items: unknown[]) => ({ items, total: items.length, limit: 12, offset: 0 })

test('investigate a map observation and submit a community report on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.route('https://tile.openstreetmap.org/**', route => route.abort())
  let report: Record<string, unknown> | undefined
  await page.route('**/api/v1/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname.slice('/api/v1'.length)
    if (path === '/ready') return route.fulfill({ json: { status: 'ready' } })
    if (path === '/map') return route.fulfill({ json: { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [signal.lon, signal.lat] }, properties: { kind: 'signal', id: signal.id, title: signal.title, precision: signal.precision } }] } })
    if (path === '/signals') return route.fulfill({ json: pageOf([signal]) })
    if (path === '/signals/s1') return route.fulfill({ json: signal })
    if (path === '/investigations') {
      expect(request.postDataJSON()).toEqual({ signal_id: 's1' })
      return route.fulfill({ json: brief })
    }
    if (path === '/briefs/b1') return route.fulfill({ json: brief })
    if (path === '/reports' && request.method() === 'POST') {
      report = { ...request.postDataJSON(), id: 'r1', status: 'UNVERIFIED' }
      return route.fulfill({ status: 201, json: report })
    }
    return route.fulfill({ json: pageOf(path === '/reports' && report ? [report] : []) })
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Living Map.' })).toBeVisible()
  await page.getByRole('button', { name: /River crossing closure/ }).click()
  await expect(page.getByText('Public transport office')).toBeVisible()
  await page.getByRole('link', { name: 'Investigate', exact: true }).click()
  await expect(page.getByLabel('Signal ID')).toHaveValue('s1')
  await page.getByRole('button', { name: 'Generate brief' }).click()
  await expect(page.getByText('Detour notice')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Investigation trace' })).toBeVisible()
  await page.getByRole('link', { name: 'Community Pulse' }).click()
  await page.getByLabel('Description').fill('A detour sign was installed.')
  await page.getByLabel('Location', { exact: true }).fill('Northbank')
  await page.getByLabel('Observed at').fill('2026-01-05T10:30')
  await page.getByRole('button', { name: 'Submit report' }).click()
  await expect(page.getByText('A detour sign was installed.')).toBeVisible()
  await expect(page.getByText('UNVERIFIED', { exact: true }).first()).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
