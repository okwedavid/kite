import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, dateLabel, queryString, safeLink } from './api'
import { Briefs, Community, Patterns, Simulations, Stream } from './screens'
import LivingMap, { fromSignals, toFeatureCollection } from './map'

vi.mock('maplibre-gl', () => ({ default: { Map: class { constructor() { throw new Error('No WebGL in test') } } } }))
vi.mock('./visual', () => ({ default: () => null }))

afterEach(() => { cleanup(); vi.unstubAllGlobals() })
const page = (items: unknown[]) => ({ items, total: items.length, limit: 12, offset: 0 })
const observation = { id: 's-1', title: 'Bridge closure', location: 'Northbank', category: 'mobility', description: 'Detour posted.', status: 'VERIFIED', lat: 13, lon: 81, observed_at: '2026-02-15T10:00:00Z', retrieved_at: '2026-02-15T10:31:00Z', source: 'Road office', source_url: 'https://example.com/roads' }
function mockApi(respond: (url: string, options?: RequestInit) => Response) {
  const fetcher = vi.fn(async (url: string, options?: RequestInit) => respond(url, options))
  vi.stubGlobal('fetch', fetcher)
  return fetcher
}
const json = (data: unknown, status = 200) => Response.json(data, { status })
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
    expect(fetcher).toHaveBeenCalledWith('/api/v1/signals?q=bridge+%26+road&category=mobility&limit=12&offset=0', expect.anything())
    fireEvent.click(await screen.findByRole('button', { name: /Bridge closure/ }))
    expect(await screen.findByText('Road office')).toHaveAttribute('href', observation.source_url)
    expect(screen.getByText('VERIFIED')).toBeInTheDocument()
  })
  it('shows real evaluation results and empty analytical lists', async () => {
    mockApi(url => url.endsWith('/evaluation') ? json({ model: 'Regional classifier', accuracy: 0.87 }) : json(page([])))
    render(<Patterns />)
    expect(await screen.findByText('Regional classifier')).toBeInTheDocument()
    expect(await screen.findByText(/Cluster coverage is unknown/)).toBeVisible()
    expect(screen.getByText('No findings available.')).toBeVisible()
  })
  it('distinguishes insufficient anomaly history from no findings', async () => {
    mockApi(url => url.endsWith('/anomalies') ? Response.json(page([]), { headers: { 'X-KITE-Analysis-Status': 'insufficient_data' } }) : json(page([])))
    render(<Patterns />)
    expect(await screen.findByText(/Not enough comparable historical observations/)).toBeVisible()
  })
  it('explains an anomaly using its observed count and historical context', async () => {
    mockApi(url => url.endsWith('/anomalies') ? json(page([{ id: 'a1', category: 'services', location: 'Port Harcourt', count: 9, historical_mean: 2.4, historical_windows: 21, score: -0.11, window_start: '2026-01-01T08:00:00Z', demo: true }])) : json(page([])))
    render(<Patterns />)
    expect(await screen.findByText('Port Harcourt')).toBeVisible()
    expect(screen.getByText('2.4')).toBeVisible()
    expect(screen.getByText('-0.11')).toBeVisible()
    expect(screen.getByText(/model statistic, not a probability/)).toBeVisible()
  })
  it('submits a scenario and displays both outcomes and limitations', async () => {
    const fetcher = mockApi(() => json({ label: 'Planning estimate', baseline: { index: 20 }, scenario: { index: 39 }, limitations: ['Not a forecast'] }))
    render(<Simulations />)
    change('Latitude', '13'); change('Longitude', '81')
    fireEvent.click(screen.getByRole('button', { name: 'Run simulation' }))
    expect(await screen.findByText('Planning estimate')).toBeInTheDocument()
    expect(screen.getByText('Not a forecast')).toBeInTheDocument()
    expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body))).toMatchObject({ lat: 13, lon: 81, road_availability: 0.8 })
  })
  it('generates an investigation from a signal and shows evidence and trace', async () => {
    const brief = { id: 'b-1', title: 'Bridge investigation', evidence: [{ id: 'e-1', title: 'Road office notice' }], trace: [{ tool: 'lookup', detail: 'Source found', evidence_ids: ['e-1', 'e-missing'] }], assessment: { findings: [{ statement: 'A closure was reported.', evidence_ids: ['e-1'] }] } }
    const fetcher = mockApi(url => url.endsWith('/investigations') || url.endsWith('/b-1') ? json(brief) : json(page([])))
    render(<Briefs signalId="s-1" />)
    fireEvent.click(screen.getByRole('button', { name: 'Generate brief' }))
    expect(await screen.findByText('Road office notice')).toBeInTheDocument()
    expect(screen.getByText('Source found')).toBeInTheDocument()
    const citations = screen.getAllByRole('button', { name: 'e-1' })
    expect(citations).toHaveLength(2)
    for (const citation of citations) {
      fireEvent.click(citation)
      expect(screen.getByRole('article', { name: 'Road office notice' })).toHaveFocus()
    }
    expect(screen.getByText('e-missing (not in this brief)')).toBeVisible()
    expect(fetcher).toHaveBeenCalledWith('/api/v1/investigations', expect.objectContaining({ method: 'POST', body: '{"signal_id":"s-1"}' }))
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
