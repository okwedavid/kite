import { useId, type ReactNode } from 'react'
import { CircleAlert, CircleCheck, CircleHelp, CircleX } from 'lucide-react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { createLowlight } from 'lowlight'
import bash from 'highlight.js/lib/languages/bash'
import javascript from 'highlight.js/lib/languages/javascript'
import json from 'highlight.js/lib/languages/json'
import python from 'highlight.js/lib/languages/python'
import sql from 'highlight.js/lib/languages/sql'
import typescript from 'highlight.js/lib/languages/typescript'
import { asRecord, safeLink } from './api'
import './message-renderer.css'

type Id = string | number
type Citation = { label: string; url?: string | null; signal_id?: Id | null }
export type MessageReply = { answer: string; citations: Citation[]; suggestions: string[]; blocks?: unknown }

type Scalar = string | number | boolean | null
type SignalItem = {
  id: Id; title: string; location?: string | null; observed_at?: string | null; source?: string | null
  source_url?: string | null; status?: string | null; category?: string | null
}
type Metric = { label: string; value: Scalar }
type Block = { type: 'signals'; title: string; items: SignalItem[] }
  | { type: 'markdown' | 'notice'; text: string }
  | { type: 'metrics'; title?: string | null; items: Metric[] }
  | { type: 'table'; title?: string | null; headers: string[]; rows: Scalar[][] }

const highlighter = createLowlight({ bash, javascript, json, python, sql, typescript })
const markdownPlugins = [remarkGfm]
const text = (value: unknown): value is string => typeof value === 'string' && value.trim().length > 0
const optionalText = (value: unknown): value is string | null | undefined => value == null || typeof value === 'string'
const isId = (value: unknown): value is Id => text(value) || (typeof value === 'number' && Number.isSafeInteger(value))
const scalar = (value: unknown): value is Scalar => value === null || typeof value === 'string' || typeof value === 'boolean' || (typeof value === 'number' && Number.isFinite(value))
const cell = (value: Scalar) => value === null ? '—' : String(value)

function isSignal(value: unknown): value is SignalItem {
  const signal = asRecord(value)
  return isId(signal.id) && text(signal.title) && [signal.location, signal.observed_at, signal.source, signal.source_url, signal.status, signal.category].every(optionalText)
}

function isMetric(item: unknown): item is Metric {
  const { label, value } = asRecord(item)
  return text(label) && scalar(value)
}

function isBlock(value: unknown): value is Block {
  const { type, title, items, text: content, headers, rows } = asRecord(value)
  switch (type) {
    case 'signals': return text(title) && Array.isArray(items) && items.length > 0 && items.every(isSignal)
    case 'markdown':
    case 'notice': return text(content)
    case 'metrics': return optionalText(title) && Array.isArray(items) && items.length > 0 && items.every(isMetric)
    case 'table': return optionalText(title) && Array.isArray(headers) && headers.length > 0 && headers.every(text)
      && Array.isArray(rows) && rows.every(row => Array.isArray(row) && row.length === headers.length && row.every(scalar))
    default: return false
  }
}

function syntaxNodes(nodes: ReturnType<typeof highlighter.highlight>['children']): ReactNode {
  return nodes.map((node, index) => {
    if (node.type === 'text') return node.value
    if (node.type === 'element') return <span key={index} className={Array.isArray(node.properties.className) ? node.properties.className.join(' ') : undefined}>{syntaxNodes(node.children)}</span>
    return null
  })
}

