import type { ReactNode } from 'react'
import { AlertCircle, ArrowDownRight, ArrowUpRight, Inbox, LoaderCircle } from 'lucide-react'
import { asRecord, categories, dateLabel, label, pretty, safeLink, type RecordData } from './api'
import './signal.css'

export function PageIntro({ index, kicker, title, children, action }: { index: string; kicker: string; title: string; children: ReactNode; action?: ReactNode }) {
  return <header className="intro"><div><p className="eyebrow"><span className="eyebrow-num">{index}</span> {kicker}</p><h1>{title}<span>.</span></h1><p className="lede">{children}</p></div>{action}</header>
}
export function Panel({ title, subtitle, children, action }: { title: string; subtitle?: string; children: ReactNode; action?: ReactNode }) {
  return <section className="panel"><header className="panel-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</header>{children}</section>
}
export function Status({ value }: { value: unknown }) {
  const status = pretty(label(value, 'UNKNOWN')).toUpperCase()
  return <span className={`badge ${['VERIFIED', 'CONFIRMED', 'READY', 'COMPLETE', 'COMPLETED', 'OK', 'AVAILABLE'].includes(status) ? 'jade' : ['REJECTED', 'FAILED'].includes(status) ? 'rose' : 'amber'}`}><span />{status}</span>
}
export function Category({ value }: { value: unknown }) { return <span className="category">{pretty(label(value, 'other'))}</span> }
export function CategoryOptions({ all = false }: { all?: boolean }) { return <>{all && <option value="">All categories</option>}{categories.map(category => <option value={category} key={category}>{category[0].toUpperCase() + category.slice(1)}</option>)}</> }
export function State({ loading, error, empty, retry, children }: { loading?: boolean; error?: string; empty?: string; retry?: () => void; children?: ReactNode }) {
  if (loading) return <div className="state" role="status"><LoaderCircle className="spin" size={20} /> Loading data…</div>
  if (error) return <div className="state" role="alert"><AlertCircle size={20} /><span>{error}</span>{retry && <button className="button small" onClick={retry}>Retry</button>}</div>
  if (empty) return <div className="state"><Inbox size={20} />{empty}</div>
  return <>{children}</>
}
export function Pager({ offset, limit, total, change }: { offset: number; limit: number; total: number; change: (offset: number) => void }) {
  if (total <= limit) return null
  return <div className="pager"><span>{offset + 1}–{Math.min(offset + limit, total)} of {total}</span><div><button className="button small" disabled={offset === 0} onClick={() => change(Math.max(0, offset - limit))}>Previous</button><button className="button small" disabled={offset + limit >= total} onClick={() => change(offset + limit)}>Next</button></div></div>
}
export function DetailFields({ record, omit = [] }: { record: RecordData; omit?: string[] }) {
  const entries = Object.entries(record).filter(([key, value]) => !omit.includes(key) && value != null && value !== '')
  return entries.length ? <dl className="facts">{entries.map(([key, value]) => <div key={key}><dt>{pretty(key)}</dt><dd>{typeof value === 'object' ? Array.isArray(value) ? <ul>{value.map((item, index) => <li key={index}>{typeof item === 'object' && item !== null ? <DetailFields record={asRecord(item)} /> : label(item)}</li>)}</ul> : <DetailFields record={asRecord(value)} /> : /_at$/.test(key) ? dateLabel(value) : /url|link/.test(key) && safeLink(value) ? <a href={safeLink(value)} target="_blank" rel="noreferrer">Open source <ArrowUpRight size={13} /></a> : label(value)}</dd></div>)}</dl> : null
}
export function RecordCards({ value, empty, anchorId, referenceTarget }: { value: unknown; empty: string; anchorId?: (record: RecordData) => string | undefined; referenceTarget?: (id: string) => string | undefined }) {
  const envelope = asRecord(value)
  const entries = Array.isArray(value) ? value : Array.isArray(envelope.items) ? envelope.items : Object.keys(envelope).length ? [value] : typeof value === 'string' && value ? [value] : []
  if (!entries.length) return <State empty={empty} />
  return <div className="record-list">{entries.map((item, index) => {
    const record = asRecord(item)
    const title = record.title ?? record.name ?? record.label ?? record.step ?? record.type ?? record.tool
    const summary = record.statement ?? record.description ?? record.summary ?? record.message ?? record.detail
    const targetId = anchorId?.(record)
    const references = referenceTarget && Array.isArray(record.evidence_ids) ? record.evidence_ids.map(id => label(id, '')).filter(Boolean) : []
    const fields = ['title', 'name', 'label', 'step', 'type', 'tool', 'status', 'statement', 'description', 'summary', 'message', 'detail', 'demo', ...(referenceTarget ? ['evidence_ids'] : [])]
    const evidence = Object.keys(record).length > 0 && (anchorId != null || 'citation' in record || record.kind === 'classification')
    return <article className={`record-card${evidence ? ' signal-card' : ''}`} key={index} id={targetId} tabIndex={targetId ? -1 : undefined} aria-label={targetId ? label(title, 'Evidence') : undefined}>
      {!evidence && <ArrowDownRight size={17} />}<div>
      {evidence ? <SignalSummary record={record} title={title} summary={summary} omit={fields} /> : <>{title != null && <h3>{label(title)}</h3>}{summary != null && <p>{label(summary)}</p>}{record.status != null && <Status value={record.status} />}{record.demo === true && <span className="synthetic-tag">Synthetic</span>}{Object.keys(record).length ? <DetailFields record={record} omit={fields} /> : <p>{label(item)}</p>}</>}
      {references.length > 0 && <div className="references"><span>Evidence IDs</span><ul>{[...new Set(references)].map(id => {
        const target = referenceTarget?.(id)
        return <li key={id}>{target ? <button className="reference-link" type="button" aria-controls={target} onClick={() => document.getElementById(target)?.focus()}>{id}</button> : <span>{id} (not in this brief)</span>}</li>
      })}</ul></div>}</div></article>
  })}</div>
}
const publisherNames: Readonly<Record<string, string>> = {
  'channels-tv': 'Channels Television',
  'premium-times': 'Premium Times',
  nema: 'NEMA Nigeria',
  'open-meteo': 'Open-Meteo',
  community: 'Community report',
  gdelt: 'GDELT',
  'derived:dbscan': 'DBSCAN clustering model',
  'derived:isolation_forest': 'Isolation Forest model',
  'derived:tfidf_logistic_regression': 'Text classification model',
}

