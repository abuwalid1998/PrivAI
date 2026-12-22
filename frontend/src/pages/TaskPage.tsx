import { Alert, Box, Button, Checkbox, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, LinearProgress, MenuItem, Radio, RadioGroup, TextField, Typography } from '@mui/material'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError, useApi, when, words, type Artifact, type Dim, type Job, type Task } from '../api'
import { useApp } from '../App'
import { DataTable, Loading, Page, Panel, Report, RiskRuler, Status, WithTokens } from '../components/ui'
import { ink } from '../theme'

const ACTION: Record<string, string> = { TOKENIZE: 'Replaced with a token', REDACT: 'Removed', MASK: 'Partly hidden', GENERALIZE: 'Made less precise', BLOCK: 'Not allowed', RETAIN: 'Kept' }

export default function TaskPage() {
  const { id } = useParams()
  const { can, me } = useApp()
  const { data: t, error, reload } = useApi<Task>(`/tasks/${id}`)
  const [busy, setBusy] = useState(false)
  const [fail, setFail] = useState('')
  const running = t?.jobs.some(j => j.status === 'QUEUED' || j.status === 'RUNNING')
  useEffect(() => { if (running) { const h = setInterval(reload, 1500); return () => clearInterval(h) } }, [running, reload])
  if (!t) return <Loading error={error} />
  const blocked = t.status === 'BLOCKED', drop = t.risk_reduction
  async function run() {
    setBusy(true); setFail('')
    try { await api('/ai/execute', { body: { task_id: id }, headers: { 'idempotency-key': crypto.randomUUID?.() ?? String(Date.now()) } }); await reload() } catch (e) { setFail((e as Error).message) } finally { setBusy(false) }
  }
  return <Page title={words(t.purpose)} lead={<>{t.source}, {t.records.toLocaleString()} {t.records === 1 ? 'record' : 'records'}, started {when(t.created_at)} under policy version {t.policy_version}. <Link to="/" style={{ color: ink.petrol }}>All reports</Link></>} action={<Status value={t.status} />}>
    <Panel title={blocked ? 'This data cannot be used' : t.status === 'REVIEW' ? 'A reviewer has to approve this first' : drop != null && drop > 0 ? `Risk is ${Math.round(drop)}% lower after protection` : 'Risk after protection'}>
      <RiskRuler before={t.original_score} after={t.residual_score} blocked={blocked} />
      <Box component="ul" sx={{ pl: 2.5, my: 1, maxWidth: '78ch' }}>{t.reasons.map(r => <li key={r.reason}>{r.reason}</li>)}</Box>
      <Dimensions before={t.before} after={blocked ? null : t.after} />
    </Panel>

    <Panel title="What was found and what happened to it">
      {t.findings.length === 0 ? <Typography>No sensitive data was found.</Typography> :
        <DataTable head={['Where', 'What', 'Sensitivity', 'Found', 'Example', 'Result']} rows={t.findings.map(f => {
          const a = t.transformations.filter(x => x.location === f.location && x.entity_type === f.entity_type)
          return [f.location.replace(/^\*\./, ''), f.label, ['Public', 'Internal', 'Confidential', 'Restricted', 'Critical'][f.level], f.count, <span style={{ color: ink.soft }}>{f.examples.join(', ')}</span>,
          <span title={a.map(x => x.reason).join('; ')}>{a.length ? a.map(x => ACTION[x.action]).join(', ') : 'Kept'}{a.some(x => x.mandatory) ? ' (required)' : ''}</span>]
        })} />}
    </Panel>

    {t.preview != null && <Panel title="What the AI will see" note={t.token_count > 0 ? `${t.token_count} ${t.token_count === 1 ? 'value is now a token' : 'values are now tokens'}. The same person has the same token throughout this task.` : undefined}>
      <Preview data={t.preview} total={t.records} />
      {t.instructions && <Typography sx={{ mt: 1.5 }} dir="auto"><b>Your request:</b> <WithTokens text={t.instructions} /></Typography>}
    </Panel>}

    {t.status === 'APPROVED' && <Panel title="Report">
      {t.stale && <Alert severity="info" sx={{ mb: 2 }}>{t.stale}</Alert>}
      {fail && <Alert severity="error" sx={{ mb: 2 }}>{fail}</Alert>}
      {can('ai.execute') && !t.stale && !running && t.department === me.department && <Button variant={t.jobs.length ? 'outlined' : 'contained'} size="large" onClick={run} disabled={busy}>{t.jobs.length ? 'Write it again' : 'Write report'}</Button>}
      {t.jobs.map((j, i) => <JobView key={j.id} job={j} task={t} open={i === 0} reload={reload} />)}
    </Panel>}
  </Page>
}

