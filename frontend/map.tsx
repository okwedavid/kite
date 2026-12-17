import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight, Clock3, Crosshair, Database, Layers3, MapPin, RefreshCw } from 'lucide-react'
import type { FeatureCollection, Feature, Geometry, Point } from 'geojson'
import maplibre, { type GeoJSONSource, type LngLatBoundsLike } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { dateLabel, label, regionalCenter, safeLink, useApi, type Listing, type Signal } from './api'
import { Category, PageIntro, Panel, SignalDetails, State, Status } from './ui'

const Ambient = lazy(() => import('./visual'))
const kinds = ['signal', 'facility', 'road', 'cluster'] as const
const colors = { signal: '#52e1b0', facility: '#80bfff', road: '#899e99', cluster: '#ffcb78' }
const syntheticColor = '#d6b6fe'
const emptyMap: FeatureCollection = { type: 'FeatureCollection', features: [] }
const style = { version: 8 as const, sources: { osm: { type: 'raster' as const, tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, maxzoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' } }, layers: [{ id: 'osm', type: 'raster' as const, source: 'osm', paint: { 'raster-saturation': -0.86, 'raster-brightness-min': 0.04, 'raster-brightness-max': 0.58, 'raster-contrast': 0.2 } }] }
const signature = (feature: Feature) => `${feature.properties?.kind}:${feature.properties?.id ?? feature.id ?? feature.properties?.title}`
export function toFeatureCollection(value: unknown): FeatureCollection | undefined {
  if (!value || typeof value !== 'object' || !('type' in value) || value.type !== 'FeatureCollection' || !('features' in value) || !Array.isArray(value.features)) return undefined
  return { type: 'FeatureCollection', features: value.features.filter(feature => feature?.type === 'Feature' && feature.geometry && typeof feature.geometry.type === 'string') }
}
export function fromSignals(items: Signal[]): FeatureCollection {
  return { type: 'FeatureCollection', features: items.flatMap(signal => {
    const { lat, lon } = signal
    if (typeof lat !== 'number' || typeof lon !== 'number' || !Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return []
    return [{ type: 'Feature' as const, geometry: { type: 'Point' as const, coordinates: [lon, lat] }, properties: { kind: 'signal', id: signal.id, title: signal.title, precision: signal.precision, ...(signal.demo === true ? { demo: true } : {}) } }]
  }) }
}
function extendGeometry(bounds: maplibre.LngLatBounds, geometry: Geometry) {
  if (geometry.type === 'GeometryCollection') { geometry.geometries.forEach(item => extendGeometry(bounds, item)); return }
  function walk(values: unknown) {
    if (!Array.isArray(values)) return
    if (typeof values[0] === 'number' && typeof values[1] === 'number' && Number.isFinite(values[0]) && Number.isFinite(values[1]) && Math.abs(values[1]) <= 90) bounds.extend([values[0], values[1]])
    else values.forEach(walk)
  }
  walk(geometry.coordinates)
}
function frame(map: maplibre.Map, features: Feature[]) {
  const bounds = new maplibre.LngLatBounds()
  features.forEach(feature => extendGeometry(bounds, feature.geometry))
  if (!bounds.isEmpty()) map.fitBounds(bounds as LngLatBoundsLike, { padding: 58, maxZoom: 13, duration: 0 })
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
      map = new maplibre.Map({ container: node.current, style, center: [regionalCenter.lon, regionalCenter.lat], zoom: 11.5, attributionControl: false, cooperativeGestures: true, renderWorldCopies: false, refreshExpiredTiles: true })
      const active = map
      instance.current = active
      active.addControl(new maplibre.NavigationControl({ showCompass: false }), 'top-right')
      active.addControl(new maplibre.AttributionControl({ compact: true }), 'bottom-right')
      active.on('error', () => setTilesFailed(true))
      active.on('load', () => {
        active.addSource('observations', { type: 'geojson', data: current.current })
        active.addLayer({ id: 'areas', type: 'fill', source: 'observations', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': ['case', ['==', ['get', 'demo'], true], syntheticColor, colors.cluster], 'fill-opacity': 0.28 } })
        active.addLayer({ id: 'roads', type: 'line', source: 'observations', filter: ['==', ['geometry-type'], 'LineString'], paint: { 'line-color': ['case', ['==', ['get', 'demo'], true], syntheticColor, colors.road], 'line-width': 2.5 } })
        active.addLayer({ id: 'markers', type: 'circle', source: 'observations', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': ['match', ['get', 'kind'], 'cluster', 9, 6], 'circle-color': ['match', ['get', 'kind'], 'cluster', colors.cluster, 'facility', colors.facility, 'road', colors.road, colors.signal], 'circle-stroke-color': ['case', ['==', ['get', 'demo'], true], syntheticColor, '#0c221c'], 'circle-stroke-width': 2 } })
        frame(active, focused.current ? [focused.current] : current.current.features)
        active.on('click', event => {
          const hit = active.queryRenderedFeatures(event.point, { layers: ['markers', 'roads', 'areas'] })[0]
          if (hit) select.current(current.current.features.find(feature => signature(feature) === signature(hit)) ?? hit)
        })
      })
    } catch { setUnavailable(true) }
    return () => { map?.remove(); instance.current = null }
  }, [])
  return <><div className="map-canvas" ref={node} aria-label="Interactive observation map" />{unavailable && <div className="map-message" role="status">Interactive map unavailable. Browse features in the list.</div>}{!unavailable && tilesFailed && <div className="map-message" role="status">Basemap may be unavailable. Observation layers are separate.</div>}</>
}

function FeatureDetails({ feature }: { feature: Feature }) {
  const props = feature.properties
  const source = safeLink(props?.source_url)
  const infrastructure = props?.kind === 'road' || props?.kind === 'facility'
  return <><h3>{label(props?.title, 'Unnamed feature')}</h3>{props?.demo === true && <span className="synthetic-tag">Synthetic</span>}
    <p>{label(props?.kind)} · Precision: {label(props?.precision)}</p>
    {feature.geometry.type === 'Point' && <p>{(feature.geometry as Point).coordinates.slice(0, 2).map(number => number.toFixed(3)).join(', ')} (lon, lat)</p>}
    {(infrastructure || props?.source != null || source || props?.retrieved_at != null) && <dl className="facts"><div><dt>Source</dt><dd>{source ? <a href={source} target="_blank" rel="noreferrer">{label(props?.source, 'Open source')}</a> : label(props?.source, 'Not available')}</dd></div><div><dt>Retrieved</dt><dd>{dateLabel(props?.retrieved_at)}</dd></div></dl>}</>
}

export default function LivingMap({ featureId = '' }: { featureId?: string } = {}) {
  const geo = useApi<unknown>('/map')
  const signals = useApi<Listing<Signal>>('/signals?limit=50')
  const sources = useApi<Listing>('/sources')
  const [picked, setPicked] = useState<Feature>()
  const [requested, setRequested] = useState(featureId)
  function setSelection(feature?: Feature) { setRequested(''); setPicked(feature) }
  const [layer, setLayer] = useState('all')
  const [updated, setUpdated] = useState<Date>()
  const mapData = useMemo(() => toFeatureCollection(geo.data), [geo.data])
  const fallback = !geo.loading && !mapData
  const fallbackData = useMemo(() => signals.data ? fromSignals(signals.data.items) : emptyMap, [signals.data])
  const data = mapData ?? (fallback ? fallbackData : emptyMap)
  const visible = useMemo(() => layer === 'all' ? data : { ...data, features: data.features.filter(item => item.properties?.kind === layer) }, [data, layer])
  const selection = requested ? data.features.find(item => label(item.properties?.id ?? item.id, '') === requested && item.properties?.kind === 'facility') : picked
  const signalId = selection?.properties?.kind === 'signal' ? label(selection.properties.id ?? selection.id, '') : ''
  const signal = useApi<Signal>(signalId ? `/signals/${encodeURIComponent(signalId)}` : null)
  const latest = (signals.data?.items ?? []).reduce((max, item) => { const time = Date.parse(label(item.retrieved_at, '')); return Number.isFinite(time) ? Math.max(max, time) : max }, 0)
  useEffect(() => { if (geo.data) setUpdated(new Date()) }, [geo.data])
  return <><PageIntro index="01" kicker="GEOSPATIAL OVERVIEW" title="Living Map" action={<button className="button" onClick={() => { geo.reload(); signals.reload(); sources.reload() }} disabled={geo.loading}><RefreshCw size={16} /> Refresh data</button>}>See where observations are emerging and inspect the evidence behind each signal.</PageIntro>
    <div className="map-layout"><section className="panel map-panel" aria-labelledby="map-title"><header className="panel-head"><div><p className="eyebrow">REGIONAL VIEW</p><h2 id="map-title">Observation map</h2></div><span className="map-feed" data-fallback={fallback}><span /> {geo.loading ? 'CONNECTING' : fallback ? 'FALLBACK MODE' : 'GEOJSON FEED'}</span></header>
    <div className="map-stage"><Suspense fallback={null}><Ambient /></Suspense><MapCanvas data={visible} selected={selection} onSelect={setSelection} /><div className="map-stamp"><Crosshair size={14} /> KITE / FIELD VIEW</div></div>
    <div className="map-legend" aria-label="Map layer filters"><button className="legend-all" aria-pressed={layer === 'all'} onClick={() => { setLayer('all'); setSelection(undefined) }}><Layers3 size={15} /> All layers</button>{kinds.map(kind => <button key={kind} aria-pressed={layer === kind} onClick={() => { setLayer(kind); setSelection(undefined) }}><span style={{ backgroundColor: colors[kind] }} />{kind}</button>)}{visible.features.some(feature => feature.properties?.demo === true) && <span className="synthetic-tag">Purple marks synthetic features</span>}</div>
    <div className="map-meta"><span><Clock3 size={14} /> {updated && !fallback ? `Map fetched ${dateLabel(updated.toISOString())}` : 'Map freshness unavailable'}</span><span>Basemap: <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a></span></div>
    {fallback && <p className="map-alert" role="status">{signals.data ? 'Map feed unavailable. Showing geolocated signals from the signal feed.' : 'Map feed unavailable. Signal locations could not be loaded yet.'}</p>}</section>
    <Panel title="Field observations" subtitle="Select a feature to inspect it." action={<MapPin size={20} />}>
      {selection && <div className="selection"><button className="button small" onClick={() => setSelection(undefined)}>Clear selection</button>{signal.data ? <SignalDetails signal={signal.data} /> : <><FeatureDetails feature={selection} /><State loading={signal.loading} error={signal.error} retry={signal.reload} /></>}{signalId && <a className="button primary small" href={`#briefs?signal=${encodeURIComponent(signalId)}`}>Investigate <ArrowRight size={15} /></a>}</div>}
      {requested && !selection && !geo.loading && !signals.loading && <p className="analysis-note" role="status">The linked facility is not in the current map feed.</p>}
      <State loading={geo.loading || (fallback && signals.loading)} error={fallback ? signals.error : undefined} retry={signals.reload} empty={!visible.features.length ? layer === 'cluster' ? 'No clusters listed. Cluster coverage is unknown.' : 'No features available for this layer.' : undefined}><div className="rows feature-list">{visible.features.map((item, index) => <button key={`${signature(item)}:${index}`} className="data-row" aria-pressed={selection ? signature(item) === signature(selection) : false} onClick={() => setSelection(item)}><div><strong>{label(item.properties?.title, 'Unnamed feature')}</strong><small>{label(item.properties?.kind, 'Feature')} · {label(item.properties?.precision, 'Precision unknown')}</small></div>{item.properties?.demo === true && <span className="synthetic-tag">Synthetic</span>}<ArrowRight size={16} /></button>)}</div></State>
    </Panel></div>
    <div className="stats"><div><MapPin size={19} /><span><small>MAP FEATURES</small><strong>{geo.loading ? '—' : data.features.length}</strong></span></div><div><Database size={19} /><span><small>REGISTERED SOURCES</small><strong>{sources.data?.total ?? sources.data?.items?.length ?? '—'}</strong></span></div><div><Clock3 size={19} /><span><small>LATEST RETRIEVAL IN SIGNAL FEED</small><strong className="stat-time">{latest ? dateLabel(new Date(latest).toISOString()) : 'Not available'}</strong></span></div></div>
    <details className="source-registry"><summary>Source registry</summary><State {...sources} retry={sources.reload} empty={sources.data?.items.length === 0 ? 'No sources registered.' : undefined}><div className="source-grid">{sources.data?.items.map((source, index) => {
      const title = label(source.title ?? source.name ?? source.id, 'Unnamed source')
      const link = safeLink(source.url)
      return <article className="report" key={label(source.id, String(index))}><h3>{link ? <a href={link} target="_blank" rel="noreferrer">{title}</a> : title}</h3><div className="flex flex-wrap gap-2"><Status value={source.status} />{source.cached === true && <Category value="cached" />}{source.demo === true && <Category value="synthetic" />}</div><dl className="facts"><div><dt>Last successful retrieval</dt><dd>{dateLabel(source.last_success_at)}</dd></div><div><dt>Last attempt</dt><dd>{dateLabel(source.last_attempt_at)}</dd></div></dl>{source.error != null && <p>{label(source.error)}</p>}</article>
    })}</div></State></details>
  </>
}
