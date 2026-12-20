import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { flushSync } from 'react-dom'
import { ArrowRight, BookOpen, Crosshair, ListFilter, MessageCircle, Plus, Radar, Search, ShieldCheck, SlidersHorizontal, Sparkles } from 'lucide-react'
import { api, asRecord, dateLabel, label, queryString, regionalCenter, safeLink, useApi, type Listing, type RecordData, type Signal } from './api'
import { Chat } from './chat'
import { Category, CategoryOptions, DetailFields, PageIntro, Pager, Panel, RecordCards, SignalDetails, State, Status } from './ui'

const limit = 12
const initialFilters = { q: '', category: '', location: '', since: '', until: '' }
const localIso = (value: string) => value ? new Date(value).toISOString() : ''
function errorText(error: unknown) { return error instanceof Error ? error.message : 'Request failed. Please try again.' }

export function Stream({ signalId = '' }: { signalId?: string } = {}) {
  const [requested, setRequested] = useState(signalId)
  const [draft, setDraft] = useState(initialFilters)
  const [filters, setFilters] = useState(initialFilters)
  const pageSize = 5
  const [selection, setSelection] = useState<Signal>()
  const [validation, setValidation] = useState('')
  const [additional, setAdditional] = useState<{ items: Signal[]; next: number; total: number }>()
  const [loadState, setLoadState] = useState<{ pending?: boolean; error?: string }>({})
  const activeLoad = useRef<AbortController>(null)
  useEffect(() => () => activeLoad.current?.abort(), [])
  const params = { ...filters, since: localIso(filters.since), until: localIso(filters.until), limit: pageSize }
  const list = useApi<Listing<Signal>>(`/signals${queryString({ ...params, offset: 0 })}`)
  const visible = [...new Map([...(list.data?.items ?? []), ...(additional?.items ?? [])].map(signal => [String(signal.id), signal])).values()]
  const next = additional?.next ?? list.data?.items.length ?? 0
  const total = additional?.total ?? list.data?.total ?? 0

  function resetPages() {
    activeLoad.current?.abort(); activeLoad.current = null
    setAdditional(undefined); setLoadState({})
  }

  async function loadMore() {
    if (activeLoad.current || next >= total) return
    const controller = new AbortController()
    activeLoad.current = controller
    setLoadState({ pending: true })
    try {
      const page = await api<Listing<Signal>>(`/signals${queryString({ ...params, offset: next })}`, { signal: controller.signal })
      if (!controller.signal.aborted) {
        setAdditional(previous => ({ items: [...(previous?.items ?? []), ...page.items], next: page.items.length ? next + page.items.length : page.total, total: page.total }))
        setLoadState({})
      }
    } catch (error) {
      if (!controller.signal.aborted) setLoadState({ error: errorText(error) })
    } finally {
      if (activeLoad.current === controller) activeLoad.current = null
    }
  }
  const activeId = selection?.id ?? requested
  const detail = useApi<Signal>(activeId ? `/signals/${encodeURIComponent(activeId)}` : null)
  const activeSignal = detail.data ?? selection
  function apply(event: FormEvent) {
    event.preventDefault()
    if (draft.since && draft.until && draft.since > draft.until) return setValidation('Start time must be before end time.')
    setValidation(''); resetPages(); setSelection(undefined); setRequested(''); setFilters(draft)
  }
  return <><PageIntro index="02" kicker="SIGNAL MONITORING" title="Signal Stream">Review incoming observations, filter the feed, and open individual signals for investigation.</PageIntro>
    <Panel title="Filter signals" subtitle="Narrow the feed by keyword, place, category or observation time." action={<ListFilter size={19} />}><form className="filters" onSubmit={apply}>
      <label>Keyword<input type="search" value={draft.q} onChange={e => setDraft({ ...draft, q: e.target.value })} placeholder="Search observations" /></label>
      <label>Category<select value={draft.category} onChange={e => setDraft({ ...draft, category: e.target.value })}><CategoryOptions all /></select></label>
      <label>Location<input value={draft.location} onChange={e => setDraft({ ...draft, location: e.target.value })} placeholder="City, district or region" /></label>
      <label>Since<input type="datetime-local" value={draft.since} onChange={e => setDraft({ ...draft, since: e.target.value })} /></label>
      <label>Until<input type="datetime-local" value={draft.until} onChange={e => setDraft({ ...draft, until: e.target.value })} /></label>
      <div className="form-actions"><button className="button primary"><Search size={16} /> Apply filters</button><button className="button" type="button" onClick={() => { setDraft(initialFilters); setFilters(initialFilters); resetPages(); setValidation(''); setSelection(undefined); setRequested('') }}>Reset</button></div>
    </form>{validation && <p className="inline-error" role="alert">{validation}</p>}</Panel>
    <div className="split"><Panel title="Incoming signals" subtitle={list.data ? `${visible.length} shown · ${total} matching signals` : 'Observation feed'}>
      <State {...list} retry={list.reload} empty={list.data?.items.length === 0 ? 'No signals match these filters.' : undefined}><div className="rows">{visible.map(signal => <button className="data-row" key={signal.id} aria-pressed={String(activeId) === String(signal.id)} onClick={() => setSelection(signal)}><div><strong>{signal.title}</strong><small>{signal.location} · {dateLabel(signal.observed_at)}</small></div><Category value={signal.category} /><ArrowRight size={16} /></button>)}</div>{list.data && <div className="signal-more">{loadState.error && <p role="alert">{loadState.error}</p>}{next < total ? <button className="button small" type="button" disabled={loadState.pending} onClick={() => void loadMore()}>{loadState.pending ? 'Loading…' : loadState.error ? 'Retry loading signals' : 'View more'}</button> : <small>All matching signals shown.</small>}</div>}</State>
    </Panel><Panel title="Signal details" action={<Crosshair size={18} />}>{activeSignal && <SignalDetails signal={activeSignal} />}<State loading={detail.loading} error={detail.error} retry={detail.reload} empty={!activeId ? 'Select a signal to see its provenance.' : undefined}>{activeSignal && <div className="signal-actions"><a className="button primary" href={`#briefs?signal=${encodeURIComponent(activeId)}`}>Investigate signal <ArrowRight size={16} /></a><a className="button" href={`#chat?signal=${encodeURIComponent(activeId)}`}><MessageCircle size={16} aria-hidden="true" /> Ask about this signal</a></div>}</State></Panel></div></>
}

