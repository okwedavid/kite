import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, apiStream, dateLabel, queryString, safeLink } from './api'
import { Chat } from './chat'
import { ConversationProvider } from './conversation'
import { Briefs, ChatWorkspace, Community, Simulations, Stream } from './screens'
import LivingMap, { fromSignals, toFeatureCollection } from './map'

vi.mock('maplibre-gl', () => ({ default: { Map: class { constructor() { throw new Error('No WebGL in test') } } } }))
vi.mock('./visual', () => ({ default: () => null }))

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); vi.unstubAllEnvs() })
const page = (items: unknown[]) => ({ items, total: items.length, limit: 12, offset: 0 })
const observation = { id: 's-1', title: 'Bridge closure', location: 'Northbank', category: 'mobility', description: 'Detour posted.', status: 'VERIFIED', lat: 13, lon: 81, observed_at: '2026-02-15T10:00:00Z', retrieved_at: '2026-02-15T10:31:00Z', source: 'Road office', source_url: 'https://example.com/roads' }
function mockApi(respond: (url: string, options?: RequestInit) => Response) {
  const fetcher = vi.fn(async (url: string, options?: RequestInit) => respond(url, options))
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}
const json = (data: unknown, status = 200) => Response.json(data, { status })
const events = (...data: unknown[]) => new Response(data.map(event => JSON.stringify(event)).join('\n'), { headers: { 'Content-Type': 'application/x-ndjson' } })
const completion = (options: RequestInit | undefined, reply: unknown) => {
  const { id, question, ...context } = JSON.parse(String(options?.body))
  return events({ type: 'delta', text: 'Preparing an answer…' }, { type: 'complete', message: id ? { id, question, context, created_at: '2026-02-15T10:00:00Z', reply } : reply })
}
const workspace = () => <ConversationProvider><ChatWorkspace /></ConversationProvider>
const change = (name: RegExp | string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } })

describe('API helpers', () => {
  it('encodes filters and keeps zero-valued pagination', () => {
    expect(queryString({ q: 'North & west', category: '', offset: 0 })).toBe('?q=North+%26+west&offset=0')
  })
  it('restricts provenance links and reports service errors', async () => {
    expect(safeLink('javascript:alert(1)')).toBeUndefined()
    mockApi(() => json({ detail: 'Database is not ready' }, 503))
    await expect(api('/ready')).rejects.toThrow('Database is not ready')
  })
  it('uses the configured HTTPS API without forwarding credentials to redirects', async () => {
    const fetcher = mockApi(() => json({ messages: [] }))
    const options = { headers: { Authorization: 'Bearer test' } }
    vi.stubEnv('VITE_API_ORIGIN', 'http://api.example.org')
    await expect(api('/conversation', options)).rejects.toThrow(/HTTPS origin/)
    expect(fetcher).not.toHaveBeenCalled()
    vi.stubEnv('VITE_API_ORIGIN', 'https://api.example.org/')
    await api('/conversation', options)
    expect(fetcher).toHaveBeenCalledWith('https://api.example.org/api/v1/conversation', expect.objectContaining({ redirect: 'error', cache: 'no-store', credentials: 'omit' }))
  })
  it('decodes NDJSON split across network reads, including multibyte text and an unterminated final line', async () => {
    const encoder = new TextEncoder()
    const first = encoder.encode('{"type":"delta","text":"é"}\n')
    const split = first.indexOf(0xc3) + 1
    mockApi(() => new Response(new ReadableStream({ start(controller) {
      controller.enqueue(first.slice(0, split))
      controller.enqueue(first.slice(split))
      controller.enqueue(encoder.encode('{"type":"complete","message":{"ok":true}}'))
      controller.close()
    } })))
    const delta = vi.fn()
    await expect(apiStream('/conversation', {}, delta)).resolves.toEqual({ ok: true })
    expect(delta).toHaveBeenCalledExactlyOnceWith('é')
  })
  it('rejects non-GeoJSON responses and builds fallback points in longitude/latitude order', () => {
    expect(toFeatureCollection({ items: [] })).toBeUndefined()
    expect(fromSignals([observation, { ...observation, id: 'invalid', lat: 99 }]).features).toEqual([{ type: 'Feature', geometry: { type: 'Point', coordinates: [81, 13] }, properties: { kind: 'signal', id: 's-1', title: 'Bridge closure', precision: undefined } }])
  })
})