function Dimensions({ before, after }: { before: Dim[]; after: Dim[] | null }) {
  const [open, setOpen] = useState(false)
  return <>
    <Button size="small" onClick={() => setOpen(!open)} aria-expanded={open} sx={{ px: 0 }}>{open ? 'Hide how this was scored' : 'Show how this was scored'}</Button>
    <Collapse in={open}><DataTable head={after ? ['Measure', 'Weight', 'Before', 'After', 'Why'] : ['Measure', 'Weight', 'Score', 'Why']}
      rows={before.map((d, i) => after ? [d.label, `${d.weight}%`, d.score, after[i].score, after[i].why] : [d.label, `${d.weight}%`, d.score, d.why])} /></Collapse></>
}

function Preview({ data, total }: { data: any; total: number }) {
  if (typeof data === 'string') return <Typography dir="auto" sx={{ whiteSpace: 'pre-wrap', maxWidth: '78ch', maxHeight: 360, overflow: 'auto' }} tabIndex={0}><WithTokens text={data} /></Typography>
  if (Array.isArray(data) && data.every(r => r && typeof r === 'object' && !Array.isArray(r))) {
    const cols = [...new Set(data.flatMap(r => Object.keys(r)))]
    const cell = (v: any) => v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : typeof v === 'number' ? v.toLocaleString() : String(v)
    return <><DataTable head={cols} rows={data.map(r => cols.map(c => cell(r[c])))} />{total > data.length && <Typography color="text.secondary">First {data.length} of {total.toLocaleString()} records.</Typography>}</>
  }
  return <Box component="pre" tabIndex={0} sx={{ m: 0, overflow: 'auto', maxHeight: 360, fontFamily: 'inherit' }}><WithTokens text={JSON.stringify(data, null, 2)} /></Box>
}

