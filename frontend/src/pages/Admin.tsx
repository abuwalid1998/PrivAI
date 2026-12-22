import { useState } from 'react'
import { api, useApi, when, words } from '../api'
import { Page, useApp } from '../App'
import { DataTable } from '../components/data'
import { Button, Card, Check, Empty, Icon, Loading, Notice, Rows, Segmented, SelectField, Sheet, Status, TextField } from '../components/kit'
import { GettingStarted } from '../components/GettingStarted'
import { Checks } from './Welcome'

const ROLES: [string, string][] = [['ANALYST', 'Protects data, writes reports, restores values the policy allows'], ['REVIEWER', 'Approves requests and policies'], ['POLICY_MANAGER', 'Writes policies'], ['AUDITOR', 'Reads the audit trail'], ['ADMIN', 'Manages people, keys and data sources. Cannot see data.']]
const TABS = { people: People, keys: Keys, sources: Sources, system: System } as const

export default function Admin() {
  const { can } = useApp()
  const [tab, setTab] = useState<keyof typeof TABS>('people'), Tab = TABS[tab]
  return <Page title="Administration" help="people"><div className="stack" style={{ gap: '1.25rem' }}>{!can('task.read') && <GettingStarted />}<div style={{ overflowX: 'auto' }}><Segmented label="Section" value={tab} onChange={v => setTab(v as any)} options={[['people', 'People'], ['keys', 'AI agents'], ['sources', 'Databases'], ['system', 'System']]} /></div><Tab /></div></Page>
}

function People() {
  const { say } = useApp()
  const { data, error, reload } = useApi<any[]>('/admin/users', true)
  const [u, setU] = useState<any>(null), [open, setOpen] = useState(false), [fail, setFail] = useState('')
  const edit = (x: any) => { setU(x); setFail(''); setOpen(true) }
  const save = () => api(u.id ? `/admin/users/${u.id}` : '/admin/users', { method: u.id ? 'PUT' : 'POST', body: { email: u.email, department: u.department, roles: u.roles, status: u.status, password: u.password || null } }).then(() => { say('Saved'); setOpen(false); reload() }, e => setFail(e.message))
  return <><Card><div className="row" style={{ justifyContent: 'space-between', marginBottom: '.5rem' }}><h2>People</h2><Button icon="plus" onClick={() => edit({ email: '', department: '', roles: ['ANALYST'], status: 'ACTIVE' })}>Add person</Button></div>
    {!data ? <Loading error={error} retry={reload} /> : <Rows>{data.map(x => <div key={x.id} className="item" style={{ flexWrap: 'wrap' }}><span className="avatar" aria-hidden>{x.email[0].toUpperCase()}</span><span className="grow" style={{ minWidth: '11rem' }}><b>{x.email}</b><br /><span className="soft small">{[x.department, x.roles.map(words).join(', ')].filter(Boolean).join(' · ')}</span></span><Status value={x.status} />{x.sso ? <span className="soft small">Managed by single sign-on</span> : <Button size="tiny" onClick={() => edit({ ...x })}>Edit</Button>}</div>)}</Rows>}</Card>
    <Sheet open={open} title={u?.id ? 'Edit person' : 'Add person'} onClose={() => setOpen(false)} footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button look="main-act" onClick={save}>Save</Button></>}>{u && <>
      <TextField label="Email" type="email" value={u.email} disabled={!!u.id} onChange={v => setU({ ...u, email: v })} /><TextField label="Department" value={u.department} onChange={v => setU({ ...u, department: v })} hint="People see only their own department's tasks" />
      <TextField label={u.id ? 'New password (leave empty to keep)' : 'Password'} type="password" autoComplete="new-password" value={u.password ?? ''} onChange={v => setU({ ...u, password: v })} hint="At least 12 characters" />
      <div role="group" aria-label="Roles"><h3>Roles</h3>{ROLES.map(([r, d]) => <Check key={r} checked={u.roles.includes(r)} onChange={c => setU({ ...u, roles: c ? [...u.roles, r] : u.roles.filter((x: string) => x !== r) })}><b>{words(r)}</b><br /><span className="soft small">{d}</span></Check>)}</div>
      {u.id && <SelectField label="Status" value={u.status} onChange={v => setU({ ...u, status: v })} options={[['ACTIVE', 'Active'], ['DISABLED', 'Disabled']]} />}{fail && <Notice tone="bad">{fail}</Notice>}</>}</Sheet></>
}

