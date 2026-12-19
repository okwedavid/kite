import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight, Clock3, Crosshair, Database, Layers3, MapPin, RefreshCw } from 'lucide-react'
import type { FeatureCollection, Feature, Geometry, Point } from 'geojson'
import maplibre, { type ExpressionSpecification, type GeoJSONSource, type LngLatBoundsLike } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { api, categories, dateLabel, label, queryString, regionalCenter, safeLink, useApi, type Listing, type Signal } from './api'
import { Category, PageIntro, Pager, Panel, SignalDetails, State, Status } from './ui'
import './map.css'

const Ambient = lazy(() => import('./visual'))
const kinds = ['signal', 'facility', 'road', 'cluster'] as const
const colors = { signal: '#52e1b0', facility: '#80bfff', road: '#899e99', cluster: '#ffcb78' }
const syntheticColor = '#d6b6fe'
const emptyMap: FeatureCollection = { type: 'FeatureCollection', features: [] }
const basemap = { type: 'raster' as const, tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, maxzoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' }
const listingLimit = 25
const fallbackLimit = 50
const week = 7 * 24 * 60 * 60 * 1000
const signature = (feature: Feature) => `${feature.properties?.kind}:${feature.properties?.id ?? feature.id ?? feature.properties?.title}`
function pointCoordinates(lon: unknown, lat: unknown): [number, number] | undefined {
  if (typeof lat === 'number' && typeof lon === 'number' && Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) return [lon, lat]
}
const titleCase = (value: string) => value[0].toUpperCase() + value.slice(1)
type MapCategory = typeof categories[number]

function useReportingVolume(since: string, until: string) {
  const [result, setResult] = useState<{ until: string; totals: Partial<Record<MapCategory, number>> }>()
  useEffect(() => {
    const controller = new AbortController()
    const requests = categories.map(async category => {
      const { total } = await api<Listing<Signal>>(`/signals${queryString({ category, since, until, limit: 1 })}`, { signal: controller.signal })
      if (!Number.isSafeInteger(total) || total < 0) throw new Error('Reporting total unavailable')
      return [category, total] as const
    })
    void Promise.allSettled(requests).then(results => {
      if (!controller.signal.aborted) setResult({ until, totals: Object.fromEntries(results.flatMap(item => item.status === 'fulfilled' ? [item.value] : [])) })
    })
    return () => controller.abort()
  }, [since, until])
  return result?.until === until ? result.totals : undefined
}

function ReportingVolume({ selected, onSelect, since, until }: { selected: MapCategory | ''; onSelect: (category: MapCategory | '') => void; since: string; until: string }) {
  const totals = useReportingVolume(since, until)
  const max = Math.max(1, ...Object.values(totals ?? {}))
  return <section className="panel map-activity" aria-labelledby="map-activity-title">
    <header className="panel-head"><div><h2 id="map-activity-title">Reporting volume by category</h2><p>Observed in the last 7 days: <time dateTime={since}>{dateLabel(since)}</time> to <time dateTime={until}>{dateLabel(until)}</time> (local time).</p></div>
      <button className="button small" aria-pressed={!selected} onClick={() => onSelect('')}>All categories</button></header>
    <p className="map-activity-note">Counts are published signals, not confirmed incidents or incident severity. They include reports without map locations and synthetic signals when enabled. Bars compare available counts.</p>
    <ul className="map-category-grid" aria-label="Filter by reporting category" aria-busy={!totals}>{categories.map(category => {
      const total = totals?.[category]
      return <li key={category}><button className="map-category" type="button" aria-pressed={selected === category} onClick={() => onSelect(category)}><span><strong>{titleCase(category)}</strong><small>{total === undefined ? totals ? 'Unavailable' : 'Loading…' : `${total.toLocaleString()} ${total === 1 ? 'report' : 'reports'}`}</small></span><span className="map-volume-track" aria-hidden="true"><span style={{ width: `${(total ?? 0) / max * 100}%` }} /></span></button></li>
    })}</ul>
  </section>
}
export function toFeatureCollection(value: unknown): FeatureCollection | undefined {
  if (!value || typeof value !== 'object' || !('type' in value) || value.type !== 'FeatureCollection' || !('features' in value) || !Array.isArray(value.features)) return undefined
  return { type: 'FeatureCollection', features: value.features.filter(feature => feature?.type === 'Feature' && feature.geometry && typeof feature.geometry.type === 'string' && (feature.properties?.kind !== 'signal' || feature.properties?.precision !== 'unknown')) }
}
export function fromSignals(items: Signal[]): FeatureCollection {
  return { type: 'FeatureCollection', features: items.flatMap(signal => {
    const coordinates = pointCoordinates(signal.lon, signal.lat)
    if (signal.precision === 'unknown' || !coordinates) return []
    return [{ type: 'Feature' as const, geometry: { type: 'Point' as const, coordinates }, properties: { kind: 'signal', id: signal.id, title: signal.title, precision: signal.precision, ...(signal.demo === true ? { demo: true } : {}) } }]
  }) }
}
function visitPositions(geometry: Geometry, visit: (position: [number, number]) => void) {
  if (geometry.type === 'GeometryCollection') { geometry.geometries.forEach(item => visitPositions(item, visit)); return }
  function walk(values: unknown) {
    if (!Array.isArray(values)) return
    const position = pointCoordinates(values[0], values[1])
    if (position) visit(position)
    else values.forEach(walk)
  }
  walk(geometry.coordinates)
}
function frame(map: maplibre.Map, features: Feature[]) {
  const bounds = new maplibre.LngLatBounds()
  features.forEach(feature => visitPositions(feature.geometry, position => bounds.extend(position)))
  if (!bounds.isEmpty()) map.fitBounds(bounds as LngLatBoundsLike, { padding: 58, maxZoom: 13, duration: 0 })
}
function StaticMap({ features, selected }: { features: Feature[]; selected?: Feature }) {
  let west = Infinity, south = Infinity, east = -Infinity, north = -Infinity
  features.forEach(feature => visitPositions(feature.geometry, ([lon, lat]) => {
    west = Math.min(west, lon); east = Math.max(east, lon); south = Math.min(south, lat); north = Math.max(north, lat)
  }))
  if (!Number.isFinite(west)) return null
  const longitudeScale = Math.max(0.01, Math.cos((north + south) * Math.PI / 360))
  const scale = Math.min(660 / Math.max(0.004, (east - west) * longitudeScale), 330 / Math.max(0.004, north - south))
  const project = ([lon, lat]: number[]) => [360 + (lon - (west + east) / 2) * scale * longitudeScale, 195 - (lat - (south + north) / 2) * scale]
  const line = (positions: number[][]) => positions.map(point => project(point).join(',')).join(' ')
  return <svg className="map-static" viewBox="0 0 720 420" role="img" aria-label="Static map of available observation layers">{features.map((feature, index) => {
    const { geometry, properties } = feature
    const kind = properties?.kind as typeof kinds[number]
    const color = properties?.demo === true ? syntheticColor : colors[kind] ?? colors.signal
    const key = `${signature(feature)}:${index}`
    const strokeWidth = selected && signature(selected) === signature(feature) ? 4 : 2
    if (geometry.type === 'Point' && pointCoordinates(geometry.coordinates[0], geometry.coordinates[1])) {
      const [cx, cy] = project(geometry.coordinates)
      const approximate = kind === 'signal' && properties?.precision === 'area'
      return <circle key={key} cx={cx} cy={cy} r={approximate || kind === 'cluster' ? 9 : 5} fill={approximate ? 'none' : color} stroke={approximate ? color : '#0c221c'} strokeWidth={strokeWidth} />
    }
    if (geometry.type === 'LineString') return <polyline key={key} points={line(geometry.coordinates)} fill="none" stroke={color} strokeWidth={strokeWidth} />
    if (geometry.type === 'Polygon') return <path key={key} d={geometry.coordinates.map(ring => `M${line(ring)}Z`).join(' ')} fill={color} fillRule="evenodd" fillOpacity={0.25} stroke={color} strokeWidth={strokeWidth} />
    return null
  })}</svg>
}
function MapCanvas({ data, selected, onSelect }: { data: FeatureCollection; selected?: Feature; onSelect: (feature: Feature) => void }) {
  const node = useRef<HTMLDivElement>(null)
  const instance = useRef<maplibre.Map>(null)
  const current = useRef(data)
  const focused = useRef(selected)
  const select = useRef(onSelect)
  const [unavailable, setUnavailable] = useState(false)
  const [tilesFailed, setTilesFailed] = useState(false)
  useEffect(() => { select.current = onSelect }, [onSelect])
  useEffect(() => {
    current.current = data
    const map = instance.current
    const source = map?.getSource<GeoJSONSource>('observations')
    if (map && source) { source.setData(data); frame(map, data.features) }
  }, [data])
  useEffect(() => {
    focused.current = selected
    if (!selected || !instance.current?.getSource('observations')) return
    frame(instance.current, [selected])
  }, [selected])
  useEffect(() => {
    if (!node.current) return
    let map: maplibre.Map | undefined
    try {
      map = new maplibre.Map({ container: node.current, style: { version: 8, sources: {}, layers: [] }, center: [regionalCenter.lon, regionalCenter.lat], zoom: 11.5, attributionControl: false, cooperativeGestures: true, renderWorldCopies: false, refreshExpiredTiles: true })
      const active = map
      instance.current = active
      active.addControl(new maplibre.NavigationControl({ showCompass: false }), 'top-right')
      active.addControl(new maplibre.AttributionControl({ compact: true }), 'bottom-right')
      active.on('error', () => setTilesFailed(true))
      active.on('load', () => {
        active.addSource('observations', { type: 'geojson', data: current.current })
        active.addLayer({ id: 'areas', type: 'fill', source: 'observations', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': ['case', ['==', ['get', 'demo'], true], syntheticColor, colors.facility], 'fill-opacity': 0.35 } })
        active.addLayer({ id: 'roads', type: 'line', source: 'observations', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': ['case', ['==', ['get', 'demo'], true], syntheticColor, colors.road], 'line-width': 2.5 } })
        const approximate: ExpressionSpecification = ['all', ['==', ['get', 'kind'], 'signal'], ['==', ['get', 'precision'], 'area']]
        active.addLayer({ id: 'markers', type: 'circle', source: 'observations', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': ['case', approximate, 10, ['match', ['get', 'kind'], 'cluster', 9, 6]], 'circle-opacity': ['case', approximate, 0.18, 1], 'circle-color': ['match', ['get', 'kind'], 'cluster', colors.cluster, 'facility', colors.facility, 'road', colors.road, colors.signal], 'circle-stroke-color': ['case', ['==', ['get', 'demo'], true], syntheticColor, approximate, colors.signal, '#0c221c'], 'circle-stroke-width': 2 } })
        active.addSource('osm', basemap)
        active.addLayer({ id: 'osm', type: 'raster', source: 'osm', paint: { 'raster-saturation': -0.86, 'raster-brightness-min': 0.04, 'raster-brightness-max': 0.58, 'raster-contrast': 0.2 } }, 'areas')
        frame(active, focused.current ? [focused.current] : current.current.features)
        active.on('click', event => {
          const hit = active.queryRenderedFeatures(event.point, { layers: ['markers', 'roads', 'areas'] })[0]
          if (hit) select.current(current.current.features.find(feature => signature(feature) === signature(hit)) ?? hit)
        })
      })
    } catch { setUnavailable(true) }
    return () => { map?.remove(); instance.current = null }
  }, [])
  return <><div className="map-canvas" ref={node} aria-label="Interactive observation map" aria-hidden={unavailable} />{unavailable && <><StaticMap features={data.features} selected={selected} /><div className="map-message" role="status">Interactive map unavailable. Browse features in the list.</div></>}{!unavailable && tilesFailed && <div className="map-message" role="status">Basemap may be unavailable. Observation layers are separate.</div>}</>
}

function FeatureDetails({ feature }: { feature: Feature }) {
  const props = feature.properties
  const source = safeLink(props?.source_url)
  const infrastructure = props?.kind === 'road' || props?.kind === 'facility'
  return <><h3>{label(props?.title, 'Unnamed feature')}</h3>{props?.demo === true && <span className="synthetic-tag">Synthetic</span>}
    <p>{label(props?.kind)} · Precision: {label(props?.precision)}</p>
    {feature.geometry.type === 'Point' && props?.precision === 'point' && <p>{(feature.geometry as Point).coordinates.slice(0, 2).map(number => number.toFixed(3)).join(', ')} (lon, lat)</p>}
    {(infrastructure || props?.source != null || source || props?.retrieved_at != null) && <dl className="facts"><div><dt>Source</dt><dd>{source ? <a href={source} target="_blank" rel="noreferrer">{label(props?.source, 'Open source')}</a> : label(props?.source, 'Not available')}</dd></div><div><dt>Retrieved</dt><dd>{dateLabel(props?.retrieved_at)}</dd></div></dl>}</>
}

function ReportRows({ items, plotted, selected, onSelect }: { items: Signal[]; plotted: Map<string, Feature>; selected: string; onSelect: (report: Signal) => void }) {
  const groups = { mapped: items.filter(item => plotted.has(label(item.id, ''))), unlocated: items.filter(item => !plotted.has(label(item.id, ''))) }
  return <div className="map-report-groups">{(['mapped', 'unlocated'] as const).map(group => <div key={group}>
    <h3>{group === 'mapped' ? 'Map locations' : 'No mappable location'} <span>({groups[group].length} on this page)</span></h3>
    {groups[group].length > 0 && <div className="rows feature-list">{groups[group].map(report => <button key={report.id} className="data-row" aria-pressed={label(report.id, '') === selected} onClick={() => onSelect(report)}><div><strong>{label(report.title, 'Untitled signal')}</strong><small>{label(report.location, 'Location not provided')} · {group === 'unlocated' ? 'Not plotted' : report.precision === 'area' ? 'Approximate area' : 'Map marker'}</small></div>{report.demo === true && <span className="synthetic-tag">Synthetic</span>}<ArrowRight size={16} /></button>)}</div>}
  </div>)}</div>
}

export default function LivingMap({ featureId = '' }: { featureId?: string } = {}) {
  const geo = useApi<unknown>('/map')
  const [windowEnd, setWindowEnd] = useState(() => Date.now())
  const since = new Date(windowEnd - week).toISOString()
  const until = new Date(windowEnd).toISOString()
  const signals = useApi<Listing<Signal>>(`/signals${queryString({ limit: fallbackLimit, since, until })}`)
  const sources = useApi<Listing>('/sources')
  const [picked, setPicked] = useState<Feature>()
  const [pickedReport, setPickedReport] = useState<Signal>()
  const [requested, setRequested] = useState(featureId)
  function setSelection(feature?: Feature, report?: Signal) { setRequested(''); setPicked(feature); setPickedReport(report) }
  const [layer, setLayer] = useState('all')
  const [category, setCategory] = useState<MapCategory | ''>('')
  const [offset, setOffset] = useState(0)
  const reports = useApi<Listing<Signal>>(category ? `/signals${queryString({ category, since, until, limit: listingLimit, offset })}` : null)
  const [updated, setUpdated] = useState<Date>()
  const mapData = useMemo(() => toFeatureCollection(geo.data), [geo.data])
  const fallback = !geo.loading && !mapData
  const fallbackData = useMemo(() => signals.data ? fromSignals(signals.data.items) : emptyMap, [signals.data])
  const data = mapData ?? (fallback ? fallbackData : emptyMap)
  const reportFeatures = useMemo(() => reports.data ? fromSignals(reports.data.items) : emptyMap, [reports.data])
  const plottedReports = useMemo(() => new Map(reportFeatures.features.map(feature => [label(feature.properties?.id, ''), feature])), [reportFeatures])
  const visible = useMemo(() => {
    const features = category ? [...data.features.filter(item => item.properties?.kind !== 'signal' && (item.properties?.kind !== 'cluster' || item.properties.category === category)), ...reportFeatures.features] : data.features
    return layer === 'all' && !category ? data : { ...data, features: layer === 'all' ? features : features.filter(item => item.properties?.kind === layer) }
  }, [category, data, layer, reportFeatures])
  const selection = requested ? data.features.find(item => label(item.properties?.id ?? item.id, '') === requested && item.properties?.kind === 'facility') : picked
  const signalId = pickedReport ? label(pickedReport.id, '') : selection?.properties?.kind === 'signal' ? label(selection.properties.id ?? selection.id, '') : ''
  const signal = useApi<Signal>(signalId ? `/signals/${encodeURIComponent(signalId)}` : null)
  const detail = signal.data ?? pickedReport
  const latest = (signals.data?.items ?? []).reduce((max, item) => { const time = Date.parse(label(item.retrieved_at, '')); return Number.isFinite(time) ? Math.max(max, time) : max }, 0)
  useEffect(() => { if (geo.data) setUpdated(new Date()) }, [geo.data])
  function changeCategory(next: MapCategory | '') { setCategory(next); setOffset(0); setLayer('all'); setSelection() }
  function refresh() { setWindowEnd(Date.now()); setOffset(0); setPicked(undefined); setPickedReport(undefined); geo.reload(); sources.reload() }
  return <><PageIntro index="01" kicker="GEOSPATIAL OVERVIEW" title="Living Map" action={<button className="button" onClick={refresh} disabled={geo.loading}><RefreshCw size={16} /> Refresh data</button>}>Compare reporting activity, see which observations can be mapped, and inspect the evidence behind each signal.</PageIntro>
    <ReportingVolume selected={category} onSelect={changeCategory} since={since} until={until} />
    <div className="map-layout"><section className="panel map-panel" aria-labelledby="map-title"><header className="panel-head"><div><p className="eyebrow">REGIONAL VIEW</p><h2 id="map-title">Observation map</h2></div><span className="map-feed" data-fallback={fallback}><span /> {geo.loading ? 'CONNECTING' : fallback ? 'FALLBACK MODE' : 'GEOJSON FEED'}</span></header>
    <div className="map-stage"><Suspense fallback={null}><Ambient /></Suspense><MapCanvas data={visible} selected={selection} onSelect={setSelection} /><div className="map-stamp"><Crosshair size={14} /> KITE / FIELD VIEW</div></div>
    <div className="map-legend" role="group" aria-label="Map layer filters"><button className="legend-all" aria-pressed={layer === 'all'} onClick={() => { setLayer('all'); setSelection() }}><Layers3 size={15} /> All layers</button>{kinds.map(kind => <button key={kind} aria-pressed={layer === kind} onClick={() => { setLayer(kind); setSelection() }}><span style={{ backgroundColor: colors[kind] }} />{kind}</button>)}{visible.features.some(feature => feature.properties?.demo === true) && <span className="synthetic-tag">Purple marks synthetic features</span>}</div>
    {visible.features.some(feature => feature.properties?.kind === 'signal' && feature.properties.precision === 'area') && <p className="map-location-note">Outlined signal markers indicate approximate areas, not exact locations.</p>}
    <div className="map-meta"><span><Clock3 size={14} /> {updated && !fallback ? `Map fetched ${dateLabel(updated.toISOString())}` : 'Map freshness unavailable'}</span><span>Basemap: <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a></span></div>
    {fallback && <p className="map-alert" role="status">{category ? 'Map feed unavailable. Infrastructure layers may be missing.' : signals.data ? `Map feed unavailable. Showing geolocated signals from up to ${fallbackLimit} recent reports.` : 'Map feed unavailable. Signal locations could not be loaded yet.'}</p>}</section>
    <Panel title={category ? `${titleCase(category)} reports` : 'Field observations'} subtitle={category ? 'The map shows locations from this page where available. Reports without mappable locations are listed separately.' : 'Select a feature to inspect it.'} action={<MapPin size={20} />}>
      {(selection || pickedReport) && <div className="selection"><button className="button small" onClick={() => setSelection()}>Clear selection</button>{detail ? <SignalDetails signal={detail} /> : selection && <FeatureDetails feature={selection} />}<State loading={signal.loading && !detail} error={signal.error} retry={signal.reload} />{signalId && <a className="button primary small" href={`#briefs?signal=${encodeURIComponent(signalId)}`}>Investigate <ArrowRight size={15} /></a>}</div>}
      {requested && !selection && !geo.loading && !signals.loading && <p className="analysis-note" role="status">The linked facility is not in the current map feed.</p>}
      {category && <State loading={reports.loading} error={reports.error} retry={reports.reload} empty={!reports.data?.items.length ? 'No reports for this category in the selected window.' : undefined}>
        {reports.data && <><ReportRows items={reports.data.items} plotted={plottedReports} selected={signalId} onSelect={report => {
          if (layer !== 'all' && layer !== 'signal') setLayer('all')
          setSelection(plottedReports.get(label(report.id, '')), report)
        }} /><Pager offset={offset} limit={listingLimit} total={reports.data.total} change={next => { setOffset(next); setSelection() }} /></>}
      </State>}
      {(!category || (layer !== 'all' && layer !== 'signal')) && <State loading={geo.loading || (fallback && signals.loading)} error={fallback ? (category ? geo.error : signals.error) : undefined} retry={category ? geo.reload : signals.reload} empty={!visible.features.length ? layer === 'cluster' ? 'No clusters listed. Cluster coverage is unknown.' : 'No features available for this layer.' : undefined}><div className="rows feature-list">{visible.features.map((item, index) => <button key={`${signature(item)}:${index}`} className="data-row" aria-pressed={selection ? signature(item) === signature(selection) : false} onClick={() => setSelection(item)}><div><strong>{label(item.properties?.title, 'Unnamed feature')}</strong><small>{label(item.properties?.kind, 'Feature')} · {label(item.properties?.precision, 'Precision unknown')}</small></div>{item.properties?.demo === true && <span className="synthetic-tag">Synthetic</span>}<ArrowRight size={16} /></button>)}</div></State>}
    </Panel></div>
    <div className="stats"><div><MapPin size={19} /><span><small>MAP FEATURES</small><strong>{geo.loading ? '—' : data.features.length}</strong></span></div><div><Database size={19} /><span><small>REGISTERED SOURCES</small><strong>{sources.data?.total ?? sources.data?.items?.length ?? '—'}</strong></span></div><div><Clock3 size={19} /><span><small>LATEST RETRIEVAL IN SIGNAL FEED</small><strong className="stat-time">{latest ? dateLabel(new Date(latest).toISOString()) : 'Not available'}</strong></span></div></div>
    <details className="source-registry"><summary>Source registry</summary><State {...sources} retry={sources.reload} empty={sources.data?.items.length === 0 ? 'No sources registered.' : undefined}><div className="source-grid">{sources.data?.items.map((source, index) => {
      const title = label(source.title ?? source.name ?? source.id, 'Unnamed source')
      const link = safeLink(source.url)
      return <article className="report" key={label(source.id, String(index))}><h3>{link ? <a href={link} target="_blank" rel="noreferrer">{title}</a> : title}</h3><div className="flex flex-wrap gap-2"><Status value={source.status} />{source.cached === true && <Category value="cached" />}{source.demo === true && <Category value="synthetic" />}</div><dl className="facts"><div><dt>Last successful retrieval</dt><dd>{dateLabel(source.last_success_at)}</dd></div><div><dt>Last attempt</dt><dd>{dateLabel(source.last_attempt_at)}</dd></div></dl>{source.error != null && <p>{label(source.error)}</p>}</article>
    })}</div></State></details>
  </>
}
