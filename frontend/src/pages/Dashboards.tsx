import { AnimatePresence, motion } from 'motion/react'
import { useState, type ReactNode } from 'react'
import { useApi, words } from '../api'
import { Page } from '../App'
import { DataTable } from '../components/data'
import { Button, Card, Count, Empty, Loading, Notice, Segmented, SelectField, spring, Status } from '../components/kit'

export default function Dashboards() {
  const [days, setDays] = useState('30'), [tab, setTab] = useState('security')
  const { data: d, error, loading, reload } = useApi(`/dashboards?days=${days}`, true)
  return <Page title="Dashboards" help="dashboards"><div className="stack" style={{ gap: '1.25rem' }}>
    <div className="row" style={{ alignItems: 'flex-end', justifyContent: 'space-between' }}>
      <div style={{ minWidth: '11rem' }}><SelectField label="Period" value={days} onChange={setDays} options={[['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days'], ['365', 'Last 365 days']]} /></div>
      <div style={{ maxWidth: '100%', overflowX: 'auto' }}><Segmented label="Dashboard" value={tab} onChange={setTab} options={[['security', 'Security'], ['governance', 'Data'], ['ai', 'AI'], ['audit', 'Audit']]} /></div></div>
    {error && <Loading error={error} retry={reload} />}
    {!d ? !error && <Card><Loading rows={6} /></Card> : <motion.div key={tab} className="stack" style={{ gap: '1.25rem' }} initial={{ opacity: 0, y: 8 }} animate={{ opacity: loading ? .5 : 1, y: 0 }} transition={spring}>
      {tab === 'security' ? <Security d={d.security} /> : tab === 'governance' ? <Governance d={d.governance} /> : tab === 'ai' ? <AI d={d.ai} /> : <><Tiles items={[['Recorded events', d.audit.events]]} /><Bars title="Most frequent events" rows={d.audit.by_type.map((e: any) => [words(e.event.replace('.', ' ')), e.count])} /></>}</motion.div>}
  </div></Page>
}

function Tiles({ items }: { items: [string, any, string?][] }) {
  return <div className="tiles">{items.map(([l, v, unit]) => <div key={l} className="card tile"><span className="soft">{l}</span><strong>{typeof v === 'number' ? <Count to={v} suffix={unit} /> : v ?? <span className="soft" style={{ fontSize: '1.125rem', letterSpacing: 0 }}>No data</span>}</strong></div>)}</div>
}

/** Shows the same details on hover, touch and keyboard focus. */
function useTip() {
  const [tip, setTip] = useState<{ x: number; y: number; body: ReactNode } | null>(null)
  const on = (body: ReactNode) => ({
    onPointerMove: (e: any) => setTip({ x: e.clientX, y: e.clientY, body }), onPointerLeave: () => setTip(null), onBlur: () => setTip(null),
    onFocus: (e: any) => { if (!e.target.matches(':focus-visible')) return; const r = e.target.getBoundingClientRect(); setTip({ x: r.left + r.width / 2, y: r.top + 24, body }) },
  })
  const el = <AnimatePresence>{tip && <motion.div className="tip" role="presentation" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: .12 }} style={{ left: Math.min(tip.x + 14, innerWidth - 200), top: Math.max(8, tip.y - 72) }}>{tip.body}</motion.div>}</AnimatePresence>
  return [on, el] as const
}

const SERIES: [string, string, string][] = [['approved', 'Approved', 'var(--good)'], ['review', 'Sent to review', 'var(--warn)'], ['blocked', 'Blocked', 'var(--bad)']]
function Timeline({ rows }: { rows: any[] }) {
  const [table, setTable] = useState(false), [on, tip] = useTip()
  const sum = (r: any) => r.approved + r.review + r.blocked, max = Math.max(1, ...rows.map(sum)), H = 160
  const day = (s: string) => new Date(s + 'T00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
  return <Card><div className="row" style={{ justifyContent: 'space-between', marginBottom: '1rem' }}><h2>Decisions per day</h2><Button size="tiny" onClick={() => setTable(!table)}>{table ? 'Show chart' : 'Show as table'}</Button></div>
    {!rows.some(sum) ? <Empty icon="dashboards">No tasks in this period.</Empty> : table ? <DataTable label="Decisions per day" head={['Day', ...SERIES.map(s => s[1])]} rows={rows.filter(sum).map(r => [day(r.day), r.approved, r.review, r.blocked])} /> : <>
      <div className="row small" style={{ gap: '1.25rem', marginBottom: '.875rem' }}>{SERIES.map(([k, l, c]) => <span key={k} className="row" style={{ gap: '.4375rem' }}><i style={{ width: 11, height: 11, borderRadius: 3, background: c }} />{l}</span>)}</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: '.625rem' }}>
        <div className="soft small" style={{ position: 'relative', minWidth: '1.25rem', height: H, textAlign: 'end' }}><span style={{ position: 'absolute', top: -9, right: 0 }}>{max}</span><span style={{ position: 'absolute', bottom: -9, right: 0 }}>0</span></div>
        <div className="cols">{rows.map((r, n) => <button key={r.day} type="button" tabIndex={sum(r) ? 0 : -1} aria-label={`${day(r.day)}: ${SERIES.map(([k, l]) => `${l} ${r[k]}`).join(', ')}`} {...on(<><b>{day(r.day)}</b>{SERIES.map(([k, l, c]) => <div key={k}><i style={{ background: c }} /><b>{r[k]}</b><span className="soft">{l}</span></div>)}</>)}>
          {SERIES.filter(([k]) => r[k] > 0).map(([k, , c]) => <motion.i key={k} initial={{ scaleY: 0 }} animate={{ scaleY: 1 }} transition={{ ...spring, duration: .6, delay: n * .006 }} style={{ height: Math.max(3, r[k] / max * (H - 10)), background: c }} />)}</button>)}</div>
        <span /><div className="soft small" style={{ display: 'flex', justifyContent: 'space-between', paddingTop: '.375rem' }}><span>{day(rows[0].day)}</span><span>{day(rows[rows.length - 1].day)}</span></div></div></>}{tip}</Card>
}