function Keys() {
  const { say } = useApp()
  const { data, error, reload } = useApi<any[]>('/admin/api-keys', true)
  const [f, setF] = useState({ name: '', department: '' }), [key, setKey] = useState(''), [fail, setFail] = useState(''), [gone, setGone] = useState<any>(null), [ask, setAsk] = useState(false)
  const add = () => api('/admin/api-keys', { body: f }).then(r => { setKey(r.key); setF({ name: '', department: '' }); setFail(''); reload() }, e => setFail(e.message))
  const copy = () => navigator.clipboard?.writeText(key).then(() => say('Key copied'), () => setFail('Copying is not allowed in this browser. Select the key and copy it yourself.'))
  return <Card title="Keys for AI agents" note="An agent can protect data and run approved tasks. It can never read an original value."><div className="stack">
    <form className="inline-form" onSubmit={e => { e.preventDefault(); add() }}><TextField label="Name" value={f.name} onChange={v => setF({ ...f, name: v })} /><TextField label="Department" value={f.department} onChange={v => setF({ ...f, department: v })} /><Button type="submit" disabled={f.name.length < 2}>Create key</Button></form>
    {fail && <Notice tone="bad">{fail}</Notice>}
    {key && <Notice onClose={() => setKey('')} action={navigator.clipboard && <Button size="tiny" onClick={copy}>Copy</Button>}>Copy this key now. It is not shown again.<br /><code style={{ overflowWrap: 'anywhere' }}>{key}</code></Notice>}
    {!data ? <Loading error={error} retry={reload} /> : !data.length ? <Empty icon="cpu">No keys yet.</Empty> : <DataTable label="Keys" head={['Name', 'Department', 'Status', 'Last used', 'Expires', '']} rows={data.map(k => [<b>{k.name}</b>, k.department, <Status value={k.status} />, k.last_used_at ? when(k.last_used_at) : 'Never', when(k.expires_at), k.status === 'ACTIVE' && <Button size="tiny" look="bare risky" onClick={() => { setGone(k); setAsk(true) }}>Revoke</Button>])} />}</div>
    <Sheet open={ask} title="Revoke this key?" onClose={() => setAsk(false)} footer={<><Button onClick={() => setAsk(false)}>Cancel</Button><Button look="danger" onClick={() => api(`/admin/api-keys/${gone.id}`, { method: 'DELETE' }).then(() => { setAsk(false); say('Key revoked'); reload() }, e => { setAsk(false); setFail(e.message) })}>Revoke key</Button></>}><p>The agent using <b>{gone?.name}</b> stops working at once. This cannot be undone.</p></Sheet></Card>
}

function Sources() {
  const { data, error, reload } = useApi<any[]>('/sources', true), blank = { name: '', secret_name: '', relation: '', departments: '' }
  const [f, setF] = useState(blank), [fail, setFail] = useState('')
  const set = (k: string) => (v: string) => setF({ ...f, [k]: v })
  const add = () => api('/sources', { body: { ...f, departments: f.departments.split(',').map(x => x.trim()).filter(Boolean) } }).then(() => { setF(blank); setFail(''); reload() }, e => setFail(e.message))
  return <Card title="Databases" note="PrivAI reads one table or view. The connection details stay in a secret on the server. Enter only the name of that secret."><div className="stack">
    <form className="inline-form" onSubmit={e => { e.preventDefault(); add() }}><TextField label="Name" value={f.name} onChange={set('name')} /><TextField label="Secret name" value={f.secret_name} onChange={set('secret_name')} /><TextField label="Table or view" value={f.relation} onChange={set('relation')} /><TextField label="Departments" value={f.departments} onChange={set('departments')} /><Button type="submit" disabled={!f.name || !f.secret_name || !f.relation}>Add database</Button></form>
    {fail && <Notice tone="bad">{fail}</Notice>}
    {!data ? <Loading error={error} retry={reload} /> : !data.length ? <Empty icon="file">No databases yet. People can still use files and text.</Empty> : <DataTable label="Databases" head={['Name', 'Table or view', 'Secret', 'Departments', '']} rows={data.map(s => [<b>{s.name}</b>, s.relation, s.secret_name, s.departments.join(', ') || 'All', <Button size="tiny" look="bare risky" aria-label={`Remove ${s.name}`} onClick={() => api(`/sources/${s.id}`, { method: 'DELETE' }).then(reload, e => setFail(e.message))}>Remove</Button>])} />}</div></Card>
}

function System() {
  const { say } = useApp()
  const [ask, setAsk] = useState(false), [fail, setFail] = useState(''), [busy, setBusy] = useState(false)
  const go = () => { setBusy(true); api('/admin/vault/rotate', { method: 'POST' }).then(r => { say(`New key version ${r.key_version}. ${r.rewrapped} values updated.`); setFail('') }, e => setFail(e.message)).finally(() => { setAsk(false); setBusy(false) }) }
  return <><Checks /><Card title="Vault keys" note="Rotation makes a new master key and protects every stored value with it again. People can keep working."><Button onClick={() => setAsk(true)}>Rotate key</Button>{fail && <div style={{ marginTop: '1rem' }}><Notice tone="bad">{fail}</Notice></div>}
    <Sheet open={ask} title="Rotate the vault key?" onClose={() => setAsk(false)} footer={<><Button onClick={() => setAsk(false)}>Cancel</Button><Button look="main-act" onClick={go} disabled={busy}>{busy ? 'Rotating' : 'Rotate key'}</Button></>}><p>Existing tokens keep working.</p></Sheet></Card></>
}
