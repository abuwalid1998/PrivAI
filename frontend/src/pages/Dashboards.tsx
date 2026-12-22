import { Alert, Box, Button, MenuItem, Tab, Tabs, TextField, Tooltip, Typography } from '@mui/material'
import { useState } from 'react'
import { useApi, words } from '../api'
import { DataTable, Loading, Page, Panel, Status } from '../components/ui'
import { ink } from '../theme'

export default function Dashboards() {
  const [days, setDays] = useState(30)
  const [tab, setTab] = useState(0)
  const { data: d, error } = useApi(`/dashboards?days=${days}`)
  return <Page title="Dashboards" action={<TextField select size="small" label="Period" value={days} onChange={e => setDays(+e.target.value)} sx={{ minWidth: 150 }}>{[7, 30, 90, 365].map(n => <MenuItem key={n} value={n}>Last {n} days</MenuItem>)}</TextField>}>
    <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2.5 }} variant="scrollable">{['Security', 'Data governance', 'AI monitoring', 'Audit'].map(t => <Tab key={t} label={t} />)}</Tabs>
    {!d ? <Loading error={error} /> : [<Security d={d.security} />, <Governance d={d.governance} />, <AI d={d.ai} />, <AuditTab d={d.audit} />][tab]}
  </Page>
}

function Tiles({ items }: { items: [string, any, string?][] }) {
  return <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', bgcolor: ink.paper, border: `1px solid ${ink.line}`, borderRadius: 1, mb: 2.5 }}>
    {items.map(([l, v, n]) => <Box key={l} sx={{ p: 2 }}><Typography color="text.secondary">{l}</Typography><Typography sx={{ fontSize: '1.75rem', fontWeight: 600, lineHeight: 1.3 }}>{v ?? 'No data'}</Typography>{n && <Typography color="text.secondary" sx={{ fontSize: '.85rem' }}>{n}</Typography>}</Box>)}</Box>
}

