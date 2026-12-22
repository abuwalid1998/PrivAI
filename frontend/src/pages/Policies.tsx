import { Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, TextField, Typography } from '@mui/material'
import { useState } from 'react'
import { api, useApi, when, words } from '../api'
import { useApp } from '../App'
import { DataTable, Loading, Page, Panel, Status } from '../components/ui'

const ACTIONS: [string, string][] = [['RETAIN', 'Keep'], ['GENERALIZE', 'Make less precise'], ['MASK', 'Hide partly'], ['TOKENIZE', 'Replace with a token'], ['REDACT', 'Remove'], ['BLOCK', 'Block the task']]
const act = (a: string) => ACTIONS.find(x => x[0] === a)?.[1] ?? a
const LEVELS = ['Public', 'Internal', 'Confidential', 'Restricted', 'Critical']
const STRATEGY: [string, string][] = [['random', 'New token for every task'], ['session', 'Same token within a task, expires soon'], ['deterministic', 'Same token across tasks']]
const REACH: [string, string][] = [['task', 'This task'], ['department', 'The department'], ['institution', 'The whole institution']]
const list = (s: string) => s.split(',').map(x => x.trim()).filter(Boolean)
const TRY = '[{"customer_name": "Ahmad Khalil", "account_number": "123456789", "balance": 4500, "country": "Palestine"}]'

export default function Policies() {
  const { can, say } = useApp()
  const { data, error, reload } = useApi<any[]>('/policies')
  const { data: cat } = useApi('/catalog')
  const [edit, setEdit] = useState<any>(null)
  const [fail, setFail] = useState('')
  const label = (e: string) => cat?.entities.find((x: any) => x.id === e)?.label ?? e
  const run = (p: Promise<any>, msg: string) => p.then(() => { say(msg); setFail(''); reload() }, e => setFail(e.message))
  const open = async (id: string) => setEdit(await api(`/policies/${id}`))
  if (edit && cat) return <Editor start={edit} cat={cat} label={label} close={() => { setEdit(null); reload() }} />
  return <Page title="Policies" lead="A policy says what happens to each kind of data before an AI sees it. Published versions never change; an edit creates a new version that someone else approves.">
    {fail && <Alert severity="error" sx={{ mb: 2 }}>{fail}</Alert>}
    <Panel>{!data ? <Loading error={error} /> : <DataTable head={['Policy', 'Version', 'Status', 'Rules', 'Created', '']} rows={data.map(p => [p.name, p.version, <Status value={p.status} />, p.rules, when(p.created_at), <Box sx={{ display: 'flex', gap: .5, flexWrap: 'wrap' }}>
      <Button size="small" onClick={() => open(p.id)}>{can('policy.write') ? 'Open and edit' : 'Open'}</Button>
      {p.status === 'DRAFT' && can('policy.write') && <Button size="small" variant="outlined" onClick={() => run(api(`/policies/${p.id}/submit`, { method: 'POST' }), 'Sent for approval')}>Send for approval</Button>}
      {p.status === 'PENDING' && can('policy.approve') && <><Button size="small" variant="contained" onClick={() => run(api(`/policies/${p.id}/decide`, { body: { approve: true } }), 'Published')}>Publish</Button>
        <Button size="small" color="error" onClick={() => run(api(`/policies/${p.id}/decide`, { body: { approve: false } }), 'Rejected')}>Reject</Button></>}</Box>])} />}</Panel>
    {can('policy.write') && cat && <Dictionary cat={cat} label={label} />}
  </Page>
}