function Bars({ title, note, rows }: { title: string; note?: string; rows: [string, number][] }) {
  const max = Math.max(1, ...rows.map(r => r[1])), total = rows.reduce((n, r) => n + r[1], 0), [on, tip] = useTip()
  return <Card title={title} note={note}>{!total ? <Empty icon="dashboards">No data in this period.</Empty> : <div className="bars" role="table" aria-label={title}>{rows.map(([l, n], i) => <div key={l} role="row"><span role="cell">{l}</span>
    <span role="cell" className="val" {...on(<><b>{n.toLocaleString()}</b> <span className="soft">{l}, {Math.round(n / total * 100)}%</span></>)}><motion.i initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ ...spring, duration: .7, delay: i * .035 }} style={{ width: `${n / max * 80}%`, minWidth: n ? 3 : 0 }} />{n.toLocaleString()}</span></div>)}</div>}{tip}</Card>
}

const Security = ({ d }: any) => <>
  <Tiles items={[['Tasks', d.tasks], ['Blocked', d.blocked], ['Waiting for approval', d.waiting], ['Average risk reduction', d.average_reduction, '%']]} />
  <Timeline rows={d.timeline} />
  <div className="two"><Bars title="Risk after protection" note="Number of tasks by remaining risk score" rows={d.residual_bands.map((b: any) => [b.band.replace('-', ' to '), b.count])} />
    <Card title="Access"><DataTable label="Access" head={['Event', 'Count']} rows={[['Real values restored', d.granted_restores], ['Restore attempts refused', d.denied_restores], ['Failed sign-ins', d.failed_logins], ['Other refused actions', d.access_denied]]} /></Card></div></>

const RESULT: Record<string, string> = { TOKENIZE: 'Replaced with a token', REDACT: 'Removed', MASK: 'Partly hidden', GENERALIZE: 'Made less precise', BLOCK: 'Not allowed' }
const Governance = ({ d }: any) => <>
  {!d.vault_ok && <Notice tone="bad">The token vault cannot be reached. New tasks are blocked until it is back.</Notice>}
  <Tiles items={[['Values in the vault', d.vault.total ?? 'Unavailable'], ['Key versions in use', d.vault.key_versions?.join(', ') || 'None'], ['Data sources', d.sources]]} />
  <div className="two"><Bars title="Sensitive data found" rows={d.entities.map((e: any) => [e.label, e.count])} />
    <Bars title="How it was protected" note="More replaced values does not by itself mean lower risk. Look at the remaining risk score." rows={d.actions.map((a: any) => [RESULT[a.action] ?? a.action, a.count])} /></div></>

const sec = (ms: number | null) => ms == null ? null : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`
const AI = ({ d }: any) => {
  const b = d.registry.detection_benchmark
  return <>{!d.detector_ready && <Notice tone="bad">The detection model is not running. All tasks are blocked until it is back.</Notice>}
    <Tiles items={[['Reports requested', d.requests], ['Typical answer time', sec(d.latency_p50_ms)], ['Slowest 5%', sec(d.latency_p95_ms)], ['Reports held', `${d.flagged_outputs} of ${d.outputs}`]]} />
    <Bars title="Reports by outcome" rows={Object.entries(d.by_status).map(([k, v]) => [words(k), v as number])} />
    <div className="two"><Card title="AI available"><DataTable label="AI available" head={['Name', 'Models', 'Where', 'State']} rows={d.providers.map((p: any) => [p.label, p.models.join(', ') || '-', p.external ? 'Outside' : 'Inside', <Status value={p.available ? 'ACTIVE' : 'OFFLINE'} />])} /></Card>
      <Card title="Detection models"><DataTable label="Detection models" head={['Model', 'Version', 'Status', 'Trained']} rows={d.registry.models.map((m: any) => [words(m.name.replace(/-/g, ' ')), m.version, <Status value={m.status} />, m.trained])} />
        {b && <p className="soft small" style={{ marginTop: '1rem' }}>Last benchmark on {b.samples} synthetic texts: {(b.recall * 100).toFixed(1)}% of sensitive values found, {(b.precision * 100).toFixed(1)}% of detections correct, {b.hard_cases} of the deliberately hard cases caught. Measure again on your own documents before relying on it.</p>}</Card></div></>
}
