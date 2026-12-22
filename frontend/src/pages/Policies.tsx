import { useState } from 'react'
import { api, count, useApi, when, words } from '../api'
import { Page, useApp } from '../App'
import { DataTable, WithTokens } from '../components/data'
import { Button, Card, Check, Empty, Icon, Loading, Notice, Rows, SelectField, Sheet, Status, TextField, type Option } from '../components/kit'

const ACTIONS: [string, string][] = [['RETAIN', 'Keep'], ['GENERALIZE', 'Make less precise'], ['MASK', 'Hide partly'], ['TOKENIZE', 'Replace with a token'], ['REDACT', 'Remove'], ['BLOCK', 'Block the task']]
const act = (a: string) => ACTIONS.find(x => x[0] === a)?.[1] ?? a
const LEVELS = ['Public', 'Internal', 'Confidential', 'Restricted', 'Critical']
const STRATEGY: Option[] = [['random', 'New token for every task'], ['session', 'Same token within a task, expires soon'], ['deterministic', 'Same token across tasks']]
const REACH: Option[] = [['task', 'This task'], ['department', 'The department'], ['institution', 'The whole institution']]
const list = (s: string) => s.split(',').map(x => x.trim()).filter(Boolean)
const TRY = '[{"customer_name": "Ahmad Khalil", "account_number": "123456789", "balance": 4500, "country": "Palestine"}]'

export default function Policies() {
  const { can, say } = useApp()
  const { data, error, reload } = useApi<any[]>('/policies'), { data: cat } = useApi('/catalog')
  const [edit, setEdit] = useState<any>(null), [fail, setFail] = useState('')
  const label = (e: string) => cat?.entities.find((x: any) => x.id === e)?.label ?? e
  const run = (p: Promise<any>, msg: string) => p.then(() => { say(msg); setFail(''); reload() }, e => setFail(e.message))
  const open = (id: string) => api(`/policies/${id}`).then(p => { setEdit(p); setFail(''); window.scrollTo(0, 0) }, e => setFail(e.message))
  if (edit && cat) return <Editor key={edit.id} start={edit} cat={cat} label={label} close={() => { setEdit(null); reload() }} />
  return <Page title="Policies" help="policies" lead="A policy says what happens to each kind of data before an AI sees it. A published version never changes. An edit makes a new version, and someone else approves it.">
    <div className="stack" style={{ gap: '1.25rem' }}>{fail && <Notice tone="bad">{fail}</Notice>}
      <Card>{!data ? <Loading error={error} retry={reload} /> : !data.length ? <Empty icon="policies">No policies yet.</Empty> : <Rows>{data.map(p => <div key={p.id} className="item" style={{ flexWrap: 'wrap' }}>
        <span className="glyph hide-s"><Icon name="policies" /></span><span className="grow" style={{ minWidth: '11rem' }}><b>{p.name}, version {p.version}</b><br /><span className="soft small">{count(p.rules, 'rule')}, {when(p.created_at)}</span></span><Status value={p.status} />
        <span className="row" style={{ gap: '.5rem' }}>
          {p.status === 'DRAFT' && can('policy.write') && <Button size="tiny" look="main-act" onClick={() => run(api(`/policies/${p.id}/submit`, { method: 'POST' }), 'Sent for approval')}>Send for approval</Button>}
          {p.status === 'PENDING' && can('policy.approve') && <><Button size="tiny" look="main-act" onClick={() => run(api(`/policies/${p.id}/decide`, { body: { approve: true } }), 'Published')}>Publish</Button><Button size="tiny" look="risky" onClick={() => run(api(`/policies/${p.id}/decide`, { body: { approve: false } }), 'Rejected')}>Reject</Button></>}
          <Button size="tiny" onClick={() => open(p.id)}>{can('policy.write') ? 'Open and edit' : 'Open'}</Button></span></div>)}</Rows>}</Card>
      {can('policy.write') && cat && <Dictionary cat={cat} label={label} />}</div>
  </Page>
}

