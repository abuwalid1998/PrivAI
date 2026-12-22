import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, ApiError, count, useApi, when, words, type Artifact, type Dim, type Job, type Task } from '../api'
import { Page, useApp } from '../App'
import { DataTable, Markdown, Risk, WithTokens } from '../components/data'
import { Button, Card, Check, Empty, Loading, Notice, Reveal, Segmented, SelectField, Sheet, spring, Status, TextField } from '../components/kit'

const ACTION: Record<string, string> = { TOKENIZE: 'Replaced with a token', REDACT: 'Removed', MASK: 'Partly hidden', GENERALIZE: 'Made less precise', BLOCK: 'Not allowed', RETAIN: 'Kept' }
const SENSITIVITY = ['Public', 'Internal', 'Confidential', 'Restricted', 'Critical']
const active = (j: Job) => j.status === 'QUEUED' || j.status === 'RUNNING'

export default function TaskPage() {
  const { id } = useParams()
  const { can, me } = useApp(), still = useReducedMotion()
  const { data: t, error, reload } = useApi<Task>(`/tasks/${id}`)
  const [picked, setView] = useState(''), [busy, setBusy] = useState(false), [fail, setFail] = useState('')
  const seen = useRef(false) // the sheet comes off once, not on every visit to the tab
  const running = !!t?.jobs.some(active)
  useEffect(() => { if (running) { const h = setInterval(reload, 1500); return () => clearInterval(h) } }, [running, reload])
  useEffect(() => { setView(''); setFail(''); seen.current = false }, [id])
  if (!t) return <Page title={error ? 'Task' : 'Opening task'} back={['/', 'Reports']}><Card><Loading error={error} retry={reload} rows={6} /></Card></Page>
  const blocked = t.status === 'BLOCKED', drop = t.risk_reduction
  const view = picked || (t.jobs.length ? 'report' : t.preview != null ? 'sees' : 'found')
  const mayWrite = t.status === 'APPROVED' && can('ai.execute') && !t.stale && !running && t.department === me.department
  async function run() {
    setBusy(true); setFail('')
    try { await api('/ai/execute', { body: { task_id: id }, headers: { 'idempotency-key': crypto.randomUUID?.() ?? String(Date.now()) } }); await reload(); setView('report'); window.scrollTo({ top: 0, behavior: 'smooth' }) } catch (e) { setFail((e as Error).message) } finally { setBusy(false) }
  }
  const found = t.findings.reduce((n, f) => n + f.count, 0)
  return <Page title={words(t.purpose)} back={['/', 'Reports']} help="result" lead={`${t.source}, ${count(t.records, 'record')}, ${when(t.created_at)}, policy version ${t.policy_version}`} action={<Status value={t.status} />}>
    <div className="stack" style={{ gap: '1.25rem' }}>
      <Card className={t.status === 'REVIEW' ? 'hold' : ''} title={blocked ? 'This data cannot be used' : t.status === 'REVIEW' ? 'A reviewer has to approve this first' : t.status === 'REJECTED' ? 'A reviewer rejected this' : drop != null && drop > 0 ? `Risk is ${Math.round(drop)}% lower` : 'Protected'}>
        <div className="stack"><Risk key={t.id} before={t.original_score} after={t.residual_score} blocked={blocked} />
          {(blocked || t.status !== 'APPROVED') && <Notice tone={blocked || t.status === 'REJECTED' ? 'bad' : 'warn'}><ul>{t.reasons.map(r => <li key={r.reason}>{r.reason}</li>)}</ul></Notice>}
          <Scoring t={t} blocked={blocked} /></div></Card>
      {t.stale && <Notice>{t.stale}</Notice>}{fail && <Notice tone="bad">{fail}</Notice>}
      <div className="switcher"><Segmented label="Show" value={view} onChange={setView} options={[...(t.preview != null ? [['sees', 'What the AI sees'] as const] : []), ['found', 'What was found'], ...(t.status === 'APPROVED' ? [['report', 'Report'] as const] : [])]} /></div>
      <motion.div key={view} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={spring}>
        {view === 'sees' && <Card className="ai" title="What the AI sees" note={t.token_count > 0 ? `${count(t.token_count, 'value')} replaced by a token. A person keeps the same token throughout this task.` : 'Nothing had to be replaced.'}>
          {!seen.current && !still && <motion.div className="cover" aria-hidden initial={{ x: '0%' }} animate={{ x: '-116%' }} transition={{ type: 'spring', bounce: 0, duration: 1.5, delay: .55 }} onAnimationComplete={() => { seen.current = true }}><i /></motion.div>}
          <Preview data={t.preview} total={t.records} />
          {t.instructions && <p style={{ marginTop: '1rem' }} dir="auto"><b>Your request:</b> <WithTokens text={t.instructions} /></p>}</Card>}
        {view === 'found' && <Card title="What was found" note={found ? `${count(found, 'sensitive value')}. Examples are partly hidden.` : undefined}>
          {!found ? <Empty icon="scan">No sensitive data was found.</Empty> : <DataTable label="What was found" head={['Where', 'What', 'Sensitivity', 'Found', 'Example', 'Result']} rows={t.findings.map(f => {
            const a = t.transformations.filter(x => x.location === f.location && x.entity_type === f.entity_type)
            return [f.location.replace(/^\*\./, ''), f.label, SENSITIVITY[f.level], f.count, <span className="soft">{f.examples.join(', ')}</span>, <span title={a.map(x => x.reason).join('; ')}>{a.length ? a.map(x => ACTION[x.action]).join(', ') : 'Kept'}{a.some(x => x.mandatory) ? ' (required)' : ''}</span>] })} />}</Card>}
        {view === 'report' && <div className="stack">{t.jobs.length ? t.jobs.map((j, i) => <JobView key={j.id} job={j} task={t} open={i === 0} reload={reload} again={i === 0 && mayWrite ? run : undefined} busy={busy} />) : <Card><Empty icon="pen">No report yet. Check what the AI sees, then choose Write report.</Empty></Card>}</div>}
      </motion.div>
      <AnimatePresence>{mayWrite && !t.jobs.length && <motion.div className="dock" initial={{ y: 60, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 60, opacity: 0 }} transition={{ ...spring, delay: .5 }}>
        <span className="hide-s">Only the protected data is sent.</span><Button look="main-act" icon="pen" onClick={run} disabled={busy}>Write report</Button></motion.div>}</AnimatePresence>
    </div></Page>
}

