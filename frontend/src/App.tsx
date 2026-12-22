import { AnimatePresence, motion } from 'motion/react'
import { createContext, lazy, Suspense, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, words, type Me, type Start } from './api'
import { Button, Icon, Loading, Mark, Segmented, Sheet, spring, type IconName } from './components/kit'
import Approvals from './pages/Approvals'
import SignIn from './pages/SignIn'
import TaskPage from './pages/TaskPage'
import Tasks from './pages/Tasks'
import Welcome from './pages/Welcome'
import { remember, setTheme, theme, type Theme } from './theme'

const Admin = lazy(() => import('./pages/Admin')), Audit = lazy(() => import('./pages/Audit')), Dashboards = lazy(() => import('./pages/Dashboards')), Guide = lazy(() => import('./pages/Guide')), Policies = lazy(() => import('./pages/Policies'))

export type Config = { edition: string; needs_setup: boolean; sso: boolean; password_login: boolean; ask_institution: boolean }
type Ctx = { me: Me; can: (p: string) => boolean; say: (m: string) => void; refreshCount: () => void }
const AppCtx = createContext<Ctx>(null as any)
export const useApp = () => useContext(AppCtx)

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined)
  const [cfg, setCfg] = useState<Config | null>(null)
  const [down, setDown] = useState('')
  const [note, setNote] = useState<{ text: string; id: number } | null>(null)
  const [pending, setPending] = useState(0)
  const [setup, setSetup] = useState(false) // stays on through the whole first introduction
  const go = useNavigate(), loc = useLocation()
  const boot = useCallback(async () => {
    setDown('')
    try { const c = await api<Config>('/auth/config'); setSetup(c.needs_setup); setCfg(c) } catch (e) { setDown((e as Error).message); return }
    try {
      const m = await api<Me>('/auth/me')
      // Someone's very first sign-in starts with the short introduction
      if (!remember.get('welcomed:' + m.id)) { const s = await api<Start>('/start').catch(() => null); if (s?.first_use) go('/welcome', { replace: true }) }
      setMe(m)
    } catch { setMe(null) }
  }, [go])
  useEffect(() => { boot(); const out = () => setMe(null); window.addEventListener('signed-out', out); return () => window.removeEventListener('signed-out', out) }, [boot])
  const refreshCount = useCallback(() => { api<any[]>('/approvals').then(a => setPending(a.length), () => {}) }, [])
  useEffect(() => { if (me) { refreshCount(); const t = setInterval(refreshCount, 30000); return () => clearInterval(t) } }, [me, refreshCount])
  useEffect(() => { if (note) { const t = setTimeout(() => setNote(null), 4500); return () => clearTimeout(t) } }, [note])
  const say = useCallback((text: string) => setNote({ text, id: Date.now() }), [])

  if (down) return <Center><h2>PrivAI cannot be reached</h2><p className="soft">Check that it is still running, then try again.</p><Button look="main-act" onClick={boot}>Try again</Button></Center>
  if (!cfg || me === undefined) return <Center><motion.img src="/icon.svg" width={64} height={64} alt="Loading PrivAI" initial={{ opacity: 0, scale: .9 }} animate={{ opacity: 1, scale: 1 }} transition={{ ...spring, delay: .15 }} /></Center>
  if (setup || (me && loc.pathname === '/welcome')) return <Welcome me={me} cfg={cfg}
    onAccount={async () => { const m = await api<Me>('/auth/me'); go('/welcome', { replace: true }); setMe(m) }}
    onLeave={to => { if (me) remember.set('welcomed:' + me.id, '1'); go(to, { replace: true }); setSetup(false) }} />
  if (me === null) return <SignIn cfg={cfg} onDone={boot} />

  const can = (p: string) => me.permissions.includes(p)
  const nav = ([
    can('task.read') && ['/', 'Reports', 'reports'], can('task.read') && ['/approvals', 'Approvals', 'approvals'], can('policy.read') && ['/policies', 'Policies', 'policies'], can('dashboard.read') && ['/dashboards', 'Dashboards', 'dashboards'],
    can('audit.read') && ['/audit', 'Audit trail', 'audit'], can('admin') && ['/admin', 'Administration', 'admin'], ['/guide', 'User guide', 'guide'],
  ] as const).filter(Boolean) as unknown as Nav[]
  // Administrators and auditors cannot see data, so they start where their own work is
  const home = can('task.read') ? '/' : can('admin') ? '/admin' : can('audit.read') ? '/audit' : nav[0][0]
  return <AppCtx.Provider value={{ me, can, say, refreshCount }}>
    <Shell nav={nav} me={me} pending={pending} onOut={() => api('/auth/logout', { method: 'POST' }).catch(() => {}).finally(() => { go('/', { replace: true }); setMe(null) })}>
      <Suspense fallback={<div className="page"><Loading /></div>}><Routes>
        {can('task.read') && <Route path="/" element={<Tasks />} />}
        {can('task.read') && <Route path="/tasks/:id" element={<TaskPage />} />}
        <Route path="/approvals" element={<Approvals />} />
        {can('policy.read') && <Route path="/policies" element={<Policies />} />}
        {can('dashboard.read') && <Route path="/dashboards" element={<Dashboards />} />}
        {can('audit.read') && <Route path="/audit" element={<Audit />} />}
        {can('admin') && <Route path="/admin" element={<Admin />} />}
        <Route path="/guide/:part?" element={<Guide />} />
        <Route path="*" element={<Navigate to={home} replace />} />
      </Routes></Suspense>
    </Shell>
    <div role="status" aria-live="polite"><AnimatePresence>{note && <motion.div key={note.id} className="toast" initial={{ x: '-50%', y: 24, opacity: 0, scale: .94 }} animate={{ x: '-50%', y: 0, opacity: 1, scale: 1 }} exit={{ x: '-50%', y: 24, opacity: 0, scale: .94 }} transition={spring}><Mark tone="good" />{note.text}</motion.div>}</AnimatePresence></div>
  </AppCtx.Provider>
}
const Center = ({ children }: { children: ReactNode }) => <div style={{ minHeight: '100dvh', display: 'grid', placeContent: 'center', justifyItems: 'center', gap: '1rem', padding: '1.5rem', textAlign: 'center' }}>{children}</div>