function JobView({ job, task, open, reload }: { job: Job; task: Task; open: boolean; reload: () => void }) {
  const main = job.artifacts.find(a => !a.parent_id)
  const files = job.artifacts.filter(a => a.parent_id && a.release === 'AVAILABLE')
  const { data: full } = useApi(open && main?.release === 'AVAILABLE' ? `/artifacts/${main.id}` : null)
  const [exporting, setExporting] = useState(false)
  const { me } = useApp()
  return <Box sx={{ mt: 3, pt: 2, borderTop: `1px solid ${ink.line}` }}>
    <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', alignItems: 'center', color: ink.soft }}>
      <Status value={main && main.release !== 'AVAILABLE' ? main.release : job.status} /><span>{when(job.created_at)}</span>
      {job.latency_ms != null && <span>{job.model}, {job.latency_ms < 1000 ? 'under a second' : `${Math.round(job.latency_ms / 1000)} seconds`}</span>}
      {(job.status === 'QUEUED' || job.status === 'RUNNING') && <Button size="small" onClick={() => api(`/ai/jobs/${job.id}/cancel`, { method: 'POST' }).then(reload)}>Stop</Button>}
    </Box>
    {(job.status === 'QUEUED' || job.status === 'RUNNING') && <LinearProgress sx={{ my: 2 }} aria-label="Writing the report" />}
    {job.error && <Alert severity="error" sx={{ mt: 1.5 }}>{job.error}</Alert>}
    {main?.release === 'HELD' && <Alert severity="warning" sx={{ mt: 1.5 }}>The report was checked and held. A reviewer has to release it.<Findings a={main} /></Alert>}
    {main?.release === 'REJECTED' && <Alert severity="error" sx={{ mt: 1.5 }}>A reviewer rejected this report.</Alert>}
    {main?.release === 'AVAILABLE' && main.scan_findings.length > 0 && <Alert severity="info" sx={{ mt: 1.5 }}><Findings a={main} /></Alert>}
    {full?.report && job.provider !== 'builtin' && <Typography color="text.secondary" sx={{ mt: 1.5 }}>Written by an AI model. Check its figures and wording against your data before you use it.</Typography>}
    {full?.report && <Box sx={{ mt: 1 }}><Report md={full.report} /></Box>}
    {main?.release === 'AVAILABLE' && open && task.department === me.department && <Button variant="contained" sx={{ mt: 2 }} onClick={() => setExporting(true)}>Download report</Button>}
    {files.length > 0 && <Box sx={{ mt: 2 }}><Typography variant="h3">Files</Typography>{files.map(f => <Box key={f.id} sx={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
      <a href={`/api/v1/artifacts/${f.id}/download`} style={{ color: ink.petrol, fontWeight: 600 }}>{f.format.toUpperCase()}, {MODES[f.mode].toLowerCase()}</a><span style={{ color: ink.soft }}>{f.classification}, deleted after {when(f.expires_at)}</span></Box>)}</Box>}
    {exporting && main && <Export art={main} task={task} close={() => { setExporting(false); reload() }} />}
  </Box>
}
const Findings = ({ a }: { a: Artifact }) => <Box component="ul" sx={{ pl: 2.5, m: 0 }}>{a.scan_findings.map(f => <li key={f.issue}>{f.issue}</li>)}</Box>
const MODES: Record<string, string> = { tokenized: 'With tokens only', masked: 'With partly hidden values', reidentified: 'With real names and values' }

function Export({ art, task, close }: { art: Artifact; task: Task; close: () => void }) {
  const { can, say } = useApp()
  const { data: cat } = useApi('/catalog')
  const [mode, setMode] = useState('tokenized')
  const [format, setFormat] = useState('pdf')
  const [types, setTypes] = useState<string[]>(task.token_types.includes('PERSON') ? ['PERSON'] : task.token_types)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<ApiError | null>(null)
  const [busy, setBusy] = useState(false)
  const label = (e: string) => cat?.entities.find((x: any) => x.id === e)?.label ?? words(e)
  const approvals = useApi<any[]>('/approvals?status=ALL').data?.filter(a => a.kind === 'detokenize' && a.target_id === task.id && a.status === 'APPROVED' && a.mine)
  async function go() {
    setBusy(true); setError(null)
    const send = (approval_id?: string) => api<Artifact>(`/artifacts/${art.id}/finalize`, { body: { mode, format, reason, entity_types: mode === 'tokenized' ? [] : types, approval_id } })
    try {
      let f: Artifact
      try { f = await send() } catch (e) { if ((e as ApiError).needsApproval && approvals?.length) f = await send(approvals[0].id); else throw e }
      window.location.assign(`/api/v1/artifacts/${f.id}/download`); close()
    } catch (e) { setError(e as ApiError) } finally { setBusy(false) }
  }
  async function request() {
    try {
      const { tokens } = await api<{ tokens: string[] }>(`/tasks/${task.id}/tokens?${types.map(t => `types=${t}`).join('&')}`)
      await api('/tokenization/detokenize/request', { body: { task_id: task.id, tokens, reason } }); say('Request sent to the reviewers'); close()
    } catch (e) { setError(e as ApiError) }
  }
  return <Dialog open onClose={close} fullWidth maxWidth="sm"><DialogTitle>Download report</DialogTitle><DialogContent sx={{ display: 'grid', gap: 2 }}>
    <RadioGroup value={mode} onChange={e => { setMode(e.target.value); setError(null) }} aria-label="What the file contains">
      {Object.entries(MODES).map(([k, v]) => <FormControlLabel key={k} value={k} control={<Radio />} label={v} disabled={k !== 'tokenized' && (!can('detokenize') || !task.token_types.length)} />)}</RadioGroup>
    {mode !== 'tokenized' && <>
      <Box><Typography variant="h3">Restore</Typography>{task.token_types.map(e => <FormControlLabel key={e} control={<Checkbox checked={types.includes(e)} onChange={(_, c) => setTypes(c ? [...types, e] : types.filter(x => x !== e))} />} label={label(e)} />)}</Box>
      <TextField label="Reason" required value={reason} onChange={e => setReason(e.target.value)} helperText="Recorded in the audit trail" />
      {mode === 'reidentified' && <Typography color="text.secondary">This file will identify real people. PrivAI deletes its copy after 24 hours.</Typography>}</>}
    <TextField select label="Format" value={format} onChange={e => setFormat(e.target.value)}>{[['pdf', 'PDF'], ['docx', 'Word'], ['xlsx', 'Excel, with the data'], ['csv', 'CSV, data only'], ['html', 'Web page'], ['json', 'JSON']].map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}</TextField>
    {error && <Alert severity={error.needsApproval ? 'warning' : 'error'} action={error.needsApproval ? <Button color="inherit" onClick={request}>Ask for approval</Button> : undefined}>{error.message}</Alert>}
  </DialogContent><DialogActions><Button onClick={close}>Cancel</Button><Button variant="contained" onClick={go} disabled={busy || (mode !== 'tokenized' && (!types.length || reason.trim().length < 5))}>Download</Button></DialogActions></Dialog>
}