function Editor({ start, cat, label, close }: any) {
  const { can, say } = useApp()
  const [name] = useState(start.name), [doc, setDoc] = useState(start.document)
  const [rule, setRule] = useState<{ i: number; r: any } | null>(null), [ruleOpen, setRuleOpen] = useState(false)
  const [error, setError] = useState(''), [sample, setSample] = useState(TRY), [sim, setSim] = useState<any>(null), [leaving, setLeaving] = useState(false)
  const write = can('policy.write'), changed = JSON.stringify(doc) !== JSON.stringify(start.document)
  const { data: providers } = useApi<any[]>('/ai/providers')
  const put = (k: string, v: any) => setDoc({ ...doc, [k]: v }), num = (k: string) => (v: string) => put(k, +v)
  const edit = (i: number, r: any) => { setRule({ i, r }); setRuleOpen(true) }
  async function save() { try { const p = await api('/policies', { body: { name, document: doc } }); say(`Saved as draft version ${p.version}`); close() } catch (e) { setError((e as Error).message); window.scrollTo({ top: 0, behavior: 'smooth' }) } }
  async function test() {
    let source: any = sample
    try { source = JSON.parse(sample) } catch { /* plain text is fine */ }
    try { setSim(await api('/policies/simulate', { body: { source, document: doc } })); setError('') } catch (e) { setError((e as Error).message) }
  }
  const all = [...new Set<string>([...(providers ?? []).map(p => p.id), ...doc.allowed_providers])]
  return <Page title={`${start.name}, version ${start.version}`} back={[() => changed ? setLeaving(true) : close(), 'Policies']} help="policies" lead={start.status === 'ACTIVE' && write ? 'This version is active. Saving makes a new draft and leaves this one as it is.' : undefined} action={write && <Button look="main-act" onClick={save} disabled={!changed}>Save as new version</Button>}>
    <div className="stack" style={{ gap: '1.25rem' }}>{error && <Notice tone="bad">{error}</Notice>}
      <Card title="Rules" note="A required rule always wins. After that the more specific rule wins, then the stricter one.">
        <ul className="list">{doc.rules.map((r: any, i: number) => <li key={r.id ?? i}><div className="item" style={{ flexWrap: 'wrap' }}><span className="grow" style={{ minWidth: '11rem' }}><b>{[r.field && `Field ${r.field}`, r.entity_type && label(r.entity_type)].filter(Boolean).join(', ')}</b><br />
          <span className="soft small">{act(r.action)}{r.mandatory && ', required'}{r.action === 'TOKENIZE' && `, ${r.reidentify_roles.length ? `${r.reidentify_roles.map(words).join(' and ').toLowerCase()} may restore` : 'nobody may restore'}`}{r.departments.length > 0 && `, only ${r.departments.join(', ')}`}</span></span>
          {write && <><Button size="tiny" onClick={() => edit(i, { ...r })}>Edit</Button><Button size="tiny" look="bare risky" onClick={() => put('rules', doc.rules.filter((_: any, j: number) => j !== i))} aria-label={`Delete the rule for ${r.entity_type ? label(r.entity_type) : r.field}`}>Delete</Button></>}</div></li>)}</ul>
        {write && <Button icon="plus" className="" onClick={() => edit(-1, { id: `R${String(Date.now()).slice(-6)}`, field: '', entity_type: 'PERSON', action: 'TOKENIZE', mandatory: false, token_strategy: 'random', consistency: 'task', generalize_to: 'month', reidentify_roles: ['ANALYST'], departments: [], purposes: [], roles: [], providers: [] })}>Add rule</Button>}</Card>
      <Card title="When no rule matches" note="What to do with sensitive data that no rule mentions, by how sensitive it is.">
        <div className="form" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 11rem), 1fr))' }}>{LEVELS.map((l, i) => <SelectField key={l} label={l} disabled={!write} value={doc.default_actions[i]} onChange={v => put('default_actions', doc.default_actions.map((x: string, j: number) => j === i ? v : x))} options={ACTIONS.filter(a => i < 4 || ['BLOCK', 'REDACT'].includes(a[0]))} />)}</div></Card>
      <Card title="Limits"><div className="stack">
        <div className="form"><TextField className="full" label="Tasks people can choose" disabled={!write} defaultValue={doc.purposes.join(', ')} onBlur={(e: any) => put('purposes', list(e.target.value).map(x => x.toUpperCase().replace(/\s+/g, '_')))} hint="Separate with commas" />
          <TextField label="Keep reports for (days)" type="number" disabled={!write} value={doc.retention_days} onChange={num('retention_days')} /><TextField label="Keep tokens for (days)" type="number" disabled={!write} value={doc.token_days} onChange={num('token_days')} />
          <TextField label="Restoring more values than this needs approval" type="number" disabled={!write} value={doc.bulk_detokenize_threshold ?? ''} placeholder="Server default" onChange={v => put('bulk_detokenize_threshold', v === '' ? null : +v)} /></div>
        <div role="group" aria-label="Allowed AI"><h3>Allowed AI</h3>{all.map(id => <Check key={id} disabled={!write} checked={doc.allowed_providers.includes(id)} onChange={c => put('allowed_providers', c ? [...doc.allowed_providers, id] : doc.allowed_providers.filter((x: string) => x !== id))}>{providers?.find(p => p.id === id)?.label ?? id}</Check>)}</div>
        <div><h3>Remaining risk, from 0 to 100</h3><div className="form" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(8.5rem, 1fr))', marginTop: '.5rem' }}>{([['allow', 'Allow below'], ['controls', 'Controls below'], ['review', 'Review below'], ['block', 'Block from']] as const).map(([k, l]) => <TextField key={k} label={l} type="number" min={0} max={100} disabled={!write} value={doc.thresholds[k]} onChange={v => put('thresholds', { ...doc.thresholds, [k]: +v })} />)}</div></div></div></Card>
      {(can('policy.write') || can('policy.approve')) && <Card title="Try it" note="Test the rules above on made-up data. Nothing is stored."><div className="stack">
        <TextField label="Sample data (JSON or text)" area rows={4} value={sample} onChange={setSample} dir="auto" /><div><Button onClick={test}>Test rules</Button></div>
        {sim && <div className="stack sealing" key={JSON.stringify(sim).length + String(sim.residual_score)} style={{ gap: '.5rem' }}><div className="row"><Status value={sim.status} /><span>Risk {sim.original_score} before, {sim.residual_score} after</span></div><ul style={{ paddingInlineStart: '1.125rem' }}>{sim.reasons.map((r: any) => <li key={r.reason}>{r.reason}</li>)}</ul>
          {sim.result != null && (Array.isArray(sim.result) ? sim.result : [sim.result]).slice(0, 10).map((r: any, i: number) => <p key={i} style={{ padding: '.75rem 1rem', borderRadius: '.875rem', background: 'var(--well)', overflowWrap: 'anywhere' }} dir="auto"><WithTokens text={typeof r === 'string' ? r : JSON.stringify(r, null, 1)} /></p>)}</div>}</div></Card>}
    </div>
    <RuleSheet key={rule ? rule.r.id + ruleOpen : 'none'} open={ruleOpen} rule={rule?.r} cat={cat} close={() => setRuleOpen(false)} done={(r: any) => { put('rules', rule!.i < 0 ? [...doc.rules, r] : doc.rules.map((x: any, j: number) => j === rule!.i ? r : x)); setRuleOpen(false) }} />
    <Sheet open={leaving} title="Leave without saving?" onClose={() => setLeaving(false)} footer={<><Button onClick={() => setLeaving(false)}>Keep editing</Button><Button look="danger" onClick={close}>Discard changes</Button></>}><p>Your changes to this policy have not been saved.</p></Sheet>
  </Page>
}