type Nav = [to: string, label: string, icon: IconName]
function Shell({ nav, me, pending, onOut, children }: { nav: Nav[]; me: Me; pending: number; onOut: () => void; children: ReactNode }) {
  const loc = useLocation()
  const [menu, setMenu] = useState(false), [more, setMore] = useState(false)
  const pop = useRef<HTMLDivElement>(null)
  useEffect(() => { setMenu(false); setMore(false); window.scrollTo(0, 0) }, [loc.pathname])
  useEffect(() => {
    if (!menu) return
    const off = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === 'Escape' : !pop.current?.contains(e.target as Node)) setMenu(false) }
    document.addEventListener('pointerdown', off); document.addEventListener('keydown', off)
    return () => { document.removeEventListener('pointerdown', off); document.removeEventListener('keydown', off) }
  }, [menu])
  const here = (to: string) => to === '/' ? loc.pathname === '/' || loc.pathname.startsWith('/tasks') : loc.pathname.startsWith(to)
  const badge = (to: string) => to === '/approvals' && pending > 0 && <span className="count" aria-label={`${pending} waiting`}>{pending}</span>
  // A phone has room for four places and "More"
  const [first, rest] = nav.length > 5 ? [nav.slice(0, 4), nav.slice(4)] : [nav, []]
  return <div className="app">
    <aside className="side">
      <div className="brand"><img src="/icon.svg" width={30} height={30} alt="" />PrivAI Guard</div>
      <nav className="nav" aria-label="Main">{nav.map(([to, label, icon]) => <Link key={to} to={to} aria-current={here(to) ? 'page' : undefined}>
        {here(to) && <motion.span layoutId="nav" className="thumb" transition={spring} style={{ borderRadius: 12 }} />}<Icon name={icon} /><span>{label}</span>{badge(to)}</Link>)}</nav>
      <div className="me" ref={pop}>
        <button type="button" aria-expanded={menu} onClick={() => setMenu(!menu)}><span className="avatar" aria-hidden>{me.email[0].toUpperCase()}</span><span className="grow"><span style={{ fontWeight: 600 }}>{me.institution}</span><span className="soft small">{me.email}</span></span></button>
        <AnimatePresence>{menu && <motion.div className="pop" initial={{ opacity: 0, scale: .9, y: 8 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: .9, y: 8 }} transition={{ ...spring, duration: .28 }}><Account me={me} onOut={onOut} /></motion.div>}</AnimatePresence>
      </div>
    </aside>
    <main className="main">{children}</main>
    <nav className="tabbar" aria-label="Main">
      {first.map(([to, label, icon]) => <Link key={to} to={to} aria-current={here(to) ? 'page' : undefined}><Icon name={icon} size={25} />{label}{badge(to)}</Link>)}
      <button type="button" onClick={() => setMore(true)} aria-current={rest.some(r => here(r[0])) ? 'page' : undefined}><Icon name="more" size={25} />More</button>
    </nav>
    <Sheet open={more} title="More" onClose={() => setMore(false)}><div className="nav">{rest.map(([to, label, icon]) => <Link key={to} to={to}><Icon name={icon} /><span>{label}</span></Link>)}</div><Account me={me} onOut={onOut} /></Sheet>
  </div>
}

