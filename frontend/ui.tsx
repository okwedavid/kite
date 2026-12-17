import type { ReactNode } from 'react'
import { AlertCircle, ArrowDownRight, ArrowUpRight, Inbox, LoaderCircle } from 'lucide-react'
import { asRecord, categories, dateLabel, label, pretty, safeLink, type RecordData } from './api'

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
    const classification = record.kind === 'classification'
    const probability = asRecord(record.details).model_probability
    const fields = classification && typeof probability === 'number' ? { ...record, details: { ...asRecord(record.details), model_probability: `${(probability * 100).toFixed(1)}%` } } : record
    return <article className="record-card" key={index} id={targetId} tabIndex={targetId ? -1 : undefined} aria-label={targetId ? label(title, 'Evidence') : undefined}><ArrowDownRight size={17} /><div>{title != null && <h3>{label(title)}</h3>}{summary != null && <p>{label(summary)}</p>}{record.status != null && <Status value={record.status} />}{record.demo === true && <span className="synthetic-tag">Synthetic</span>}{classification && <p>This is a category prediction, not event verification or a future forecast.</p>}{Object.keys(record).length ? <DetailFields record={fields} omit={['title', 'name', 'label', 'step', 'type', 'tool', 'status', 'statement', 'description', 'summary', 'message', 'detail', 'demo', ...(referenceTarget ? ['evidence_ids'] : [])]} /> : <p>{label(item)}</p>}
      {references.length > 0 && <div className="references"><span>Evidence IDs</span><ul>{[...new Set(references)].map(id => {
        const target = referenceTarget?.(id)
        return <li key={id}>{target ? <button className="reference-link" type="button" aria-controls={target} onClick={() => document.getElementById(target)?.focus()}>{id}</button> : <span>{id} (not in this brief)</span>}</li>
      })}</ul></div>}</div></article>
  })}</div>
}
export function SignalDetails({ signal }: { signal: RecordData }) {
  const link = safeLink(signal.source_url)
  return <div className="signal-detail"><div className="flex flex-wrap gap-2"><Category value={signal.category} /><Status value={signal.status} />{signal.demo === true && <span className="category">Demo</span>}</div><h3>{label(signal.title, 'Untitled signal')}</h3><p>{label(signal.description, 'No description provided.')}</p><dl className="facts"><div><dt>Location</dt><dd>{label(signal.location)}</dd></div><div><dt>Precision</dt><dd>{label(signal.precision)}</dd></div><div><dt>Observed</dt><dd>{dateLabel(signal.observed_at)}</dd></div><div><dt>Retrieved</dt><dd>{dateLabel(signal.retrieved_at)}</dd></div><div><dt>Source</dt><dd>{link ? <a href={link} target="_blank" rel="noreferrer">{label(signal.source, 'Open source')} <ArrowUpRight size={14} /></a> : label(signal.source)}</dd></div></dl></div>
}