const percent = (value: unknown) => typeof value === 'number' ? `${(value * 100).toFixed(1)}%` : 'Not available'

function ModelEvaluation({ data }: { data?: RecordData }) {
  if (!data || !Object.keys(data).length) return <State empty="No evaluation data available." />
  const reportRows = Object.entries(asRecord(data.classification_report)).filter(([, value]) => Object.keys(asRecord(value)).length)
  const labels = Array.isArray(data.labels) ? data.labels.map(item => label(item)) : []
  const matrix = Array.isArray(data.confusion_matrix) ? data.confusion_matrix : []
  return <><div className="evaluation-head"><h3>{label(data.model, 'Model')}</h3><Status value={data.status} />{data.demo === true && <Category value="demo data" />}</div>
    <div className="stats model-stats"><div><span><small>ACCURACY</small><strong>{percent(data.accuracy)}</strong></span></div><div><span><small>MACRO F1</small><strong>{percent(data.macro_f1)}</strong></span></div><div><span><small>TRAIN / TEST SAMPLES</small><strong>{label(data.train_size)} / {label(data.test_size)}</strong></span></div></div>
    {labels.length > 0 && matrix.length === labels.length && <div className="matrix"><table><caption>Confusion matrix · actual class by predicted class</caption><thead><tr><th scope="col">Actual / predicted</th>{labels.map((item, i) => <th scope="col" key={i}>{item}</th>)}</tr></thead><tbody>{labels.map((item, i) => <tr key={i}><th scope="row">{item}</th>{labels.map((_, j) => <td key={j} className={i === j ? 'diagonal' : undefined}>{label(Array.isArray(matrix[i]) ? matrix[i][j] : undefined)}</td>)}</tr>)}</tbody></table></div>}
    {reportRows.length > 0 && <div className="matrix"><table><caption>Classification report · held-out test set</caption><thead><tr><th scope="col">Class or average</th><th scope="col">Precision</th><th scope="col">Recall</th><th scope="col">F1</th><th scope="col">Support</th></tr></thead><tbody>{reportRows.map(([name, value]) => { const row = asRecord(value); return <tr key={name}><th scope="row">{name}</th><td>{percent(row.precision)}</td><td>{percent(row.recall)}</td><td>{percent(row['f1-score'] ?? row.f1_score)}</td><td>{label(row.support)}</td></tr> })}</tbody></table></div>}
    <p className="analysis-note">These scores evaluate category predictions on a held-out dataset. {data.demo === true ? 'Synthetic evaluation does not establish real-world performance.' : 'They do not validate the scenario simulator.'}</p>
    <details className="source-registry"><summary>Evaluation metadata</summary><DetailFields record={data} omit={['model', 'status', 'demo', 'accuracy', 'macro_f1', 'train_size', 'test_size', 'labels', 'confusion_matrix', 'classification_report']} /></details></>
}