function Account({ me, onOut }: { me: Me; onOut: () => void }) {
  const [t, setT] = useState<Theme>(theme())
  return <div className="stack" style={{ gap: '.75rem' }}>
    <div className="small"><div style={{ overflowWrap: 'anywhere' }}>{me.email}</div><div className="soft">{[me.department, me.roles.length > 3 ? 'All roles' : me.roles.map(words).join(', ')].filter(Boolean).join(', ')}</div></div>
    <Segmented label="Appearance" value={t} onChange={v => { setT(v as Theme); setTheme(v as Theme) }} options={[['auto', 'Auto'], ['light', 'Light'], ['dark', 'Dark']]} />
    <div className="nav"><Link to="/welcome"><Icon name="scan" size={20} /><span>Show the introduction</span></Link><button type="button" onClick={onOut}><Icon name="out" size={20} /><span>Sign out</span></button></div>
  </div>
}

/** Large title that folds into the bar as it scrolls away. */
export function Page({ title, lead, action, help, back, children }: { title: string; lead?: ReactNode; action?: ReactNode; help?: string; back?: [to: string | (() => void), label: string]; children: ReactNode }) {
  const h = useRef<HTMLHeadingElement>(null), [over, setOver] = useState(false)
  useEffect(() => { document.title = `${title} · PrivAI Guard`; const o = new IntersectionObserver(([e]) => setOver(!e.isIntersecting && e.boundingClientRect.top < 60), { rootMargin: '-52px 0px 0px' }); o.observe(h.current!); return () => o.disconnect() }, [title])
  const b = back && <><Icon name="back" size={20} />{back[1]}</>
  return <>
    <div className={`top ${over ? 'over' : ''}`}><span className="title" aria-hidden>{title}</span>{help && <Button to={`/guide/${help}`} size="round" aria-label="Help with this page" title="Help with this page"><Icon name="help" size={21} width={1.9} /></Button>}</div>
    <motion.div className="page" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={spring}>
      {back && (typeof back[0] === 'string' ? <Link className="back" to={back[0]}>{b}</Link> : <button type="button" className="btn bare tiny" style={{ margin: '0 0 .5rem -.75rem' }} onClick={back[0]}>{b}</button>)}
      <header className="head"><div className="grow" style={{ minWidth: 'min(100%, 20rem)' }}><h1 ref={h}>{title}</h1>{lead && <p>{lead}</p>}</div>{action && <div className="row">{action}</div>}</header>
      {children}
    </motion.div></>
}
