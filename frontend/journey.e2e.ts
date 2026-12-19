import { expect, test } from '@playwright/test'

const signal = { id: 's1', title: 'River crossing closure', description: 'A public detour is posted.', location: 'Northbank', category: 'mobility', status: 'VERIFIED', precision: 'point', lat: 12.5, lon: 77.2, observed_at: '2026-01-05T08:00:00Z', retrieved_at: '2026-01-05T09:00:00Z', source: 'Public transport office' }
const source = 'https://example.com/detours'
const brief = { id: 'b1', signal_id: 's1', title: 'Crossing investigation', summary: 'A detour has been reported.', category: 'mobility', status: 'COMPLETED', area: 'Northbank', evidence: [{ id: 'e1', title: 'Detour notice', source: 'Transport office' }, { id: 'e2', title: 'Related observation' }], trace: [{ tool: 'signal lookup', status: 'ok', evidence_ids: ['e1'] }] }
const pageOf = (items: unknown[]) => ({ items, total: items.length, limit: 12, offset: 0 })

test('ask cited questions, investigate a map observation, and submit a report on mobile', async ({ page }) => {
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
    if (path === '/chat') {
      const body = request.postDataJSON()
      expect(request.method()).toBe('POST')
      const answers: Record<string, [Record<string, string>, string]> = {
        'What happened at the crossing?': [{}, 'A closure was reported.'],
        'Where did it happen?': [{ signal_id: 's1' }, 'The crossing is in Northbank.'],
        'What evidence supports this brief?': [{ brief_id: 'b1' }, 'The detour notice supports the brief.'],
      }
      const [context, answer] = answers[body.question]
      expect(body).toEqual({ question: body.question, ...context })
      return route.fulfill({ json: { answer, citations: [{ label: signal.title, url: source, signal_id: signal.id }], suggestions: ['Where did it happen?'] } })
    }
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
  await page.getByRole('link', { name: 'Chat', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Chat.' })).toBeVisible()
  await page.getByLabel('Your question').fill('What happened at the crossing?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  const conversation = page.getByRole('log', { name: 'Conversation' })
  await expect(conversation.getByText('A closure was reported.')).toBeVisible()
  await expect(conversation.getByRole('link', { name: /Open source/ })).toHaveAttribute('href', source)
  await page.getByRole('button', { name: 'Where did it happen?' }).click()
  await expect(conversation.getByText('The crossing is in Northbank.')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await conversation.getByRole('link', { name: /View signal/ }).last().click()
  await expect(page.locator('.signal-detail').getByRole('heading', { name: signal.title })).toBeVisible()
  await page.getByRole('link', { name: 'Living Map', exact: true }).click()
  await page.getByRole('button', { name: /River crossing closure/ }).click()
  await expect(page.getByText('Public transport office')).toBeVisible()
  await page.getByRole('link', { name: 'Investigate', exact: true }).click()
  await expect(page.getByLabel('Signal ID')).toHaveValue('s1')
  await page.getByRole('button', { name: 'Generate brief' }).click()
  await expect(page.getByText(brief.summary)).toBeVisible()
  await expect(page.getByText('Detour notice')).toBeVisible()
  await expect(page.getByText('Related observation')).toBeHidden()
  await page.getByRole('button', { name: /View more evidence/ }).click()
  await expect(page.getByText('Related observation')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'signal lookup' })).toBeHidden()
  await page.getByText('Investigation trace', { exact: true }).click()
  await expect(page.getByRole('heading', { name: 'signal lookup' })).toBeVisible()
  await page.getByRole('button', { name: 'What evidence supports this brief?' }).click()
  await expect(page.getByRole('log').getByText('The detour notice supports the brief.')).toBeVisible()
  await page.getByRole('link', { name: 'Community Pulse' }).click()
  await page.getByLabel('Description').fill('A detour sign was installed.')
  await page.getByLabel('Location', { exact: true }).fill('Northbank')
  await page.getByLabel('Observed at').fill('2026-01-05T10:30')
  await page.getByRole('button', { name: 'Submit report' }).click()
  await expect(page.getByText('A detour sign was installed.')).toBeVisible()
  await expect(page.getByText('UNVERIFIED', { exact: true }).first()).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
