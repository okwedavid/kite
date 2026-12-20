import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { MessageRenderer, type MessageReply } from './message-renderer'

afterEach(cleanup)

const reply = (overrides: Partial<MessageReply>): MessageReply => ({ answer: 'Fallback **answer**.', citations: [], suggestions: [], ...overrides })

const signal = {
  id: 'A / 1', title: 'Road closure', location: 'Northbank', status: 'UNVERIFIED', category: 'mobility',
  observed_at: '2026-02-15T10:05:00+01:00', source: 'Road office', source_url: 'https://example.com/reports',
}
const signals = { type: 'signals', title: 'Reported signals', items: [signal] }

describe('MessageRenderer', () => {
  it('renders Markdown, GFM and scoped syntax highlighting', () => {
    const answer = [
      '# Report', 'An **important** note with `inline_code` and ~~old text~~.', '- [x] Recorded\n- [ ] Reviewed',
      '> An aside', '| County | Count |\n| --- | ---: |\n| North | 2 |',
      '```js\nconst value = "<not-html>";\n```', '```unsupported\nplain code\n```',
    ].join('\n\n')
    const { container } = render(<MessageRenderer reply={reply({ answer })} />)
    expect(screen.getByRole('heading', { name: 'Report', level: 3 })).toBeVisible()
    expect(screen.getByText('important').tagName).toBe('STRONG')
    expect(screen.getByText('inline_code').tagName).toBe('CODE')
    expect(screen.getByText('old text').tagName).toBe('DEL')
    expect(screen.getByRole('checkbox', { name: 'Completed task' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Incomplete task' })).toBeDisabled()
    expect(screen.getByText('An aside').closest('blockquote')).not.toBeNull()
    expect(screen.getByRole('columnheader', { name: 'Count' })).toHaveAttribute('scope', 'col')
    expect(screen.getByRole('region', { name: 'Markdown table' })).toHaveAttribute('tabindex', '0')
    expect(screen.getAllByRole('region', { name: 'Code block' })[0].textContent).toBe('const value = "<not-html>";\n')
    expect(container.querySelector('.hljs-keyword')).toHaveTextContent('const')
    expect(container.querySelector('.language-unsupported span')).toBeNull()
  })

  it('drops raw HTML and unsafe links, and does not fetch inline Markdown images', () => {
    const answer = '<iframe src="https://example.com/frame"></iframe>\n\n**Before** <b>raw</b> [script](javascript:example) [relative](/elsewhere) [safe](https://example.com) ![Image description](https://example.com/track)'
    const { container } = render(<MessageRenderer reply={reply({ answer, citations: [{ label: 'Unlinked source', url: 'data:text/plain,test' }] })} />)
    expect(container.querySelector('b, iframe, img')).toBeNull()
    expect(container.querySelector('.message-markdown p')).toHaveTextContent('Before raw script relative safe Image description')
    expect(screen.getByText('Image description')).toBeVisible()
    expect(screen.queryByRole('link', { name: 'script' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'relative' })).not.toBeInTheDocument()
    expect(screen.getByText('Unlinked source').closest('a')).toBeNull()
    expect(screen.getByRole('link', { name: 'safe' })).toHaveAttribute('href', 'https://example.com/')
  })

  it('renders valid blocks in order with their original data and accessible headers', () => {
    render(<MessageRenderer reply={reply({ blocks: [
      { type: 'markdown', text: '### Evidence' }, signals,
      { type: 'metrics', title: 'Counts', items: [{ label: 'Detours', value: 0 }, { label: 'Confirmed', value: false }] },
      { type: 'notice', text: 'Coverage is limited.' },
      { type: 'table', title: 'Raw readings', headers: ['Location', 'Reading'], rows: [['East', null], ['West', '<3']] },
    ] })} />)
    expect(screen.queryByText('Fallback')).not.toBeInTheDocument()
    expect(screen.getAllByRole('heading').map(heading => heading.textContent)).toEqual(['Evidence', 'Reported signals', 'Road closure', 'Counts'])
    const headline = screen.getByRole('link', { name: signal.title })
    expect(headline).toHaveAttribute('href', signal.source_url)
    expect(headline).toHaveAttribute('rel', 'noreferrer')
    const href = screen.getByRole('link', { name: `Read signal: ${signal.title}` }).getAttribute('href') ?? ''
    expect(href).toMatch(/^#signals\?/)
    expect(new URLSearchParams(href.split('?')[1]).get('signal')).toBe(signal.id)
    expect(screen.getByRole('list').tagName).toBe('UL')
    expect(screen.queryByText(signal.id)).not.toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Unverified' })).toBeVisible()
    const expectedTime = new Intl.DateTimeFormat(undefined, {
      year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
    }).format(new Date(signal.observed_at))
    expect(screen.getByText(expectedTime)).toHaveAttribute('datetime', signal.observed_at)
    for (const value of ['Road office', 'Northbank', '0', 'false', 'Coverage is limited.']) expect(screen.getByText(value)).toBeVisible()
    const table = screen.getByRole('table', { name: 'Raw readings' })
    expect(within(table).getByRole('columnheader', { name: 'Reading' })).toBeVisible()
    expect(within(table).getAllByRole('cell').map(cell => cell.textContent)).toEqual(['East', '—', 'West', '<3'])
  })

  it('deduplicates represented citations without hiding distinct labels or destinations', () => {
    const citations = [
      { label: 'Synthetic — Road closure', signal_id: signal.id, url: signal.source_url },
      { label: 'Road office', url: signal.source_url },
      { label: 'Separate report', signal_id: signal.id, url: 'https://example.com/other' },
      { label: 'Another signal', signal_id: 0, url: signal.source_url },
      { label: 'Standalone evidence', url: 'javascript:example' },
    ]
    render(<MessageRenderer reply={reply({ blocks: [signals], citations })} />)
    const list = screen.getByRole('list', { name: 'Citations' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(3)
    expect(screen.getByText('Synthetic — Road closure')).toBeVisible()
    expect(screen.getByRole('link', { name: signal.title })).toHaveAttribute('href', signal.source_url)
    expect(screen.queryByRole('link', { name: /Open source: Road office/ })).not.toBeInTheDocument()
    expect(within(list).getByRole('link', { name: /Open source: Separate report/ })).toHaveAttribute('href', citations[2].url)
    expect(within(list).queryByRole('link', { name: /Open source: Another signal/ })).not.toBeInTheDocument()
    expect(within(list).getByRole('link', { name: 'View signal: Another signal' })).toHaveAttribute('href', '#signals?signal=0')
    expect(within(list).getByText('Standalone evidence')).toBeVisible()
  })

  it.each([
    undefined, [], { type: 'markdown', text: 'Not a list' }, [{ type: 'unknown' }],
    [signals, { type: 'table', headers: ['One', 'Two'], rows: [[1]] }],
    [{ ...signals, items: [{ ...signal, id: {} }] }],
    [{ type: 'metrics', items: [{ label: 'Broken', value: {} }] }],
  ])('falls back to answer Markdown and retains citations for invalid or missing blocks (%j)', blocks => {
    render(<MessageRenderer reply={reply({ blocks, citations: [{ label: signal.title, signal_id: signal.id }] })} />)
    expect(screen.getByText('answer', { selector: 'strong' })).toBeVisible()
    expect(screen.queryByRole('heading', { name: 'Reported signals' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View signal: Road closure' })).toBeVisible()
  })

  it('orders multiple rows and distinguishes verified, rejected, and unknown statuses', () => {
    const items = [
      { ...signal, status: 'VERIFIED' },
      { id: 0, title: 'Missing source', status: 'REJECTED' },
      { id: 1, title: 'Unknown status', status: 'CONFIRMED', source: 'channels-tv' },
      { id: 2, title: 'Missing status' },
    ]
    render(<MessageRenderer reply={reply({ blocks: [{ ...signals, items }] })} />)
    const list = screen.getByRole('list')
    expect(list.tagName).toBe('OL')
    const [verified, rejected, unknown, missing] = within(list).getAllByRole('listitem')
    expect(within(verified).getByRole('img', { name: 'Verified' })).toBeVisible()
    expect(within(rejected).getByRole('img', { name: 'Rejected' })).toBeVisible()
    expect(within(rejected).getByRole('link', { name: 'Missing source' })).toHaveAttribute('href', '#signals?signal=0')
    expect(within(rejected).getByRole('link', { name: 'Read signal: Missing source' })).toHaveAttribute('href', '#signals?signal=0')
    expect(within(unknown).getByRole('img', { name: 'Unknown verification status' })).toBeVisible()
    expect(within(unknown).getByText('Channels Television')).toBeVisible()
    expect(within(missing).getByRole('img', { name: 'Unknown verification status' })).toBeVisible()
  })

  it('retains unparseable observation text and falls back to a signal link for unsafe source URLs', () => {
    const untrusted = { ...signal, observed_at: '2026-02-30T09:05:00Z', source_url: 'javascript:example' }
    render(<MessageRenderer reply={reply({ blocks: [{ ...signals, items: [untrusted] }] })} />)
    expect(screen.getByText(untrusted.observed_at).tagName).not.toBe('TIME')
    expect(screen.getByText(signal.source).closest('a')).toBeNull()
    expect(screen.getByRole('link', { name: signal.title })).toHaveAttribute('href', '#signals?signal=A+%2F+1')
    expect(screen.queryByRole('link', { name: /Open source/ })).not.toBeInTheDocument()
  })

  it('shows partial Markdown while streaming and switches to validated blocks on completion', () => {
    const response = reply({ answer: 'Live **update** with an incomplete [link](\n\n```json\n{"value":', blocks: [signals] })
    const { container, rerender } = render(<MessageRenderer reply={response} streaming />)
    expect(screen.getByText('update', { selector: 'strong' })).toBeVisible()
    expect(screen.getByText(/incomplete/)).toBeVisible()
    expect(screen.getByRole('region', { name: 'Code block' })).toHaveTextContent('{"value":')
    expect(container.querySelector('[class^="hljs-"]')).toBeNull()
    rerender(<MessageRenderer reply={response} />)
    expect(screen.getByRole('heading', { name: 'Reported signals' })).toBeVisible()
    expect(screen.queryByRole('region', { name: 'Code block' })).not.toBeInTheDocument()
  })

  it('scopes GFM footnotes to the reply and does not change the app route', () => {
    const response = reply({ answer: 'Evidence[^source]\n\n[^source]: Road office.' })
    render(<><MessageRenderer reply={response} /><MessageRenderer reply={response} /></>)
    const [first, second] = screen.getAllByRole('link', { name: '1' })
    expect(first.getAttribute('href')).not.toBe(second.getAttribute('href'))
    const hash = location.hash
    fireEvent.click(first)
    expect(location.hash).toBe(hash)
    expect(document.getElementById(first.getAttribute('href')?.slice(1) ?? '')).toHaveFocus()
  })
})