function AnomalyFindings({ records, analysisStatus }: { records: RecordData[]; analysisStatus?: string | null }) {
  const emptyText = analysisStatus === 'insufficient_data' ? 'Not enough comparable historical observations to assess anomalies.' : analysisStatus === 'ok' ? 'No anomalies met the detection criteria.' : 'No findings available.'
  return <><p className="analysis-note">Flags compare a completed observation window against historical counts in the same category and area. They are not forecasts or confirmed incidents. The score is a model statistic, not a probability.</p>
    {analysisStatus === 'truncated' && <p role="status" className="map-alert">The analysis limit was reached. Some observations could not be assessed.</p>}
    {!records.length ? <State empty={emptyText} /> : <div className="record-list">{records.map((item, i) => <article className="report" key={label(item.id, String(i))}><div className="flex flex-wrap gap-2"><Category value={item.category} />{item.demo === true && <Category value="synthetic" />}</div><h3>{label(item.location, 'Unknown location')}</h3><p>Observed <strong>{label(item.count)}</strong> signals versus a historical average of <strong>{label(item.historical_mean)}</strong> across {label(item.historical_windows)} windows.</p><dl className="facts"><div><dt>Window started</dt><dd>{dateLabel(item.window_start)}</dd></div><div><dt>Anomaly score</dt><dd>{label(item.score)}</dd></div></dl></article>)}</div>}
  </>
}

function Analytics() {
  const clusters = useApi<Listing>('/clusters')
  const anomalies = useApi<Listing>('/anomalies')
  const evaluation = useApi<RecordData>('/models/evaluation')
  return <><div className="tabular-grid">{[{ title: 'Spatial clusters', subtitle: 'Groups of related observations', data: clusters }, { title: 'Anomalies', subtitle: 'Observations flagged as unusual', data: anomalies }].map(({ title, subtitle, data }) => <Panel key={title} title={title} subtitle={data.data ? `${subtitle} · ${data.data.total ?? data.data.items?.length ?? 0} found` : subtitle} action={<Radar size={19} />}><State {...data} retry={data.reload}>{data === anomalies ? <AnomalyFindings records={anomalies.data?.items ?? []} analysisStatus={anomalies.headers?.get('X-KITE-Analysis-Status')} /> : <RecordCards value={data.data} empty="No clusters listed. Cluster coverage is unknown." />}</State></Panel>)}</div><Panel title="Model evaluation" subtitle="Metrics and validation notes returned by the service." action={<BookOpen size={19} />}><State {...evaluation} retry={evaluation.reload}><ModelEvaluation data={evaluation.data} /></State></Panel></>
}

export function ChatWorkspace({ signalId = '' }: { signalId?: string } = {}) {
  const [showAnalytics, setShowAnalytics] = useState(false)
  return <><PageIntro index="03" kicker="INTELLIGENCE Q&A" title="Chat">Ask about regional observations and follow citations back to the evidence.</PageIntro><Chat signal_id={signalId || undefined} />
    <details className="panel source-registry" onToggle={event => { if (event.currentTarget.open) setShowAnalytics(true) }}><summary>Explore raw analytics</summary>{showAnalytics && <Analytics />}</details></>
}

const ranges = [
  { key: 'signal_volume', title: 'Signal volume', min: 0, max: 100, step: 1, unit: ' signals' },
  { key: 'rainfall_mm', title: 'Rainfall', min: 0, max: 250, step: 1, unit: ' mm' },
  { key: 'road_availability', title: 'Road availability', min: 0, max: 1, step: 0.01, unit: '%' },
  { key: 'concentration', title: 'Concentration', min: 0, max: 1, step: 0.01, unit: '%' },
  { key: 'radius_km', title: 'Analysis radius', min: 1, max: 100, step: 1, unit: ' km' },
] as const
const defaults = { signal_volume: 20, rainfall_mm: 25, road_availability: 0.8, concentration: 0.35, radius_km: 10 }
function ScenarioSignalLinks({ value }: { value: unknown }) {
  const ids = Array.isArray(value) ? [...new Set(value.map(id => label(id, '')).filter(Boolean))] : []
  return ids.length > 0 ? <ul className="reference-list">{ids.map(id => <li key={id}><a className="reference-link" href={`#signals?signal=${encodeURIComponent(id)}`}>{id}</a></li>)}</ul> : null
}