function Editor({ start, cat, label, close }: any) {
  const { can, say } = useApp()
  const [name, setName] = useState(start.name)
  const [doc, setDoc] = useState(start.document)
  const [rule, setRule] = useState<{ i: number; r: any } | null>(null)
  const [error, setError] = useState('')
  const [sample, setSample] = useState(TRY)
  const [sim, setSim] = useState<any>(null)
  const write = can('policy.write')
  const { data: providers } = useApi<any[]>('/ai/providers')
  const put = (k: string, v: any) => setDoc({ ...doc, [k]: v })
  async function save() { try { const p = await api('/policies', { body: { name, document: doc } }); say(`Saved as draft version ${p.version}`); close() } catch (e) { setError((e as Error).message) } }
  async function test() {
    let source: any = sample
    try { source = JSON.parse(sample) } catch { /* plain text is fine */ }
    try { setSim(await api('/policies/simulate', { body: { source, document: doc } })); setError('') } catch (e) { setError((e as Error).message) }
  }
  return <Page title={`${start.name}, version ${start.version}`} lead={start.status === 'ACTIVE' ? 'This version is active. Saving creates a new draft.' : undefined} action={<Box><Button onClick={close}>Back to policies</Button>{write && <Button variant="contained" onClick={save}>Save as new version</Button>}</Box>}>
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    <Panel title="Rules" note="A required rule always wins. After that, the more specific rule wins, then the stricter one.">
      <DataTable head={['Applies to', 'Action', 'Required', 'Who may restore', '']} rows={doc.rules.map((r: any, i: number) => [[r.field && `Field ${r.field}`, r.entity_type && label(r.entity_type)].filter(Boolean).join(', '), act(r.action), r.mandatory ? 'Yes' : 'No',
        r.action === 'TOKENIZE' ? (r.reidentify_roles.map(words).join(', ') || 'Nobody') : '', write && <Box sx={{ whiteSpace: 'nowrap' }}><Button size="small" onClick={() => setRule({ i, r: { ...r } })}>Edit</Button><Button size="small" color="error" onClick={() => put('rules', doc.rules.filter((_: any, j: number) => j !== i))}>Delete</Button></Box>])} />
      {write && <Button variant="outlined" sx={{ mt: 1 }} onClick={() => setRule({ i: -1, r: { id: `R${String(Date.now()).slice(-6)}`, field: '', entity_type: 'PERSON', action: 'TOKENIZE', mandatory: false, token_strategy: 'random', consistency: 'task', generalize_to: 'month', reidentify_roles: ['ANALYST'], departments: [], purposes: [], roles: [], providers: [] } })}>Add rule</Button>}
    </Panel>
    <Panel title="When no rule matches" note="What to do with sensitive data that no rule mentions.">
      <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>{LEVELS.map((l, i) => <TextField key={l} select size="small" label={l} disabled={!write} value={doc.default_actions[i]} sx={{ minWidth: 180 }} onChange={e => put('default_actions', doc.default_actions.map((x: string, j: number) => j === i ? e.target.value : x))}>
        {ACTIONS.filter(a => i < 4 || ['BLOCK', 'REDACT'].includes(a[0])).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}</TextField>)}</Box>
    </Panel>
    <Panel title="Limits">
      <Box sx={{ display: 'grid', gridTemplateColumns: { sm: '1fr 1fr' }, gap: 2 }}>
        <TextField label="Tasks people can choose" disabled={!write} defaultValue={doc.purposes.join(', ')} onBlur={e => put('purposes', list(e.target.value).map(x => x.toUpperCase().replace(/\s+/g, '_')))} helperText="Separate with commas" />
        <TextField select label="Allowed AI" disabled={!write} value={doc.allowed_providers} slotProps={{ select: { multiple: true } }} onChange={e => put('allowed_providers', e.target.value)}>{[...new Set([...(providers ?? []).map(p => p.id), ...doc.allowed_providers])].map((id: any) => <MenuItem key={id} value={id}>{providers?.find(p => p.id === id)?.label ?? id}</MenuItem>)}</TextField>
        {([['retention_days', 'Keep reports for (days)'], ['token_days', 'Keep tokens for (days)']] as const).map(([k, l]) => <TextField key={k} label={l} type="number" disabled={!write} value={doc[k]} onChange={e => put(k, +e.target.value)} />)}
        <TextField label="Approval needed above this many restored values" type="number" disabled={!write} value={doc.bulk_detokenize_threshold ?? ''} placeholder="Server default" onChange={e => put('bulk_detokenize_threshold', e.target.value === '' ? null : +e.target.value)} />
        <Box sx={{ display: 'flex', gap: 1 }}>{([['allow', 'Allow below'], ['controls', 'Controls below'], ['review', 'Review below'], ['block', 'Block from']] as const).map(([k, l]) => <TextField key={k} label={l} type="number" disabled={!write} value={doc.thresholds[k]} onChange={e => put('thresholds', { ...doc.thresholds, [k]: +e.target.value })} />)}</Box>
      </Box>
    </Panel>
    {(can('policy.write') || can('policy.approve')) && <Panel title="Try it" note="Test the rules above on sample data. Nothing is stored.">
      <TextField fullWidth multiline minRows={3} label="Sample data (JSON or text)" value={sample} onChange={e => setSample(e.target.value)} slotProps={{ htmlInput: { dir: 'auto' } }} />
      <Button variant="outlined" sx={{ mt: 1.5 }} onClick={test}>Test rules</Button>
      {sim && <Box sx={{ mt: 2 }}><Status value={sim.status} /><Typography sx={{ my: 1 }}>Risk {sim.original_score} before, {sim.residual_score} after.</Typography>
        <ul>{sim.reasons.map((r: any) => <li key={r.reason}>{r.reason}</li>)}</ul>{sim.result != null && <DataTable head={['Result']} rows={(Array.isArray(sim.result) ? sim.result : [sim.result]).slice(0, 10).map((r: any) => [typeof r === 'string' ? r : JSON.stringify(r)])} />}</Box>}
    </Panel>}
    {rule && <RuleDialog rule={rule.r} cat={cat} close={() => setRule(null)} done={(r: any) => { put('rules', rule.i < 0 ? [...doc.rules, r] : doc.rules.map((x: any, j: number) => j === rule.i ? r : x)); setRule(null) }} />}
  </Page>
}