function RuleSheet({ open, rule, cat, close, done }: any) {
  const [r, setR] = useState(rule)
  const [only, setOnly] = useState<string>(rule?.departments.join(', ') ?? '')
  if (!r) return null
  const set = (k: string, v: any) => setR({ ...r, [k]: v }), secret = ['PASSWORD', 'API_KEY', 'PRIVATE_KEY'].includes(r.entity_type)
  return <Sheet open={open} title="Rule" onClose={close} footer={<><Button onClick={close}>Cancel</Button><Button look="main-act" disabled={!r.field && !r.entity_type} onClick={() => done({ ...r, departments: list(only) })}>Keep rule</Button></>}>
    <SelectField label="Kind of data" value={r.entity_type} onChange={v => setR({ ...r, entity_type: v, ...(['PASSWORD', 'API_KEY', 'PRIVATE_KEY'].includes(v) && !['BLOCK', 'REDACT'].includes(r.action) ? { action: 'BLOCK' } : {}) })} options={[['', 'Any'], ...cat.entities.map((e: any) => [e.id, e.label] as const)]} />
    <TextField label="Field name" value={r.field} onChange={v => set('field', v)} hint="Leave empty to match every field. Use * as a wildcard." />
    <SelectField label="Action" value={r.action} onChange={v => set('action', v)} options={ACTIONS.filter(a => !secret || ['BLOCK', 'REDACT'].includes(a[0]))} />
    {r.action === 'GENERALIZE' && <SelectField label="Shorten to" value={r.generalize_to} onChange={v => set('generalize_to', v)} options={[['month', 'Month'], ['year', 'Year'], ['decade', 'Decade'], ['range', 'Number range']]} />}
    {r.action === 'TOKENIZE' && <><SelectField label="Tokens" value={r.token_strategy} onChange={v => setR({ ...r, token_strategy: v, consistency: v === 'deterministic' ? 'department' : 'task' })} options={STRATEGY} />
      {r.token_strategy === 'deterministic' && <SelectField label="Same token across" value={r.consistency} onChange={v => set('consistency', v)} hint="Wider reach makes records easier to link" options={REACH} />}
      <Check checked={r.reidentify_roles.includes('ANALYST')} onChange={c => set('reidentify_roles', c ? ['ANALYST'] : [])}>Analysts may restore the real value</Check></>}
    <TextField label="Only for departments" value={only} onChange={setOnly} hint="Leave empty for all. Separate with commas." />
    <Check checked={r.mandatory} onChange={c => set('mandatory', c)}><b>Required</b><br /><span className="soft small">No other rule can weaken this one</span></Check>
  </Sheet>
}