function ScenarioExposure({ value }: { value: unknown }) {
  const exposure = asRecord(value)
  if (!Object.keys(exposure).length) return null
  const facilities = Array.isArray(exposure.facilities) ? exposure.facilities.map(asRecord) : []
  return <section><h3 className="subheading">Facility context</h3><p className="analysis-note">Mapped proximity does not establish exposure, capacity, or operational availability.</p>
    <DetailFields record={exposure} omit={['facilities']} />
    {facilities.length ? <div className="record-list">{facilities.map((facility, index) => {
      const id = label(facility.id, '')
      return <article className="report" key={id || index}><h4>{label(facility.title, id || 'Unnamed facility')}</h4>{facility.demo === true && <span className="synthetic-tag">Synthetic</span>}{id && <a className="reference-link" href={`#map?feature=${encodeURIComponent(id)}`}>View facility on Living Map</a>}
        <DetailFields record={facility} omit={['id', 'title', 'demo', 'nearby_signal_ids']} />
        {Array.isArray(facility.nearby_signal_ids) && facility.nearby_signal_ids.length > 0 && <div className="references"><span>Nearby signals</span><ScenarioSignalLinks value={facility.nearby_signal_ids} /></div>}
      </article>
    })}</div> : <State empty="No mapped facility details returned. Coverage is unknown." />}
  </section>
}

function ScenarioResults({ result }: { result: RecordData }) {
  const baseline = asRecord(result.baseline)
  const scenario = asRecord(result.scenario)
  const rows = [{ key: 'index', title: 'Illustrative index' }, ...ranges.filter(range => range.key !== 'radius_km')]
  function measure(data: RecordData, key: string) {
    if (key === 'road_availability' || key === 'concentration') return percent(data[key])
    return key === 'rainfall_mm' && typeof data[key] === 'number' ? `${data[key]} mm` : label(data[key])
  }
  return <><h3 className="result-title">{label(result.label, 'Scenario comparison')}</h3><p className="analysis-note">The baseline uses nearby recent live observations and stated assumptions. The scenario applies your inputs to the same illustrative index; it does not predict future events.</p>
    <div className="matrix"><table><caption>Baseline vs scenario</caption><thead><tr><th scope="col">Measure</th><th scope="col">Baseline</th><th scope="col">Scenario</th></tr></thead><tbody>{rows.map(row => <tr key={row.key}><th scope="row">{row.title}</th><td>{measure(baseline, row.key)}</td><td>{measure(scenario, row.key)}</td></tr>)}</tbody></table></div>
    {typeof result.delta === 'number' && <p className="analysis-note">Index change: <strong>{result.delta > 0 ? '+' : ''}{result.delta} points</strong></p>}
    <h3 className="subheading">Limitations</h3><RecordCards value={result.limitations} empty="No limitations were returned." /><details className="source-registry"><summary>Baseline evidence and coordinates</summary>{Array.isArray(result.baseline_signal_ids) && result.baseline_signal_ids.length === 0 && <p className="analysis-note">No nearby live evidence was used.</p>}<ScenarioSignalLinks value={result.baseline_signal_ids} /><DetailFields record={result} omit={['label', 'baseline', 'scenario', 'limitations', 'delta', 'baseline_signal_ids', 'exposure']} /></details><ScenarioExposure value={result.exposure} /></>
}