describe('KITE workflows', () => {
  it('falls back to geographic signals and opens map selection without WebGL', async () => {
    mockApi(url => url.endsWith('/map') ? json({}, 503) : url.includes('/signals?') ? json(page([observation])) : url.endsWith('/s-1') ? json(observation) : json(page([])))
    render(<LivingMap />)
    fireEvent.click(await screen.findByRole('button', { name: /Bridge closure/ }))
    expect(await screen.findByText('Road office')).toHaveAttribute('href', observation.source_url)
    expect(screen.getByText(/Showing geolocated signals/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Investigate' })).toHaveAttribute('href', '#briefs?signal=s-1')
  })
  it('opens a linked facility and displays source, retrieval time and synthetic status', async () => {
    const properties = { kind: 'facility', id: 'f-1', title: 'Training depot', demo: true, source: 'Infrastructure registry', source_url: 'https://example.com/facilities', retrieved_at: observation.retrieved_at }
    mockApi(url => url.endsWith('/map') ? json({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [81, 13] }, properties }] }) : json(page([])))
    render(<LivingMap featureId="f-1" />)
    expect(await screen.findByRole('link', { name: properties.source })).toHaveAttribute('href', properties.source_url)
    expect(screen.getByText(dateLabel(properties.retrieved_at))).toBeVisible()
    expect(screen.getByRole('button', { name: /Training depot.*Synthetic/ })).toHaveAttribute('aria-pressed', 'true')
  })
  it('applies signal filters and opens source provenance', async () => {
    const fetcher = mockApi(url => url.endsWith('/s-1') ? json(observation) : json(page([observation])))
    render(<Stream />)
    change('Keyword', 'bridge & road'); change('Category', 'mobility')
    fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))
    expect(fetcher).toHaveBeenCalledWith('/api/v1/signals?q=bridge+%26+road&category=mobility&limit=5&offset=0', expect.anything())
    fireEvent.click(await screen.findByRole('button', { name: /Bridge closure/ }))
    expect(await screen.findByText('Road office')).toHaveAttribute('href', observation.source_url)
    expect(screen.getByText('VERIFIED')).toBeInTheDocument()
  })
  it('starts with five signals, appends a bounded page without duplicates and resets on filtering', async () => {
    const records = Array.from({ length: 8 }, (_, index) => ({ ...observation, title: `Report ${index + 1}`, id: `s-${index + 1}` }))
    const fetcher = mockApi(url => {
      const params = new URL(url, 'https://frontend.example').searchParams
      const offset = Number(params.get('offset'))
      return json({ items: params.has('q') ? [records[0]] : offset ? records.slice(4) : records.slice(0, 5), total: params.has('q') ? 1 : 9, limit: 5, offset })
    })
    render(<Stream />)
    expect(await screen.findAllByRole('button', { name: /^Report \d/ })).toHaveLength(5)
    fireEvent.click(screen.getByRole('button', { name: 'View more' }))
    await screen.findByText('All matching signals shown.')
    expect(screen.getAllByRole('button', { name: /^Report \d/ })).toHaveLength(8)
    expect(fetcher).toHaveBeenCalledWith('/api/v1/signals?limit=5&offset=5', expect.anything())
    change('Keyword', 'test'); fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }))
    await waitFor(() => expect(screen.getAllByRole('button', { name: /^Report \d/ })).toHaveLength(1))
  })
  it('shows real evaluation results and empty analytical lists', async () => {
    mockApi(url => url.endsWith('/evaluation') ? json({ model: 'Regional classifier', accuracy: 0.87 }) : url.endsWith('/conversation') ? json({ messages: [] }) : json(page([])))
    render(workspace())
    screen.getByText('Explore raw analytics').closest('details')!.open = true
    expect(await screen.findByText('Regional classifier')).toBeInTheDocument()
    expect(await screen.findByText(/Cluster coverage is unknown/)).toBeVisible()
    expect(screen.getByText('No findings available.')).toBeVisible()
  })
  it('distinguishes insufficient anomaly history from no findings', async () => {
    mockApi(url => url.endsWith('/conversation') ? json({ messages: [] }) : url.endsWith('/anomalies') ? Response.json(page([]), { headers: { 'X-KITE-Analysis-Status': 'insufficient_data' } }) : json(page([])))
    render(workspace())
    screen.getByText('Explore raw analytics').closest('details')!.open = true
    expect(await screen.findByText(/Not enough comparable historical observations/)).toBeVisible()
  })
  it('explains an anomaly using its observed count and historical context', async () => {
    mockApi(url => url.endsWith('/conversation') ? json({ messages: [] }) : url.endsWith('/anomalies') ? json(page([{ id: 'a1', category: 'services', location: 'Port Harcourt', count: 9, historical_mean: 2.4, historical_windows: 21, score: -0.11, window_start: '2026-01-01T08:00:00Z', demo: true }])) : json(page([])))
    render(workspace())
    screen.getByText('Explore raw analytics').closest('details')!.open = true
    expect(await screen.findByText('Port Harcourt')).toBeVisible()
    expect(screen.getByText('2.4')).toBeVisible()
    expect(screen.getByText('-0.11')).toBeVisible()
    expect(screen.getByText(/model statistic, not a probability/)).toBeVisible()
  })
  it('answers questions with citations, carries vague followups, and leaves new topics unanchored', async () => {
    const answer = { answer: 'The road office reported a closure.', citations: [{ label: 'Road office', url: observation.source_url, signal_id: observation.id }, { label: 'Unsafe source', url: 'javascript:alert(1)' }], suggestions: ['What sources are available?'] }
    const fetcher = mockApi((_, options) => options?.method === 'POST' ? completion(options, answer) : json({ messages: [] }))
    render(workspace())
    change('Your question', '  Is the bridge closed?  ')
    const input = screen.getByLabelText('Your question')
    const ask = screen.getByRole('button', { name: /^Ask$/ })
    await waitFor(() => expect(ask).toBeEnabled())
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })
    fireEvent.keyDown(input, { key: 'Enter', isComposing: true })
    expect(fetcher.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(0)
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(screen.getByRole('status')).toHaveTextContent('Finding an answer')
    expect(screen.getByRole('button', { name: /^Ask$/ })).toBeDisabled()
    const log = screen.getByRole('log', { name: 'Conversation' })
    expect(await within(log).findByText(answer.answer)).toBeVisible()
    expect(within(log).getByRole('link', { name: /View signal: Road office/ })).toHaveAttribute('href', '#signals?signal=s-1')
    expect(within(log).getByRole('link', { name: /Open source: Road office/ })).toHaveAttribute('href', observation.source_url)
    expect(within(log).queryByRole('link', { name: /Unsafe source/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Tell me more about this signal.' }))
    await waitFor(() => expect(within(log).getAllByText(answer.answer)).toHaveLength(2))
    fireEvent.click(screen.getByRole('button', { name: 'What sources are available?' }))
    await waitFor(() => expect(within(log).getAllByText(answer.answer)).toHaveLength(3))
    const writes = fetcher.mock.calls.filter(([, options]) => options?.method === 'POST')
    expect(writes.map(([url, options]) => [url, JSON.parse(String(options?.body))])).toEqual([
      ['/api/v1/conversation', { id: expect.any(String), question: 'Is the bridge closed?' }],
      ['/api/v1/conversation', { id: expect.any(String), question: 'Tell me more about this signal.', signal_id: 's-1' }],
      ['/api/v1/conversation', { id: expect.any(String), question: 'What sources are available?' }],
    ])
    const token = localStorage.getItem('kite.conversation.token')
    expect(token).toMatch(/^[0-9a-f]{64}$/)
    expect(fetcher.mock.calls.map(([, options]) => new Headers(options?.headers).get('Authorization'))).toEqual(Array(4).fill(`Bearer ${token}`))
    expect(Object.keys(localStorage)).toEqual(['kite.conversation.token'])
  })
  it('keeps a decorative sparkle beside KITE from pending through streaming', async () => {
    let controller!: ReadableStreamDefaultController<Uint8Array>
    const body = new ReadableStream<Uint8Array>({ start(value) { controller = value } })
    const encoder = new TextEncoder()
    const push = (event: unknown) => controller.enqueue(encoder.encode(`${JSON.stringify(event)}\n`))
    mockApi((_, options) => options?.method === 'POST' ? new Response(body) : json({ messages: [] }))
    render(workspace())
    change('Your question', 'Is there a detour?')
    const ask = screen.getByRole('button', { name: /^Ask$/ })
    await waitFor(() => expect(ask).toBeEnabled())
    fireEvent.click(ask)
    const log = screen.getByRole('log', { name: 'Conversation' })
    const sparkle = log.querySelector('.chat-sparkle')
    expect(sparkle).toHaveAttribute('aria-hidden', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Finding an answer')
    push({ type: 'delta', text: 'Checking the notice.' })
    expect(await within(log).findByText('Checking the notice.')).toBeVisible()
    expect(log.querySelector('.chat-sparkle')).toBe(sparkle)
    push({ type: 'error', message: 'The stream ended early.' })
    controller.close()
    expect(await within(log).findByRole('alert')).toHaveTextContent('The stream ended early.')
    expect(sparkle).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })
  it('retries an anchored question without duplicating the message', async () => {
    let attempts = 0
    const fetcher = mockApi((_, options) => options?.method !== 'POST' ? json({ messages: [] }) : ++attempts === 1 ? events({ type: 'error', message: 'Chat temporarily unavailable' }) : completion(options, { answer: 'A detour is posted.', citations: [], suggestions: [] }))
    render(<ConversationProvider><Chat signal_id="s-1" /></ConversationProvider>)
    const prompt = screen.getByRole('button', { name: 'What does this signal report?' })
    await waitFor(() => expect(prompt).toBeEnabled())
    fireEvent.click(prompt)
    expect(await screen.findByRole('alert')).toHaveTextContent('Chat temporarily unavailable')
    fireEvent.click(screen.getByRole('button', { name: 'Retry question' }))
    const log = screen.getByRole('log')
    expect(await within(log).findByText('A detour is posted.')).toBeVisible()
    expect(within(log).getAllByText('What does this signal report?')).toHaveLength(1)
    const writes = fetcher.mock.calls.filter(([, options]) => options?.method === 'POST').map(([, options]) => JSON.parse(String(options?.body)))
    expect(writes[0]).toEqual({ id: expect.any(String), question: 'What does this signal report?', signal_id: 's-1' })
    expect(writes).toEqual([writes[0], writes[0]])
  })
  it('submits a scenario and displays both outcomes, limitations, and anchored chat', async () => {
    const fetcher = mockApi((url, options) => url.endsWith('/chat/stream') ? completion(options, { answer: 'The index increased.', citations: [], suggestions: [] }) : json({ id: 'sim-1', label: 'Planning estimate', baseline: { index: 20 }, scenario: { index: 39 }, limitations: ['Not a forecast'] }))
    render(<Simulations />)
    change('Latitude', '13'); change('Longitude', '81')
    fireEvent.click(screen.getByRole('button', { name: 'Run simulation' }))
    expect(await screen.findByText('Planning estimate')).toBeInTheDocument()
    expect(screen.getByText('Not a forecast')).toBeInTheDocument()
    expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toMatchObject({ lat: 13, lon: 81, road_availability: 0.8 })
    fireEvent.click(screen.getByRole('button', { name: 'What changed in this simulation?' }))
    expect(await screen.findByText('The index increased.')).toBeVisible()
    expect(fetcher).toHaveBeenCalledWith('/api/v1/chat/stream', expect.objectContaining({ body: '{"question":"What changed in this simulation?","simulation_id":"sim-1"}' }))
  })
  it('shows a brief summary, reveals evidence progressively, and anchors trace and chat', async () => {
    const brief = { id: 'b-1', signal_id: 's-1', title: 'Bridge investigation', summary: 'A bridge closure was reported.', evidence: [{ id: 'e-1', title: 'Road office notice', source_url: observation.source_url }, ...[2, 3, 4, 5].map(id => ({ id: `e-${id}`, title: `Additional evidence ${id}` }))], trace: [{ tool: 'lookup', detail: 'Source found', evidence_ids: ['e-1', 'e-5', 'e-missing'] }], assessment: { findings: [{ statement: 'A closure was reported.', evidence_ids: ['e-1'] }] } }
    const fetcher = mockApi((url, options) => url.endsWith('/investigations') || url.endsWith('/b-1') ? json(brief) : url.endsWith('/chat/stream') ? completion(options, { answer: 'The notice is the original evidence.', citations: [], suggestions: [] }) : json(page([])))
    render(<Briefs signalId="s-1" />)
    fireEvent.click(screen.getByRole('button', { name: 'Generate brief' }))
    expect(await screen.findByText(brief.summary)).toBeVisible()
    expect(screen.getByText('Road office notice')).toBeVisible()
    expect(screen.getByRole('link', { name: 'Open original source' })).toHaveAttribute('href', observation.source_url)
    expect(screen.queryByText('Additional evidence 2')).not.toBeInTheDocument()
    expect(screen.getByText('Source found')).not.toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: /View more evidence/ }))
    expect(screen.getByRole('article', { name: 'Additional evidence 2' })).toHaveFocus()
    expect(screen.queryByText('Additional evidence 5')).not.toBeInTheDocument()
    screen.getByText('Investigation trace').closest('details')!.open = true
    fireEvent.click(screen.getByRole('button', { name: 'e-5' }))
    expect(screen.getByRole('article', { name: 'Additional evidence 5' })).toHaveFocus()
    fireEvent.click(screen.getAllByRole('button', { name: 'e-1' })[1])
    expect(screen.getByRole('article', { name: 'Road office notice' })).toHaveFocus()
    expect(screen.getByText('e-missing (not in this brief)')).toBeVisible()
    expect(fetcher).toHaveBeenCalledWith('/api/v1/investigations', expect.objectContaining({ method: 'POST', body: '{"signal_id":"s-1"}' }))
    fireEvent.click(screen.getByRole('button', { name: 'What evidence supports this brief?' }))
    expect(await screen.findByText('The notice is the original evidence.')).toBeVisible()
    expect(fetcher).toHaveBeenCalledWith('/api/v1/chat/stream', expect.objectContaining({ body: '{"question":"What evidence supports this brief?","brief_id":"b-1"}' }))
  })
  it('sends a credentialed verification update and refreshes the status', async () => {
    const report = { id: 'r-1', status: 'UNVERIFIED', description: 'Street is closed.', location: 'Northbank' }
    let updated = false
    const fetcher = mockApi((_, options) => {
      if (options?.method === 'PATCH') { updated = true; return json({ ...report, status: 'VERIFIED' }) }
      return json(page([{ ...report, status: updated ? 'VERIFIED' : 'UNVERIFIED' }]))
    })
    render(<Community />)
    fireEvent.click(await screen.findByText('Admin verification'))
    change('Verification status', 'VERIFIED'); change('Admin token', 'mock-admin-token')
    fireEvent.click(screen.getByRole('button', { name: 'Save verification' }))
    expect(await screen.findByText('VERIFIED', { selector: '.badge' })).toBeInTheDocument()
    const [url, options] = fetcher.mock.calls.find(([, request]) => request?.method === 'PATCH')!
    expect(url).toBe('/api/v1/reports/r-1')
    expect(new Headers(options?.headers).get('Authorization')).toBe('Bearer mock-admin-token')
    expect(options?.body).toBe('{"status":"VERIFIED"}')
  })
  it('creates a community observation and refreshes verification reports', async () => {
    const report = { id: 'r-1', status: 'UNVERIFIED', description: 'Street is closed.', category: 'mobility', location: 'Northbank', observed_at: '2026-02-15T10:00:00Z' }
    let submitted = false
    const fetcher = mockApi((_, options) => {
      if (options?.method === 'POST') { submitted = true; return json(report, 201) }
      return json(page(submitted ? [report] : []))
    })
    render(<Community />)
    change('Description', report.description); change('Location', report.location); change('Observed at', '2026-02-15T10:00')
    fireEvent.click(screen.getByRole('button', { name: 'Submit report' }))
    const reports = screen.getByRole('heading', { name: 'Verification reports' }).closest('section')!
    expect(await within(reports).findByText('UNVERIFIED', { selector: '.badge' })).toBeInTheDocument()
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3))
    const submittedBody = JSON.parse(String(fetcher.mock.calls.find(([, options]) => options?.method === 'POST')?.[1]?.body))
    expect(submittedBody).toMatchObject({ description: report.description, location: report.location, observed_at: expect.stringMatching(/Z$/) })
    expect(submittedBody).not.toHaveProperty('lat')
  })
})
