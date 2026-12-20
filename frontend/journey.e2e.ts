import { expect, test } from '@playwright/test'

const signal = { id: 's1', title: 'River crossing closure', description: 'A public detour is posted.', location: 'Northbank', category: 'mobility', status: 'VERIFIED', precision: 'point', lat: 12.5, lon: 77.2, observed_at: '2026-01-05T08:00:00Z', retrieved_at: '2026-01-05T09:00:00Z', source: 'Public transport office' }
const source = 'https://example.com/detours'
const brief = { id: 'b1', signal_id: 's1', title: 'Crossing investigation', summary: 'A detour has been reported.', category: 'mobility', status: 'COMPLETED', area: 'Northbank', evidence: [{ id: 'e1', title: 'Detour notice', source: 'Transport office' }, { id: 'e2', title: 'Related observation' }], trace: [{ tool: 'signal lookup', status: 'ok', evidence_ids: ['e1'] }] }
const pageOf = (items: unknown[]) => ({ items, total: items.length, limit: 12, offset: 0 })

test('ask cited questions, investigate a map observation, and submit a report on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.route('https://tile.openstreetmap.org/**', route => route.abort())
  let report: Record<string, unknown> | undefined
  const history = new Map<string, unknown>()
  let bearer: string | undefined
  let interruptedId: string | undefined
  await page.route('**/api/v1/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname.slice('/api/v1'.length)
    if (path === '/ready') return route.fulfill({ json: { status: 'ready' } })
    if (path === '/map') return route.fulfill({ json: { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [signal.lon, signal.lat] }, properties: { kind: 'signal', id: signal.id, title: signal.title, precision: signal.precision } }] } })
    if (path === '/signals') return route.fulfill({ json: pageOf([signal]) })
    if (path === '/signals/s1') return route.fulfill({ json: signal })
    if (path === '/conversation' || path === '/chat/stream') {
      const shared = path === '/conversation'
      if (shared) {
        const authorization = request.headers().authorization
        expect(authorization).toMatch(/^Bearer [0-9a-f]{64}$/)
        bearer ??= authorization
        expect(authorization).toBe(bearer)
        if (request.method() === 'GET') return route.fulfill({ json: { messages: [...history.values()] } })
      }
      const body = request.postDataJSON()
      expect(request.method()).toBe('POST')
      const answers: Record<string, [Record<string, string>, string]> = {
        'What happened at the crossing?': [{}, 'A closure was reported.'],
        'Where did it happen?': [{ signal_id: 's1' }, 'The crossing is in Northbank.'],
        'What does this signal report?': [{ signal_id: 's1' }, 'A detour is posted.'],
        'What evidence supports this brief?': [{ brief_id: 'b1' }, 'The detour notice supports the brief.'],
      }
      const [context, answer] = answers[body.question]
      expect(body).toEqual({ question: body.question, ...context, ...(shared ? { id: expect.any(String) } : {}) })
      const reply = { answer, citations: [{ label: signal.title, url: source, signal_id: signal.id }], suggestions: ['Where did it happen?'] }
      const message = shared ? { id: body.id, question: body.question, context, created_at: signal.observed_at, reply } : reply
      if (shared) history.set(body.id, message)
      if (body.question === 'What happened at the crossing?') {
        if (!interruptedId) {
          interruptedId = body.id
          return route.fulfill({ contentType: 'application/x-ndjson', body: '{"type":"error","message":"The answer was interrupted."}\n' })
        }
        expect(body.id).toBe(interruptedId)
      }
      return route.fulfill({ contentType: 'application/x-ndjson', body: [{ type: 'delta', text: answer }, { type: 'complete', message }].map(event => JSON.stringify(event)).join('\n') })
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
  const launcher = page.getByRole('button', { name: 'Open assistant' })
  await launcher.click()
  const assistant = page.getByRole('region', { name: 'KITE assistant' })
  const composer = assistant.getByLabel('Your question')
  await expect(composer).toBeFocused()
  const singleLineHeight = await composer.evaluate(node => node.clientHeight)
  await composer.fill('What happened at the crossing?')
  await composer.press('Shift+Enter')
  await expect(composer).toHaveValue('What happened at the crossing?\n')
  await expect.poll(() => composer.evaluate(node => node.clientHeight)).toBeGreaterThan(singleLineHeight)
  await expect(assistant.getByRole('button', { name: 'Ask', exact: true })).toBeEnabled()
  await composer.press('Enter')
  await expect(assistant.getByRole('alert')).toHaveText('The answer was interrupted.')
  await expect.poll(() => composer.evaluate(node => node.clientHeight)).toBe(singleLineHeight)
  await composer.press('Escape')
  await expect(launcher).toBeFocused()
  await launcher.click()
  await assistant.getByRole('button', { name: 'Retry question' }).click()
  await expect(assistant.getByText('A closure was reported.')).toBeVisible()
  await expect(assistant.getByText('What happened at the crossing?', { exact: true })).toHaveCount(1)
  await assistant.getByRole('link', { name: 'Open full chat' }).click()
  await expect(page.getByRole('heading', { name: 'Chat.' })).toBeVisible()
  await expect(launcher).toBeHidden()
  await expect(assistant).toBeHidden()
  const workspace = page.getByRole('region', { name: 'Chat workspace' })
  await expect(workspace.getByRole('heading', { name: 'Ask KITE' })).toHaveCount(0)
  const conversation = workspace.getByRole('log', { name: 'Conversation' })
  await expect(conversation.getByText('A closure was reported.')).toBeVisible()
  const rendered = conversation.locator('.message-renderer').first()
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme })
    await expect(workspace).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
    await expect(rendered).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
    await expect(rendered).toHaveCSS('color-scheme', 'dark')
  }
  const workspaceInput = workspace.getByLabel('Your question')
  const viewport = page.viewportSize()!
  await page.setViewportSize({ width: viewport.width, height: 560 })
  await expect(workspaceInput).toBeInViewport({ ratio: 1 })
  await workspaceInput.fill('Draft first line\nDraft second line\nDraft third line')
  await expect(workspaceInput).toBeInViewport({ ratio: 1 })
  await expect(workspaceInput).toHaveCSS('border-top-width', '0px')
  await workspaceInput.fill('')
  await page.setViewportSize(viewport)
  await expect(conversation).toHaveCSS('scrollbar-width', 'none')
  await expect(conversation.getByRole('link', { name: /Open source/ })).toHaveAttribute('href', source)
  await page.getByRole('button', { name: 'Where did it happen?' }).click()
  await expect(conversation.getByText('The crossing is in Northbank.')).toBeVisible()
  await page.reload()
  await expect(conversation.getByText('The crossing is in Northbank.')).toBeVisible()
  await expect(conversation.getByText('What happened at the crossing?', { exact: true })).toHaveCount(1)
  expect(await page.evaluate(() => Object.entries(localStorage))).toEqual([['kite.conversation.token', bearer?.slice(7)]])
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await conversation.getByRole('link', { name: /View signal/ }).last().click()
  await expect(page.locator('.signal-detail').getByRole('heading', { name: signal.title })).toBeVisible()
  await launcher.click()
  await expect(assistant.getByText('The crossing is in Northbank.')).toBeVisible()
  await assistant.getByRole('button', { name: 'Close assistant' }).click()
  await page.getByRole('link', { name: 'Ask about this signal' }).click()
  await page.getByLabel('Your question').fill('What does this signal report?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(conversation.getByText('A detour is posted.')).toBeVisible()
  await expect(conversation.getByText('The crossing is in Northbank.')).toBeVisible()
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

test('keeps the assistant scroll position while reading older replies on desktop', async ({ page }) => {
  const reply = { answer: 'The earlier answer.', citations: [], suggestions: [] }
  const messages = Array.from({ length: 20 }, (_, index) => ({ id: `turn-${index}`, question: `Earlier question ${index}`, created_at: signal.observed_at, reply }))
  let releaseAnswer!: () => void
  const pendingAnswer = new Promise<void>(resolve => { releaseAnswer = resolve })
  await page.route('**/api/v1/**', async route => {
    const request = route.request()
    if (new URL(request.url()).pathname.endsWith('/conversation')) {
      if (request.method() === 'GET') return route.fulfill({ json: { messages } })
      const turn = request.postDataJSON()
      const answer = 'A new response arrived.'
      const message = { ...turn, created_at: signal.observed_at, reply: { ...reply, answer } }
      await pendingAnswer
      return route.fulfill({ contentType: 'application/x-ndjson', body: JSON.stringify({ type: 'complete', message }) })
    }
    return route.fulfill({ json: pageOf([]) })
  })
  await page.goto('/#community')
  const launcher = page.getByRole('button', { name: 'Open assistant' })
  await launcher.click()
  const assistant = page.getByRole('region', { name: 'KITE assistant' })
  const log = assistant.getByRole('log')
  await expect(log.getByText('Earlier question 19')).toBeAttached()
  await expect.poll(() => log.evaluate(node => node.scrollHeight - node.clientHeight - node.scrollTop)).toBeLessThanOrEqual(1)
  expect(await log.evaluate(node => getComputedStyle(node).scrollbarWidth)).toBe('none')
  await log.evaluate(node => { node.scrollTop = 40; node.dispatchEvent(new Event('scroll')) })
  await assistant.getByRole('button', { name: 'Close assistant' }).click()
  await launcher.click()
  await expect.poll(() => log.evaluate(node => node.scrollTop)).toBe(40)
  const composer = assistant.getByLabel('Your question')
  await composer.fill('A new question')
  await composer.press('Enter')
  try {
    const sparkle = log.locator('.chat-sparkle path')
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await expect(sparkle).toHaveCSS('animation-name', 'none')
    await page.emulateMedia({ reducedMotion: 'no-preference' })
    await expect(sparkle).toHaveCSS('animation-name', 'chat-sparkle-morph')
  } finally {
    releaseAnswer()
  }
  await expect(log.getByText('A new response arrived.')).toBeAttached()
  await expect(log.locator('.chat-sparkle')).toHaveCount(0)
  expect(await log.evaluate(node => node.scrollTop)).toBe(40)
})