const textValue = (value: unknown) => typeof value === 'string' ? value.trim() : ''
const knownText = (value: unknown) => {
  const text = textValue(value)
  return /^unknown$/i.test(text) ? '' : text
}

const provenanceFlag = /^(?:is[_-]?)?(?:demo|synthetic)$/i

function technicalValue(value: unknown): unknown {
  if (value == null || value === '') return undefined
  if (Array.isArray(value)) {
    const entries = value.map(technicalValue).filter(item => item !== undefined)
    return entries.length ? entries : undefined
  }
  if (typeof value !== 'object') return value
  const fields = technicalFields(asRecord(value))
  return Object.keys(fields).length ? fields : undefined
}

function technicalFields(record: RecordData, omit: string[] = []): RecordData {
  return Object.fromEntries(Object.entries(record).flatMap(([key, value]) => {
    if (omit.includes(key) || (typeof value === 'boolean' && provenanceFlag.test(key))) return []
    const clean = technicalValue(value)
    return clean === undefined ? [] : [[key, clean]]
  }))
}

function SignalSummary({ record, title, summary, omit = [] }: { record: RecordData; title: unknown; summary?: unknown; omit?: string[] }) {
  const details = asRecord(record.details)
  const citation = asRecord(record.citation)
  const provenance = asRecord(record.provenance)
  const headline = label(title, 'Untitled signal')
  const description = textValue(summary)
  const source = knownText(record.source) || knownText(citation.source)
  const link = safeLink(record.source_url) ?? safeLink(citation.source_url)
  const hostname = link ? new URL(link).hostname.replace(/^www\./, '') : ''
  const namedPublisher = knownText(provenance.publisher) || knownText(details.publisher) || knownText(record.publisher)
  const publisher = namedPublisher || (source.toLowerCase() === 'gdelt' && hostname ? hostname : Object.hasOwn(publisherNames, source) ? publisherNames[source] : source)
  const sourceLabel = /^(demo|synthetic)$/i.test(publisher) ? hostname : publisher || hostname
  const id = label(record.id ?? citation.record_id, '')
  const location = knownText(record.location) || knownText(details.location)
  const observed = [record.observed_at, details.observed_at, citation.observed_at].map(textValue).find(value => Number.isFinite(Date.parse(value)))
  const retrieved = record.retrieved_at ?? citation.retrieved_at ?? details.retrieved_at
  const category = knownText(record.category)
  const statuses = [record.status, record.verification_status, citation.verification_status].map(knownText).filter(Boolean)
  const detailStatus = knownText(details.status)
  if (/^(verified|unverified|rejected)$/i.test(detailStatus)) statuses.push(detailStatus)
  const uniqueStatuses = [...new Set(statuses.map(value => value.toUpperCase()))]
  const synthetic = [record, citation, details, provenance].some(row => Object.entries(row).some(([key, value]) => value === true && provenanceFlag.test(key)))
    || uniqueStatuses.includes('SYNTHETIC') || citation.source_family === 'synthetic' || source.toLowerCase() === 'synthetic'
  const classification = record.kind === 'classification'
  const probability = details.model_probability
  const technical = {
    ...technicalFields(record, [...omit, 'title', 'description', 'id', 'category', 'location', 'observed_at', 'retrieved_at', 'source', 'source_url', 'publisher', 'status', 'verification_status', 'details', 'citation', 'provenance']),
    ...technicalFields(details, ['publisher', 'location', 'observed_at', 'retrieved_at', ...(uniqueStatuses.includes(detailStatus.toUpperCase()) ? ['status'] : []), ...(classification ? ['model_probability'] : [])]),
    ...technicalFields({ retrieved_at: retrieved }),
    ...technicalFields({
      citation: technicalFields(citation, ['source', 'source_url', 'observed_at', 'retrieved_at', 'verification_status', ...(label(citation.record_id, '') === id ? ['record_id'] : []), ...(citation.source_family === 'synthetic' ? ['source_family'] : [])]),
      provenance: technicalFields(provenance, ['publisher']),
    }),
  }
  return <div className="signal-summary">
    <h3>{headline}</h3>
    {(category || uniqueStatuses.length > 0 || synthetic) && <div className="signal-badges">
      {category && <Category value={category} />}
      {uniqueStatuses.filter(value => value !== 'SYNTHETIC').map(value => <Status key={value} value={value} />)}
      {synthetic && <span className="synthetic-tag">Synthetic</span>}
    </div>}
    {(observed || location) && <p className="signal-meta">{observed && <time dateTime={observed}>{dateLabel(observed)}</time>}{observed && location && <span aria-hidden="true"> · </span>}{location && <span>{location}</span>}</p>}
    {description && description.toLowerCase() !== headline.trim().toLowerCase() && <p>{description}</p>}
    {classification && <><p>This is a category prediction, not event verification or a future forecast.</p>{typeof probability === 'number' && <p>Model probability: {(probability * 100).toFixed(1)}%</p>}</>}
    {(link || sourceLabel || id) && <div className="signal-source">
      {link ? <a href={link} target="_blank" rel="noreferrer" title="Open original source">{sourceLabel || 'Original source'} <ArrowUpRight aria-hidden="true" size={14} /></a> : sourceLabel && <span>{sourceLabel}</span>}
      {id && <small>ID: {id}</small>}
    </div>}
    {Object.keys(technical).length > 0 && <details className="signal-technical"><summary>Technical details</summary><DetailFields record={technical} /></details>}
  </div>
}

export function SignalDetails({ signal }: { signal: RecordData }) {
  return <div className="signal-detail"><SignalSummary record={signal} title={signal.title} summary={signal.description} /></div>
}