function Dictionary({ cat, label }: any) {
  const { data, reload } = useApi<any[]>('/dictionary', true)
  const [t, setT] = useState({ term: '', entity_type: 'INSTITUTIONAL_TERM', match: 'value' }), [error, setError] = useState('')
  const add = () => api('/dictionary', { body: t }).then(() => { setT({ ...t, term: '' }); setError(''); reload() }, e => setError(e.message))
  return <Card title="Your own terms" note="Project names, code words or column names that PrivAI should treat as sensitive."><div className="stack">
    <form className="inline-form" onSubmit={e => { e.preventDefault(); add() }}><TextField label="Term" value={t.term} onChange={v => setT({ ...t, term: v })} /><SelectField label="Found in" value={t.match} onChange={v => setT({ ...t, match: v })} options={[['value', 'The data'], ['field', 'A column name']]} />
      <SelectField label="Treat as" value={t.entity_type} onChange={v => setT({ ...t, entity_type: v })} options={cat.entities.map((e: any) => [e.id, e.label] as const)} /><Button type="submit" disabled={t.term.trim().length < 2}>Add term</Button></form>
    {error && <Notice tone="bad">{error}</Notice>}
    {!!data?.length && <DataTable label="Your own terms" head={['Term', 'Found in', 'Treated as', '']} rows={data.map(d => [<b>{d.term}</b>, d.match === 'field' ? 'A column name' : 'The data', label(d.entity_type), <Button size="tiny" look="bare risky" aria-label={`Remove ${d.term}`} onClick={() => api(`/dictionary/${d.id}`, { method: 'DELETE' }).then(reload, e => setError(e.message))}>Remove</Button>])} />}</div></Card>
}