export function Simulations() {
  const [input, setInput] = useState(defaults)
  const [result, setResult] = useState<RecordData>()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setError(''); setPending(true); setResult(undefined)
    try { setResult(await api('/simulations', { method: 'POST', body: JSON.stringify({ ...input, lat: Number(data.get('lat')), lon: Number(data.get('lon')) }) })) }
    catch (cause) { setError(errorText(cause)) } finally { setPending(false) }
  }
  const simulationId = label(result?.id, '')
  return <><PageIntro index="04" kicker="SCENARIO PLANNING" title="What-If Studio">Compare a hypothetical scenario against its baseline. Results are planning aids, not forecasts.</PageIntro><div className="tabular-grid"><Panel title="Scenario inputs" subtitle="Adjust the conditions and coordinates. The default center is Port Harcourt." action={<SlidersHorizontal size={19} />}><form className="stack-form" onSubmit={submit}>
    {ranges.map(({ key, title, min, max, step, unit }) => <label key={key}><span className="range-label"><span>{title}</span><output>{unit === '%' ? Math.round(input[key] * 100) : input[key]}{unit}</output></span><input type="range" min={min} max={max} step={step} value={input[key]} onChange={event => setInput({ ...input, [key]: Number(event.target.value) })} /></label>)}
    <div className="field-pair"><label>Latitude<input name="lat" type="number" min="-90" max="90" step="any" required defaultValue={regionalCenter.lat} /></label><label>Longitude<input name="lon" type="number" min="-180" max="180" step="any" required defaultValue={regionalCenter.lon} /></label></div><button className="button primary" disabled={pending}><Sparkles size={17} /> Run simulation</button>
  </form></Panel><Panel title="Simulation results" subtitle="Compare outcomes and read the model limitations."><State loading={pending} error={error} empty={!result ? 'Run a simulation to compare results.' : undefined}>{result && <ScenarioResults result={result} />}</State></Panel></div>{simulationId && <Chat key={simulationId} simulation_id={simulationId} />}</>
}

function BriefContents({ brief }: { brief: RecordData }) {
  const [visible, setVisible] = useState(1)
  const evidenceId = useId()
  const assessment = asRecord(brief.assessment)
  const findings = assessment.findings ?? brief.findings
  const firstFinding = Array.isArray(findings) ? asRecord(findings[0]) : {}
  const summary = label(asRecord(brief.summary).text ?? brief.summary, label(firstFinding.statement, 'No summary was returned for this brief.'))
  const evidence = Array.isArray(brief.evidence) ? brief.evidence.map(asRecord) : []
  const signalId = label(brief.signal_id, '')
  const origin = evidence.find(item => asRecord(item.citation).role === 'origin') ?? evidence[0]
  const source = safeLink(origin?.source_url ?? asRecord(origin?.citation).source_url)
  const targetId = (index: number) => `${evidenceId}-${index}`
  function reveal(index: number, count: number) {
    if (visible <= index) flushSync(() => setVisible(Math.max(index + 1, count)))
    document.getElementById(targetId(index))?.focus()
  }
  function recordsWithReferences(records: unknown, empty: string) {
    if (!Array.isArray(records) || !records.length) return <RecordCards value={records} empty={empty} />
    return <div className="record-list">{records.map((item, index) => {
      const { evidence_ids, ...record } = asRecord(item)
      const ids = Array.isArray(evidence_ids) ? [...new Set(evidence_ids.map(id => label(id, '')).filter(Boolean))] : []
      return <div key={index}><RecordCards value={[Object.keys(record).length ? record : item]} empty={empty} />
        {ids.length > 0 && <div className="references"><span>Evidence references</span><ul>{ids.map(id => {
          const target = evidence.findIndex(entry => label(entry.id, '') === id)
          return <li key={id}>{target >= 0 ? <button className="reference-link" type="button" onClick={() => reveal(target, target + 1)}>{id}</button> : <span>{id} (not in this brief)</span>}</li>
        })}</ul></div>}
      </div>
    })}</div>
  }
  return <div className="investigation brief-evidence"><div className="flex flex-wrap gap-2"><Category value={brief.category} /><Status value={brief.status} /></div><h3 className="result-title">{label(brief.title, 'Untitled brief')}</h3>
    <section><h3>Summary</h3><p className="brief-summary">{summary}</p>
      <div className="signal-actions">{signalId && <a className="reference-link" href={`#signals?signal=${encodeURIComponent(signalId)}`}>View original signal</a>}{source && <a className="reference-link" href={source} target="_blank" rel="noreferrer">Open original source</a>}</div>
      {brief.demo === true && <p className="analysis-note">Synthetic demonstration; these are not real events.</p>}
    </section>
    <section><h3>Evidence</h3><div className="record-list" id={evidenceId}>{evidence.length ? evidence.slice(0, visible).map((item, index) => <RecordCards key={index} value={[item]} empty="No evidence returned." anchorId={() => targetId(index)} />) : <State empty="No evidence returned." />}</div></section>
    {visible < evidence.length && <button className="button small" type="button" aria-controls={evidenceId} onClick={() => reveal(visible, visible + 3)}>View more evidence ({evidence.length - visible})</button>}
    <details className="source-registry"><summary>Investigation trace</summary>{recordsWithReferences(brief.trace, 'No trace returned.')}
      {findings != null && <><h3 className="subheading">Findings</h3>{recordsWithReferences(findings, 'No findings returned.')}</>}
      <DetailFields record={assessment} omit={['findings']} /><DetailFields record={brief} omit={['title', 'status', 'category', 'evidence', 'trace', 'findings', 'assessment', 'summary']} />
    </details>
  </div>
}

