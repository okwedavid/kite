import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { dateLabel } from './api'
import { RecordCards, SignalDetails } from './ui'

afterEach(cleanup)

const observed = '2026-03-01T13:00:00Z'
const retrieved = '2026-03-01T13:10:00Z'
const url = 'https://www.channelstv.com/example/'

it('shows verification and publisher on a compact signal while keeping technical metadata disclosed on demand', () => {
  render(<SignalDetails signal={{ id: 's-1', title: 'Road closure', description: 'Road closure', status: 'REJECTED', category: 'mobility', location: 'Port Harcourt', observed_at: observed, retrieved_at: retrieved, precision: 'unknown', source: 'channels-tv', source_url: url, demo: false, provenance: { publisher: 'Channels Television', time_basis: 'feed timestamp', cached: false } }} />)

  expect(screen.getAllByText('Road closure')).toHaveLength(1)
  expect(screen.getByText('REJECTED')).toBeVisible()
  expect(screen.getByText(dateLabel(observed))).toHaveAttribute('datetime', observed)
  expect(screen.getByText('Port Harcourt')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Channels Television' })).toHaveAttribute('href', url)
  expect(screen.getByText('ID: s-1')).toBeVisible()
  expect(screen.queryByText('Synthetic')).not.toBeInTheDocument()
  expect(screen.getByText('unknown')).not.toBeVisible()
  const disclosure = screen.getByText('Technical details').closest('details')!
  disclosure.open = true
  expect(within(disclosure).getByText(dateLabel(retrieved))).toBeVisible()
  expect(within(disclosure).getByText('feed timestamp')).toBeVisible()
  expect(within(disclosure).getByText('cached')).toBeVisible()
  expect(within(disclosure).queryByText(/demo|publisher/i)).not.toBeInTheDocument()
})

it('deduplicates evidence citation fields, labels synthetic provenance, and keeps evidence references focusable', () => {
  const evidence = { id: 'e-1', kind: 'signal', title: 'Practice closure', source: 'channels-tv', status: 'synthetic', details: { status: 'UNVERIFIED', demo: true, observed_at: observed, location: 'Port Harcourt' }, citation: { record_id: 'e-1', source: 'channels-tv', source_url: url, demo: true, verification_status: 'UNVERIFIED', observed_at: observed, retrieved_at: retrieved, role: 'origin' } }
  render(<><RecordCards value={[evidence]} empty="No evidence" anchorId={() => 'evidence-1'} /><RecordCards value={[{ tool: 'lookup', evidence_ids: ['e-1'] }]} empty="No trace" referenceTarget={() => 'evidence-1'} /></>)

  const article = screen.getByRole('article', { name: 'Practice closure' })
  expect(article).toHaveAttribute('id', 'evidence-1')
  expect(within(article).getByText('UNVERIFIED')).toBeVisible()
  expect(within(article).getByText('Synthetic')).toBeVisible()
  expect(within(article).getByRole('link', { name: 'Channels Television' })).toHaveAttribute('href', url)
  expect(within(article).getAllByText(dateLabel(observed))).toHaveLength(1)
  expect(within(article).queryByText(/demo/i)).not.toBeInTheDocument()
  expect(within(article).queryByText('record id')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'e-1' }))
  expect(article).toHaveFocus()
})

it('preserves the model probability and its caveat without rendering unsafe source links', () => {
  render(<RecordCards value={[{ kind: 'classification', title: 'Model suggestion: mobility', status: 'derived', source_url: 'javascript:alert(1)', details: { model_probability: 0.8234, threshold: 0.6, demo: true } }]} empty="No model evidence" anchorId={() => 'model-evidence'} />)
  expect(screen.getByText('Model probability: 82.3%')).toBeVisible()
  expect(screen.getByText(/category prediction, not event verification/)).toBeVisible()
  expect(screen.getByText('Synthetic')).toBeVisible()
  expect(screen.getByText('threshold')).not.toBeVisible()
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
})