const SERIES: [string, string, string][] = [['approved', 'Approved', ink.good], ['review', 'Sent to review', ink.warn], ['blocked', 'Blocked', ink.bad]]
function Timeline({ rows }: { rows: any[] }) {
  const [table, setTable] = useState(false)
  const max = Math.max(1, ...rows.map(r => r.approved + r.review + r.blocked)), H = 150
  const day = (s: string) => new Date(s + 'T00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
  return <Panel title="Decisions per day">
    <Box sx={{ display: 'flex', gap: 2.5, mb: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>{SERIES.map(([k, l, c]) => <Box key={k} sx={{ display: 'flex', gap: .75, alignItems: 'center' }}><Box sx={{ width: 12, height: 12, bgcolor: c, borderRadius: '2px' }} />{l}</Box>)}
      <Button size="small" onClick={() => setTable(!table)}>{table ? 'Show chart' : 'Show as table'}</Button></Box>
    {table ? <DataTable head={['Day', ...SERIES.map(s => s[1])]} rows={rows.filter(r => r.approved + r.review + r.blocked).map(r => [day(r.day), r.approved, r.review, r.blocked])} /> :
      <Box sx={{ display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 1 }}>
        <Box sx={{ position: 'relative', width: 28, height: H, color: ink.soft, fontSize: '.8rem', textAlign: 'right' }}><Box sx={{ position: 'absolute', top: -8, right: 0 }}>{max}</Box><Box sx={{ position: 'absolute', bottom: -8, right: 0 }}>0</Box></Box>
        <Box sx={{ display: 'flex', height: H, borderBottom: `1px solid ${ink.soft}`, borderTop: `1px solid ${ink.line}` }}>
          {rows.map(r => <Tooltip key={r.day} title={<>{day(r.day)}{SERIES.map(([k, l]) => <div key={k}>{l}: {r[k]}</div>)}</>}>
            <Box sx={{ flex: 1, display: 'flex', flexDirection: 'column-reverse', alignItems: 'center', gap: '2px', '&:hover': { bgcolor: ink.ground } }}>
              {SERIES.filter(([k]) => r[k] > 0).map(([k, , c], i, a) => <Box key={k} sx={{ width: '70%', maxWidth: 22, height: `${Math.max(3, r[k] / max * (H - 8))}px`, bgcolor: c, borderRadius: i === a.length - 1 ? '4px 4px 0 0' : 0 }} />)}</Box></Tooltip>)}</Box>
        <span /><Box sx={{ display: 'flex', justifyContent: 'space-between', color: ink.soft, fontSize: '.8rem', pt: .5 }}><span>{day(rows[0].day)}</span><span>{day(rows[rows.length - 1].day)}</span></Box>
      </Box>}
  </Panel>
}

function Bars({ title, note, rows }: { title: string; note?: string; rows: [string, number][] }) {
  const max = Math.max(1, ...rows.map(r => r[1]))
  return <Panel title={title} note={note}>{rows.every(r => !r[1]) ? <Typography color="text.secondary">No data in this period.</Typography> :
    <Box role="table" aria-label={title} sx={{ display: 'grid', gridTemplateColumns: 'minmax(90px, max-content) 1fr', gap: '8px 12px', alignItems: 'center' }}>
      {rows.map(([l, n]) => <Box key={l} role="row" sx={{ display: 'contents' }}><span role="cell">{l}</span><Tooltip title={`${l}: ${n.toLocaleString()}`}><Box role="cell" sx={{ display: 'flex', gap: 1, alignItems: 'center' }}><Box sx={{ width: `${n / max * 82}%`, minWidth: n ? 3 : 0, height: 16, bgcolor: ink.series, borderRadius: '0 4px 4px 0' }} />{n.toLocaleString()}</Box></Tooltip></Box>)}</Box>}</Panel>
}

const Two = ({ children }: any) => <Box sx={{ display: 'grid', gridTemplateColumns: { lg: '1fr 1fr' }, columnGap: 2.5 }}>{children}</Box>

const Security = ({ d }: any) => <>
  <Tiles items={[['Tasks', d.tasks], ['Blocked', d.blocked], ['Waiting for approval', d.waiting], ['Average risk reduction', d.average_reduction == null ? null : `${d.average_reduction}%`]]} />
  <Timeline rows={d.timeline} />
  <Two><Bars title="Risk after protection" note="Number of tasks by remaining risk score" rows={d.residual_bands.map((b: any) => [b.band.replace('-', ' to '), b.count])} />
    <Panel title="Access"><DataTable head={['Event', 'Count']} rows={[['Real values restored', d.granted_restores], ['Restore attempts refused', d.denied_restores], ['Failed sign-ins', d.failed_logins], ['Other refused actions', d.access_denied]]} /></Panel></Two></>

const RESULT: Record<string, string> = { TOKENIZE: 'Replaced with a token', REDACT: 'Removed', MASK: 'Partly hidden', GENERALIZE: 'Made less precise', BLOCK: 'Not allowed' }
const Governance = ({ d }: any) => <>
  {!d.vault_ok && <Alert severity="error" sx={{ mb: 2 }}>The token vault cannot be reached. New tasks are blocked until it is back.</Alert>}
  <Tiles items={[['Values in the vault', d.vault.total ?? 'Unavailable'], ['Key versions in use', d.vault.key_versions?.join(', ') || 'None'], ['Data sources', d.sources]]} />
  <Two><Bars title="Sensitive data found" rows={d.entities.map((e: any) => [e.label, e.count])} />
    <Bars title="How it was protected" note="Replacing more values does not by itself mean lower risk. Look at the remaining risk score." rows={d.actions.map((a: any) => [RESULT[a.action] ?? a.action, a.count])} /></Two></>

const sec = (ms: number | null) => ms == null ? null : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`
const AI = ({ d }: any) => {
  const b = d.registry.detection_benchmark
  return <>
    {!d.detector_ready && <Alert severity="error" sx={{ mb: 2 }}>The detection model is not running. All tasks are blocked until it is back.</Alert>}
    <Tiles items={[['Reports requested', d.requests], ['Typical answer time', sec(d.latency_p50_ms)], ['Slowest 5%', sec(d.latency_p95_ms)], ['Reports held', `${d.flagged_outputs} of ${d.outputs}`]]} />
    <Two><Panel title="AI available"><DataTable head={['Name', 'Models', 'Where', 'State']} rows={d.providers.map((p: any) => [p.label, p.models.join(', ') || '-', p.external ? 'Outside' : 'Inside', <Status value={p.available ? 'ACTIVE' : 'OFFLINE'} />])} /></Panel>
      <Panel title="Detection models"><DataTable head={['Model', 'Version', 'Status', 'Trained']} rows={d.registry.models.map((m: any) => [words(m.name.replace(/-/g, ' ')), m.version, <Status value={m.status} />, m.trained])} />
        {b && <Typography sx={{ mt: 1.5 }} color="text.secondary">Last benchmark on {b.samples} synthetic texts: {(b.recall * 100).toFixed(1)}% of sensitive values found, {(b.precision * 100).toFixed(1)}% of detections correct, {b.hard_cases} of the deliberately hard cases caught. Measure again on your own documents before relying on it.</Typography>}</Panel></Two>
    <Bars title="Reports by outcome" rows={Object.entries(d.by_status).map(([k, v]) => [words(k), v as number])} /></>
}
const AuditTab = ({ d }: any) => <><Tiles items={[['Recorded events', d.events]]} /><Bars title="Most frequent events" rows={d.by_type.map((e: any) => [words(e.event.replace('.', ' ')), e.count])} /></>