function Markdown({ content, streaming }: { content: string; streaming: boolean }) {
  const prefix = `message-${useId().replace(/[^a-z\d-]/gi, '')}-`
  const heading = (Tag: 'h3' | 'h4' | 'h5' | 'h6'): Components['h1'] => ({ children, id }) => <Tag id={id === 'footnote-label' ? `${prefix}${id}` : id}>{children}</Tag>
  const components: Components = {
    h1: heading('h3'), h2: heading('h4'), h3: heading('h5'), h4: heading('h6'), h5: heading('h6'), h6: heading('h6'),
    a: ({ children, href, title, id, node, 'aria-label': label }) => {
      if (!href) return <>{children}</>
      const footnoteRef = node?.properties.dataFootnoteRef === true
      if (href.startsWith(`#${prefix}`)) return <a href={href} id={id} tabIndex={0} aria-label={label} aria-describedby={footnoteRef ? `${prefix}footnote-label` : undefined} onClick={event => {
        event.preventDefault()
        const target = document.getElementById(href.slice(1))
        target?.scrollIntoView?.({ block: 'nearest' })
        target?.focus({ preventScroll: true })
      }}>{children}</a>
      return <a href={href} title={title}>{children}</a>
    },
    li: ({ children, id, className }) => <li id={id} tabIndex={id ? -1 : undefined} className={className}>{children}</li>,
    img: ({ alt }) => alt ? <span>{alt}</span> : null,
    input: ({ checked }) => <input type="checkbox" checked={checked} disabled aria-label={checked ? 'Completed task' : 'Incomplete task'} />,
    pre: ({ children }) => <pre tabIndex={0} role="region" aria-label="Code block">{children}</pre>,
    code: ({ children, className }) => {
      const language = /^language-(\S+)/.exec(className ?? '')?.[1].toLowerCase()
      if (!streaming && typeof children === 'string' && children.length <= 12_000 && language && highlighter.registered(language)) {
        return <code className={className}>{syntaxNodes(highlighter.highlight(language, children).children)}</code>
      }
      return <code className={className}>{children}</code>
    },
    table: ({ children }) => <TableScroll label="Markdown table"><table>{children}</table></TableScroll>,
    th: ({ children, style }) => <th scope="col" style={style}>{children}</th>,
  }
  return <div className="message-markdown"><ReactMarkdown
    skipHtml remarkPlugins={markdownPlugins} remarkRehypeOptions={{ clobberPrefix: prefix }} components={components}
    urlTransform={(url, key, node) => key === 'href'
      ? ((node.properties.dataFootnoteRef === true || node.properties.dataFootnoteBackref === '') && url.startsWith(`#${prefix}`) ? url : safeLink(url))
      : undefined}
  >{content}</ReactMarkdown></div>
}

const observedFormat = new Intl.DateTimeFormat(undefined, {
  year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
})

function ObservedTime({ value }: { value: string }) {
  const parts = /^(\d{4})-(\d{2})-(\d{2})T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/i.exec(value)
  const date = new Date(value)
  if (!parts || Number.isNaN(date.getTime())
    || new Date(`${parts[1]}-${parts[2]}-${parts[3]}T00:00:00Z`).getUTCDate() !== Number(parts[3])) return <>{value}</>
  return <time dateTime={value}>{observedFormat.format(date)}</time>
}

const signalHref = (id: Id) => `#signals?${new URLSearchParams({ signal: String(id) })}`
const publishers: Record<string, string> = { 'premium-times': 'Premium Times', 'channels-tv': 'Channels Television', nema: 'NEMA Nigeria', gdelt: 'GDELT DOC', 'open-meteo': 'Open-Meteo' }

function SourceLink({ href, label, children }: { href: string; label: string; children: ReactNode }) {
  return <a href={href} target="_blank" rel="noreferrer" aria-label={`Open source: ${label} (new tab)`}>{children}</a>
}

function matchCitations(blocks: Block[] | undefined, citations: Citation[]) {
  const signals = blocks?.flatMap(block => block.type === 'signals' ? block.items : []) ?? []
  const headlineUrls = new Set(signals.map(signal => safeLink(signal.source_url)))
  const matchedLabels = new Map<SignalItem, Set<string>>()
  const remaining: Citation[] = []
  for (const citation of citations) {
    const url = safeLink(citation.url)
    const match = signals.find(signal => {
      if (isId(citation.signal_id)) return String(citation.signal_id) === String(signal.id) && (!url || url === safeLink(signal.source_url))
      return !!url && url === safeLink(signal.source_url) && (citation.label === signal.source || citation.label === signal.title)
    })
    if (!match) remaining.push(citation)
    else if (text(citation.label) && citation.label !== match.title && citation.label !== match.source) {
      const labels = matchedLabels.get(match) ?? new Set<string>()
      labels.add(citation.label)
      matchedLabels.set(match, labels)
    }
  }
  return { headlineUrls, matchedLabels, remaining }
}