export function Briefs({ signalId }: { signalId: string }) {
  const [offset, setOffset] = useState(0)
  const list = useApi<Listing>(`/briefs${queryString({ limit, offset })}`)
  const signals = useApi<Listing<Signal>>('/signals?limit=25')
  const [selected, setSelected] = useState('')
  const [generated, setGenerated] = useState<RecordData>()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const detail = useApi<RecordData>(selected ? `/briefs/${encodeURIComponent(selected)}` : null)
  const brief = detail.data ?? generated
  const briefId = label(brief?.id, '')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const id = String(new FormData(event.currentTarget).get('signal_id') ?? '').trim()
    if (!id) { setError('Enter a signal ID.'); return }
    setPending(true); setError('')
    try {
      const result = await api<RecordData>('/investigations', { method: 'POST', body: JSON.stringify({ signal_id: signals.data?.items.find(signal => String(signal.id) === id)?.id ?? id }) })
      setGenerated(result); setSelected(label(result.id, '')); setOffset(0); list.reload()
    } catch (cause) { setError(errorText(cause)) } finally { setPending(false) }
  }
  return <><PageIntro index="05" kicker="EVIDENCE & TRACEABILITY" title="Intelligence Brief">Generate an investigation from a signal, then review its evidence and trace before drawing conclusions.</PageIntro>
    <Panel title="Generate investigation" subtitle="Choose a recent signal ID or enter a known ID."><form className="filters" onSubmit={submit}><label>Signal ID<input name="signal_id" list="brief-signals" defaultValue={signalId} required placeholder="Signal ID" /></label><datalist id="brief-signals">{signals.data?.items.map(signal => <option value={signal.id} key={signal.id}>{signal.title}</option>)}</datalist><button className="button primary" disabled={pending}><Sparkles size={16} />{pending ? 'Generating…' : 'Generate brief'}</button></form>{error && <p role="alert" className="inline-error">{error}</p>}</Panel>
    <div className="split brief-split"><Panel title="Brief library"><State {...list} retry={list.reload} empty={list.data?.items.length === 0 ? 'No briefs yet.' : undefined}><div className="rows">{list.data?.items.map(item => <button className="data-row" key={label(item.id)} aria-pressed={selected === label(item.id)} onClick={() => { setGenerated(undefined); setSelected(label(item.id, '')) }}><div><strong>{label(item.title, 'Untitled brief')}</strong><small>{label(item.area, 'Area not specified')}</small></div><ArrowRight size={16} /></button>)}</div>{list.data && <Pager limit={limit} offset={offset} total={list.data.total} change={setOffset} />}</State></Panel>
    <div><Panel title="Investigation details"><State loading={!brief && detail.loading} error={!brief ? detail.error : undefined} retry={detail.reload} empty={!brief && !selected ? 'Select or generate a brief to review it.' : undefined}>{brief && <BriefContents key={briefId} brief={brief} />}</State></Panel>{briefId && <Chat key={briefId} brief_id={briefId} />}</div></div></>
}