function Scoring({ t, blocked }: { t: Task; blocked: boolean }) {
  const [open, setOpen] = useState(false), after: Dim[] | null = blocked ? null : t.after
  return <div><Button size="tiny" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Hide the scoring' : 'How this was scored'}</Button><Reveal open={open}><div style={{ paddingTop: '.75rem' }}>
    {!blocked && t.status === 'APPROVED' && <ul style={{ paddingInlineStart: '1.125rem', marginBottom: '.75rem' }} className="measure">{t.reasons.map(r => <li key={r.reason}>{r.reason}</li>)}</ul>}
    <DataTable label="Risk scoring" head={after ? ['Measure', 'Weight', 'Before', 'After', 'Why'] : ['Measure', 'Weight', 'Score', 'Why']} rows={t.before.map((d, i) => after ? [d.label, `${d.weight}%`, d.score, after[i].score, after[i].why] : [d.label, `${d.weight}%`, d.score, d.why])} /></div></Reveal></div>
}

function Preview({ data, total }: { data: any; total: number }) {
  if (typeof data === 'string') return <p dir="auto" className="measure" style={{ whiteSpace: 'pre-wrap', maxHeight: '26rem', overflow: 'auto', lineHeight: 1.75 }} tabIndex={0}><WithTokens text={data} /></p>
  if (Array.isArray(data) && data.every(r => r && typeof r === 'object' && !Array.isArray(r))) {
    const cols = [...new Set(data.flatMap(r => Object.keys(r)))], cell = (v: any) => v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : typeof v === 'number' ? v.toLocaleString() : String(v)
    return <><DataTable label="Protected data" head={cols} rows={data.map(r => cols.map(c => cell(r[c])))} />{total > data.length && <p className="soft small" style={{ marginTop: '.75rem' }}>First {data.length} of {total.toLocaleString()} records</p>}</>
  }
  return <pre tabIndex={0} style={{ overflow: 'auto', maxHeight: '26rem', font: 'inherit' }}><WithTokens text={JSON.stringify(data, null, 2)} /></pre>
}

