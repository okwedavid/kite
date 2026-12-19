import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { categories } from './api'
import LivingMap from './map'

vi.mock('maplibre-gl', () => ({ default: { Map: class { constructor() { throw new Error('No WebGL in test') } } } }))
vi.mock('./visual', () => ({ default: () => null }))

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

it('compares seven-day API totals and keeps unlocated reports selectable without plotting them', async () => {
  const health = { id: 'h1', title: 'Area-wide health bulletin', category: 'health', location: 'Port Harcourt', precision: 'unknown', lat: 4.81, lon: 7.02 }
  const mobility = { id: 'm1', title: 'Road notice', category: 'mobility', location: 'Port Harcourt', precision: 'point', lat: 4.82, lon: 7.03 }
  const fetcher = vi.fn(async (url: string) => {
    const { pathname, searchParams } = new URL(url, 'http://localhost')
    if (pathname.endsWith('/map')) return Response.json({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [7.03, 4.82] }, properties: { kind: 'signal', id: mobility.id, title: mobility.title, category: mobility.category } }] })
    if (pathname.endsWith('/h1')) return Response.json(health)
    const category = searchParams.get('category')
    const items = category === 'health' ? [health] : category === 'mobility' ? [mobility] : []
    return Response.json({ items, total: category === 'health' ? 43 : items.length, limit: Number(searchParams.get('limit')), offset: 0 })
  })
  vi.stubGlobal('fetch', fetcher)
  render(<LivingMap />)

  const activity = screen.getByRole('region', { name: 'Reporting volume by category' })
  const healthFilter = await within(activity).findByRole('button', { name: 'Health 43 reports' })
  expect(within(activity).getByRole('button', { name: 'Mobility 1 report' })).toBeVisible()
  expect(within(activity).getByRole('button', { name: 'Safety 0 reports' })).toBeVisible()
  const queries = fetcher.mock.calls.map(([url]) => new URL(url, 'http://localhost').searchParams)
  const counts = queries.filter(query => query.get('limit') === '1')
  expect(counts.map(query => query.get('category'))).toEqual([...categories])
  for (const query of counts) expect(Date.parse(query.get('until')!) - Date.parse(query.get('since')!)).toBe(7 * 24 * 60 * 60 * 1000)

  expect(await screen.findByRole('img', { name: 'Static map of available observation layers' })).toBeVisible()
  fireEvent.click(healthFilter)
  expect(healthFilter).toHaveAttribute('aria-pressed', 'true')
  const bulletin = await screen.findByRole('button', { name: /Area-wide health bulletin.*Not plotted/ })
  expect(screen.getByRole('heading', { name: 'No mappable location (1 on this page)' })).toBeVisible()
  expect(screen.queryByRole('button', { name: /Road notice/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('img', { name: 'Static map of available observation layers' })).not.toBeInTheDocument()
  fireEvent.click(bulletin)
  expect(screen.getByRole('link', { name: 'Investigate' })).toHaveAttribute('href', '#briefs?signal=h1')
})