function ReportReview({ report, onReviewed }: { report: RecordData; onReviewed: (updated: RecordData) => void }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    const token = String(fields.get('token') ?? '').trim()
    if (!token) { setError('An admin token is required.'); return }
    const note = String(fields.get('note') ?? '').trim()
    form.reset()
    setPending(true); setError('')
    try {
      const updated = await api<RecordData>(`/reports/${encodeURIComponent(label(report.id))}`, { method: 'PATCH', headers: { Authorization: `Bearer ${token}` }, body: JSON.stringify({ status: fields.get('status'), ...(note ? { review_note: note } : {}) }) })
      onReviewed(updated)
    } catch (cause) { setError(errorText(cause)) } finally { setPending(false) }
  }
  return <details><summary>Admin verification</summary><form className="stack-form review-form" onSubmit={review} autoComplete="off">
    <label>Verification status<select name="status" defaultValue={label(report.status, 'UNVERIFIED')}><option>UNVERIFIED</option><option>VERIFIED</option><option>REJECTED</option></select></label>
    <label>Review note (optional)<textarea name="note" rows={2} maxLength={1000} /></label>
    <label>Admin token<input name="token" type="password" autoComplete="off" required /></label><button type="submit" className="button small" disabled={pending}>{pending ? 'Saving…' : 'Save verification'}</button>{error && <p className="inline-error" role="alert">{error}</p>}
  </form></details>
}

export function Community() {
  const [offset, setOffset] = useState(0)
  const reports = useApi<Listing>(`/reports${queryString({ limit, offset })}`)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    const get = (key: string) => String(fields.get(key) ?? '').trim()
    const payload: RecordData = { description: get('description'), location: get('location'), category: get('category'), observed_at: localIso(get('observed_at')) }
    if (!payload.description || !payload.location) { setError('Enter a description and location.'); return }
    if (Boolean(get('lat')) !== Boolean(get('lon'))) { setError('Enter both coordinates or leave both blank.'); return }
    if (get('supporting_info')) payload.supporting_info = get('supporting_info')
    if (get('lat')) { payload.lat = Number(get('lat')); payload.lon = Number(get('lon')) }
    setPending(true); setError(''); setNotice('')
    try {
      const result = asRecord(await api('/reports', { method: 'POST', body: JSON.stringify(payload) }))
      setNotice(result.status ? `Report submitted. Verification: ${label(result.status).toUpperCase()}.` : 'Report submitted for verification.')
      form.reset(); setOffset(0); reports.reload()
    } catch (cause) { setError(errorText(cause)) } finally { setPending(false) }
  }
  return <><PageIntro index="06" kicker="COMMUNITY OBSERVATIONS" title="Community Pulse">Share what you observed and follow the verification status of submitted reports.</PageIntro><div className="tabular-grid"><Panel title="Submit an observation" subtitle="Report firsthand observations. Avoid personal or sensitive details." action={<Plus size={20} />}><form onSubmit={submit} className="stack-form">
    <label>Description<textarea name="description" required rows={4} placeholder="What did you observe?" /></label><div className="field-pair"><label>Category<select name="category"><CategoryOptions /></select></label><label>Location<input name="location" required placeholder="Public place or area" /></label></div><label>Observed at<input type="datetime-local" name="observed_at" required /></label><label>Supporting information (optional)<textarea name="supporting_info" rows={2} placeholder="Public source or relevant context" /></label><div className="field-pair"><label>Latitude (optional)<input name="lat" type="number" min="-90" max="90" step="any" /></label><label>Longitude (optional)<input name="lon" type="number" min="-180" max="180" step="any" /></label></div><button className="button primary" disabled={pending}><Plus size={17} />{pending ? 'Submitting…' : 'Submit report'}</button>{error && <p role="alert" className="inline-error">{error}</p>}{notice && <p className="notice" role="status">{notice}</p>}
  </form></Panel><Panel title="Verification reports" subtitle="Status is assigned by the reporting service." action={<ShieldCheck size={20} />}><State {...reports} retry={reports.reload} empty={reports.data?.items.length === 0 ? 'No reports have been submitted.' : undefined}><div className="record-list">{reports.data?.items.map(item => <article className="report" key={label(item.id)}><div className="flex flex-wrap gap-2"><Category value={item.category} /><Status value={item.status} /></div><h3>{label(item.location, 'Unknown location')}</h3><p>{label(item.description)}</p><small>Observed {dateLabel(item.observed_at)}</small>{(item.supporting_info != null || item.reviewed_at != null || item.review_note != null) && <details><summary>Report context</summary><DetailFields record={{ supporting_info: item.supporting_info, reviewed_at: item.reviewed_at, review_note: item.review_note }} /></details>}{item.id != null && <ReportReview report={item} onReviewed={updated => { setNotice(`Report verification updated: ${label(updated.status)}.`); reports.reload() }} />}</article>)}</div>{reports.data && <Pager offset={offset} total={reports.data.total} limit={limit} change={setOffset} />}</State></Panel></div></>
}