function Verification({ status }: { status?: string | null }) {
  const [Icon, label] = (() => {
    switch (status?.trim().toUpperCase()) {
      case 'VERIFIED': return [CircleCheck, 'Verified'] as const
      case 'UNVERIFIED': return [CircleAlert, 'Unverified'] as const
      case 'REJECTED': return [CircleX, 'Rejected'] as const
      default: return [CircleHelp, 'Unknown verification status'] as const
    }
  })()
  return <span className="message-verification" role="img" aria-label={label} title={label}>
    <Icon size={13} aria-hidden="true" />
  </span>
}

function SignalRow({ signal, citationLabels }: { signal: SignalItem; citationLabels?: Set<string> }) {
  const { id, title, location, observed_at, source, source_url, status } = signal
  const href = safeLink(source_url)
  const internalHref = signalHref(id)
  return <li className="message-signal">
    <h4>{href
      ? <a href={href} target="_blank" rel="noreferrer" aria-description="Opens the original source in a new tab">{title}</a>
      : <a href={internalHref}>{title}</a>}
    </h4>
    <div className="message-signal-facts">
      <Verification status={status} />
      {text(source) && <span>{Object.hasOwn(publishers, source) ? publishers[source] : source}</span>}
      {text(location) && <span>{location}</span>}
      {text(observed_at) && <span><ObservedTime value={observed_at} /></span>}
      <a href={internalHref} aria-label={`Read signal: ${title}`}>Read signal</a>
    </div>
    {!!citationLabels?.size && <p className="message-signal-disclosure">{[...citationLabels].join('; ')}</p>}
  </li>
}

function TableScroll({ label, children }: { label: string; children: ReactNode }) {
  return <div className="message-table-scroll" role="region" aria-label={label} tabIndex={0}>{children}</div>
}

export function MessageRenderer({ reply, streaming = false }: { reply: MessageReply; streaming?: boolean }) {
  const blocks = !streaming && Array.isArray(reply.blocks) && reply.blocks.length > 0 && reply.blocks.every(isBlock) ? reply.blocks : undefined
  const { headlineUrls, matchedLabels, remaining } = matchCitations(blocks, reply.citations)
  return <div className="message-renderer">
    {blocks ? blocks.map((block, index) => {
      switch (block.type) {
        case 'markdown': return <Markdown key={index} content={block.text} streaming={streaming} />
        case 'notice': return <div className="message-notice" key={index}><p>{block.text}</p></div>
        case 'signals': {
          const List = block.items.length > 1 ? 'ol' : 'ul'
          return <div key={index}>
            <h3>{block.title}</h3>
            <List className="message-signals" role="list">{block.items.map((signal, position) => <SignalRow key={position} signal={signal} citationLabels={matchedLabels.get(signal)} />)}</List>
          </div>
        }
        case 'metrics': return <div key={index}>
          {text(block.title) && <h3>{block.title}</h3>}
          <dl className="message-metrics">{block.items.map(({ label, value }, position) => <div key={position}><dt>{label}</dt><dd>{cell(value)}</dd></div>)}</dl>
        </div>
        case 'table': return <TableScroll key={index} label={text(block.title) ? block.title : 'Data table'}><table>
          {text(block.title) && <caption>{block.title}</caption>}
          <thead><tr>{block.headers.map((header, position) => <th key={position} scope="col">{header}</th>)}</tr></thead>
          <tbody>{block.rows.map((row, position) => <tr key={position}>{row.map((value, column) => <td key={column}>{cell(value)}</td>)}</tr>)}</tbody>
        </table></TableScroll>
      }
    }) : <Markdown content={reply.answer} streaming={streaming} />}
    {remaining.length > 0 && <div className="message-citations">
      <h3>Sources</h3>
      <ul aria-label="Citations" role="list">{remaining.map((citation, index) => {
        const href = safeLink(citation.url)
        return <li key={index}><span>{citation.label}</span><div className="message-citation-links">
          {isId(citation.signal_id) && <a href={signalHref(citation.signal_id)} aria-label={`View signal: ${citation.label}`}>View signal</a>}
          {href && !headlineUrls.has(href) && <SourceLink href={href} label={citation.label}>Open source</SourceLink>}
        </div></li>
      })}</ul>
    </div>}
  </div>
}