function JobView({ job, task, open, reload, again, busy }: { job: Job; task: Task; open: boolean; reload: () => void; again?: () => void; busy: boolean }) {
  const { me } = useApp()
  const main = job.artifacts.find(a => !a.parent_id), files = job.artifacts.filter(a => a.parent_id && a.release === 'AVAILABLE'), ready = main?.release === 'AVAILABLE'
  const [show, setShow] = useState(open), [exporting, setExporting] = useState(false)
  useEffect(() => setShow(open), [open])
  const { data: full, error } = useApi(show && ready ? `/artifacts/${main!.id}` : null)
  return <Card className={ready && show ? 'ai' : ''}>
    <div className="row" style={{ justifyContent: 'space-between' }}><div className="row"><Status value={main && !ready ? main.release : job.status} /><span className="soft small">{when(job.created_at)}{job.latency_ms != null && `, ${job.model}, ${job.latency_ms < 1000 ? 'under a second' : `${Math.round(job.latency_ms / 1000)} seconds`}`}</span></div>
      <div className="row">{active(job) && <Button size="tiny" onClick={() => api(`/ai/jobs/${job.id}/cancel`, { method: 'POST' }).then(reload, reload)}>Stop</Button>}
        {ready && !open && <Button size="tiny" onClick={() => setShow(!show)} aria-expanded={show}>{show ? 'Hide' : 'Show'}</Button>}
        {again && <Button icon="pen" onClick={again} disabled={busy}>Write it again</Button>}
        {ready && show && task.department === me.department && <Button look="main-act" icon="download" onClick={() => setExporting(true)}>Download</Button>}</div></div>
    {active(job) && <div style={{ marginTop: '1.25rem' }}><Loading rows={6} /></div>}
    <div className="stack" style={{ marginTop: job.error || main ? '1rem' : 0 }}>
      {(job.error || error) && <Notice tone="bad">{job.error || error}</Notice>}
      {main?.release === 'HELD' && <Notice tone="warn">The report was checked and held. A reviewer has to release it.<Findings a={main} /></Notice>}
      {main?.release === 'REJECTED' && <Notice tone="bad">A reviewer rejected this report.</Notice>}
      {ready && main!.scan_findings.length > 0 && <Notice><Findings a={main!} /></Notice>}
      {files.length > 0 && <div><h3>Files</h3>{files.map(f => <p key={f.id}><a href={`/api/v1/artifacts/${f.id}/download`}>{f.format.toUpperCase()}, {MODES[f.mode][0].toLowerCase()}</a> <span className="soft small">{f.classification}, deleted after {when(f.expires_at)}</span></p>)}</div>}
      {full?.report && <motion.article initial={{ opacity: 0, filter: 'blur(6px)' }} animate={{ opacity: 1, filter: 'blur(0px)' }} transition={{ duration: .45 }}>
        {job.provider !== 'builtin' && <p className="soft" style={{ marginBottom: '1rem' }}>Written by an AI model. Check its figures and wording against your data before you use it.</p>}<Markdown md={full.report} /></motion.article>}
    </div>
    {main && <Export key={String(exporting)} open={exporting} art={main} task={task} close={() => { setExporting(false); reload() }} />}
  </Card>
}
const Findings = ({ a }: { a: Artifact }) => <ul>{a.scan_findings.map(f => <li key={f.issue}>{f.issue}</li>)}</ul>
const MODES: Record<string, [string, string]> = { tokenized: ['With tokens only', 'Nobody can be recognised by name.'], masked: ['With partly hidden values', 'Only the last characters show, such as ****6789.'], reidentified: ['With real names and values', 'Identifies real people. PrivAI deletes its copy after 24 hours.'] }