function RuleDialog({ rule, cat, close, done }: any) {
  const [r, setR] = useState(rule)
  const set = (k: string, v: any) => setR({ ...r, [k]: v })
  const secret = ['PASSWORD', 'API_KEY', 'PRIVATE_KEY'].includes(r.entity_type)
  return <Dialog open onClose={close} fullWidth maxWidth="sm"><DialogTitle>Rule</DialogTitle><DialogContent sx={{ display: 'grid', gap: 2, '& > :first-of-type': { mt: 1 } }}>
    <TextField select label="Kind of data" value={r.entity_type} onChange={e => set('entity_type', e.target.value)}><MenuItem value="">Any</MenuItem>{cat.entities.map((e: any) => <MenuItem key={e.id} value={e.id}>{e.label}</MenuItem>)}</TextField>
    <TextField label="Field name" value={r.field} onChange={e => set('field', e.target.value)} helperText="Leave empty to match every field. Use * as a wildcard." />
    <TextField select label="Action" value={r.action} onChange={e => set('action', e.target.value)}>{ACTIONS.filter(a => !secret || ['BLOCK', 'REDACT'].includes(a[0])).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}</TextField>
    {r.action === 'GENERALIZE' && <TextField select label="Shorten to" value={r.generalize_to} onChange={e => set('generalize_to', e.target.value)}>{[['month', 'Month'], ['year', 'Year'], ['decade', 'Decade'], ['range', 'Number range']].map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}</TextField>}
    {r.action === 'TOKENIZE' && <>
      <TextField select label="Tokens" value={r.token_strategy} onChange={e => setR({ ...r, token_strategy: e.target.value, consistency: e.target.value === 'deterministic' ? 'department' : 'task' })}>{STRATEGY.map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}</TextField>
      {r.token_strategy === 'deterministic' && <TextField select label="Same token across" value={r.consistency} onChange={e => set('consistency', e.target.value)} helperText="Wider reach makes records easier to link">{REACH.map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}</TextField>}
      <FormControlLabel control={<Checkbox checked={r.reidentify_roles.includes('ANALYST')} onChange={(_, c) => set('reidentify_roles', c ? ['ANALYST'] : [])} />} label="Analysts may restore the real value" /></>}
    <TextField label="Only for departments" defaultValue={r.departments.join(', ')} onBlur={e => set('departments', list(e.target.value))} helperText="Leave empty for all. Separate with commas." />
    <FormControlLabel control={<Checkbox checked={r.mandatory} onChange={(_, c) => set('mandatory', c)} />} label="Required: no other rule can weaken this" />
  </DialogContent><DialogActions><Button onClick={close}>Cancel</Button><Button variant="contained" disabled={!r.field && !r.entity_type} onClick={() => done(r)}>Keep rule</Button></DialogActions></Dialog>
}

function Dictionary({ cat, label }: any) {
  const { data, reload } = useApi<any[]>('/dictionary')
  const [t, setT] = useState({ term: '', entity_type: 'INSTITUTIONAL_TERM', match: 'value' })
  const [error, setError] = useState('')
  const add = () => api('/dictionary', { body: t }).then(() => { setT({ ...t, term: '' }); setError(''); reload() }, e => setError(e.message))
  return <Panel title="Your institution's own terms" note="Project names, code words or column names that PrivAI should treat as sensitive.">
    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'flex-start' }}>
      <TextField size="small" label="Term" value={t.term} onChange={e => setT({ ...t, term: e.target.value })} />
      <TextField size="small" select label="Found in" value={t.match} onChange={e => setT({ ...t, match: e.target.value })} sx={{ minWidth: 150 }}><MenuItem value="value">The data</MenuItem><MenuItem value="field">A column name</MenuItem></TextField>
      <TextField size="small" select label="Treat as" value={t.entity_type} onChange={e => setT({ ...t, entity_type: e.target.value })} sx={{ minWidth: 210 }}>{cat.entities.map((e: any) => <MenuItem key={e.id} value={e.id}>{e.label}</MenuItem>)}</TextField>
      <Button variant="outlined" onClick={add} disabled={t.term.trim().length < 2}>Add term</Button></Box>
    {error && <Alert severity="error" sx={{ mt: 1 }}>{error}</Alert>}
    {!!data?.length && <DataTable head={['Term', 'Found in', 'Treated as', '']} rows={data.map(d => [d.term, d.match === 'field' ? 'A column name' : 'The data', label(d.entity_type), <Button size="small" color="error" onClick={() => api(`/dictionary/${d.id}`, { method: 'DELETE' }).then(reload)}>Remove</Button>])} />}
  </Panel>
}
