import { lazy, StrictMode, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Activity, AudioLines, ChevronRight, CircleHelp, Compass, FileText, Layers3, MessageCircle, Radio, UsersRound } from 'lucide-react'
import { motion, MotionConfig } from 'framer-motion'
import { useApi, type RecordData } from './api'
import { FloatingChat } from './chat'
import { ConversationProvider } from './conversation'
import { State } from './ui'
import { Briefs, ChatWorkspace, Community, Simulations, Stream } from './screens'
import './styles.css'

const LivingMap = lazy(() => import('./map'))
const routes = [
  { id: 'map', name: 'Living Map', icon: Layers3 },
  { id: 'signals', name: 'Signal Stream', icon: AudioLines },
  { id: 'chat', name: 'Chat', icon: MessageCircle },
  { id: 'what-if', name: 'What-If Studio', icon: Activity },
  { id: 'briefs', name: 'Intelligence Brief', icon: FileText },
  { id: 'community', name: 'Community Pulse', icon: UsersRound },
] as const
const screens = { map: LivingMap, signals: Stream, chat: ChatWorkspace, 'what-if': Simulations, briefs: Briefs, community: Community }
function getRoute() {
  const [page, params] = window.location.hash.slice(1).split('?')
  return { route: routes.find(route => route.id === (page === 'patterns' ? 'chat' : page)) ?? routes[0], params: new URLSearchParams(params) }
}
function App() {
  const [location, setLocation] = useState(getRoute)
  useEffect(() => {
    const update = () => setLocation(getRoute())
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  const { route, params } = location
  const Screen = screens[route.id]
  const readiness = useApi<RecordData>('/ready')
  const availability = readiness.loading ? 'Connecting' : readiness.error || readiness.data?.ready === false || ['not_ready', 'unavailable', 'degraded', 'error'].includes(String(readiness.data?.status).toLowerCase()) ? 'API unavailable' : 'API connected'
  return <MotionConfig reducedMotion="user"><div className="app-shell">
    <a className="skip-link" href="#workspace" onClick={event => { event.preventDefault(); document.getElementById('workspace')?.focus() }}>Skip to content</a>
    <aside className="sidebar"><a className="brand" href="#map"><div className="brand-mark"><Compass size={24} strokeWidth={1.5} /></div><div><strong>KITE<span>.</span></strong><small>REGIONAL INTELLIGENCE</small></div></a>
      <nav aria-label="Workspace"><p className="nav-label">WORKSPACE</p>{routes.map(({ id, name, icon: Icon }) => <a key={id} href={`#${id}`} aria-current={id === route.id ? 'page' : undefined}><Icon size={17} /><span>{name}</span>{id === route.id && <ChevronRight className="nav-arrow" size={14} />}</a>)}</nav>
      <div className="sidebar-footer"><div className="sidebar-note"><Radio size={17} /><div><strong>Field console</strong><small>Regional situational awareness</small></div></div><div className="sidebar-version"><CircleHelp size={14} /> KITE WORKSPACE <span>V1</span></div></div>
    </aside>
    <div className="workspace"><div className="topbar"><div className="breadcrumb">Operations <ChevronRight size={13} /> <span>{route.name}</span></div><button className={`connection ${availability === 'API connected' ? 'online' : ''}`} onClick={readiness.reload} title="Recheck API readiness"><span />{availability}</button></div>
      <main id="workspace" tabIndex={-1}><motion.div key={`${route.id}:${params}`} initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}><Suspense fallback={<State loading />}><Screen signalId={params.get('signal') ?? ''} featureId={params.get('feature') ?? ''} /></Suspense></motion.div></main>
      <footer className="workspace-footer"><span>KITE / REGIONAL INTELLIGENCE</span><span>Observe · Verify · Act</span></footer>
    </div>
    <FloatingChat hidden={route.id === 'chat'} signalId={params.get('signal') ?? ''} />
  </div></MotionConfig>
}

createRoot(document.getElementById('root')!).render(<StrictMode><ConversationProvider><App /></ConversationProvider></StrictMode>)