function Export({ open, art, task, close }: { open: boolean; art: Artifact; task: Task; close: () => void }) {
  const { can, say } = useApp()
  const { data: cat } = useApi(open ? '/catalog' : null), { data: asked } = useApi<any[]>(open ? '/approvals?status=ALL' : null)
  const [mode, setMode] = useState('tokenized'), [format, setFormat] = useState('pdf'), [reason, setReason] = useState('')
  const [types, setTypes] = useState<string[]>(task.token_types.includes('PERSON') ? ['PERSON'] : task.token_types)
  const [error, setError] = useState<ApiError | null>(null), [busy, setBusy] = useState(false)
  const label = (e: string) => cat?.entities.find((x: any) => x.id === e)?.label ?? words(e)
  const approvals = asked?.filter(a => a.kind === 'detokenize' && a.target_id === task.id && a.status === 'APPROVED' && a.mine)
  async function go() {
    setBusy(true); setError(null)
    const send = (approval_id?: string) => api<Artifact>(`/artifacts/${art.id}/finalize`, { body: { mode, format, reason, entity_types: mode === 'tokenized' ? [] : types, approval_id } })
    try {
      let f: Artifact
      try { f = await send() } catch (e) { if ((e as ApiError).needsApproval && approvals?.length) f = await send(approvals[0].id); else throw e }
      window.location.assign(`/api/v1/artifacts/${f.id}/download`); say('Report downloaded'); close()
    } catch (e) { setError(e as ApiError) } finally { setBusy(false) }
  }
  async function request() {
    try {
      const { tokens } = await api<{ tokens: string[] }>(`/tasks/${task.id}/tokens?${types.map(t => `types=${t}`).join('&')}`)
      await api('/tokenization/detokenize/request', { body: { task_id: task.id, tokens, reason } }); say('Request sent to the reviewers'); close()
    } catch (e) { setError(e as ApiError) }
  }
  const real = mode !== 'tokenized'
  return <Sheet open={open} title="Download report" onClose={close} footer={<><Button onClick={close}>Cancel</Button><Button look="main-act" onClick={go} disabled={busy || (real && (!types.length || reason.trim().length < 5))}>{busy ? 'Preparing' : 'Download'}</Button></>}>
    <div className="stack" role="radiogroup" aria-label="What the file contains" style={{ gap: '.5rem' }}>{Object.entries(MODES).map(([k, [name, about]]) => <Check key={k} pick radio="mode" checked={mode === k} disabled={k !== 'tokenized' && (!can('detokenize') || !task.token_types.length)} onChange={() => { setMode(k); setError(null) }}><b>{name}</b><br /><span className="soft small">{about}</span></Check>)}</div>
    <Reveal open={real}><div className="stack"><div><h3>Values to restore</h3>{task.token_types.map(e => <Check key={e} checked={types.includes(e)} onChange={c => setTypes(c ? [...types, e] : types.filter(x => x !== e))}>{label(e)}</Check>)}</div>
      <TextField label="Reason" required value={reason} onChange={setReason} hint="At least 5 characters. Recorded in the audit trail." /></div></Reveal>
    <SelectField label="Format" value={format} onChange={setFormat} options={[['pdf', 'PDF'], ['docx', 'Word'], ['xlsx', 'Excel, with the data'], ['csv', 'CSV, data only'], ['html', 'Web page'], ['json', 'JSON']]} />
    {error && <Notice tone={error.needsApproval ? 'warn' : 'bad'} action={error.needsApproval ? <Button size="tiny" onClick={request}>Ask for approval</Button> : undefined}>{error.message}</Notice>}
  </Sheet>
}
