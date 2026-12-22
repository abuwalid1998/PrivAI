import { Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, MenuItem, TextField, Typography } from '@mui/material'
import { useState } from 'react'
import { api, useApi, when, words } from '../api'
import { useApp } from '../App'
import { DataTable, Loading, Page, Panel, Status } from '../components/ui'

const ROLES: [string, string][] = [['ANALYST', 'Protects data, writes reports, restores values the policy allows'], ['REVIEWER', 'Approves requests and policies'], ['POLICY_MANAGER', 'Writes policies'], ['AUDITOR', 'Reads the audit trail'], ['ADMIN', 'Manages people, keys and data sources. Cannot see data.']]

export default function Admin() {
  return <Page title="Administration"><People /><Keys /><Sources /><Vault /></Page>
}

function People() {
  const { say } = useApp()
  const { data, error, reload } = useApi<any[]>('/admin/users')
  const [u, setU] = useState<any>(null)
  const [fail, setFail] = useState('')
  const save = () => api(u.id ? `/admin/users/${u.id}` : '/admin/users', { method: u.id ? 'PUT' : 'POST', body: { email: u.email, department: u.department, roles: u.roles, status: u.status, password: u.password || null } })
    .then(() => { say('Saved'); setU(null); setFail(''); reload() }, e => setFail(e.message))
  return <Panel title="People">{!data ? <Loading error={error} /> : <DataTable head={['Email', 'Department', 'Roles', 'Status', '']} rows={data.map(x => [x.email, x.department, x.roles.map(words).join(', '), <Status value={x.status} />, x.sso ? 'Managed by single sign-on' : <Button size="small" onClick={() => setU({ ...x })}>Edit</Button>])} />}
    <Button variant="outlined" sx={{ mt: 1 }} onClick={() => setU({ email: '', department: '', roles: ['ANALYST'], status: 'ACTIVE' })}>Add person</Button>
    {u && <Dialog open onClose={() => setU(null)} fullWidth maxWidth="sm"><DialogTitle>{u.id ? 'Edit person' : 'Add person'}</DialogTitle><DialogContent sx={{ display: 'grid', gap: 2, '& > :first-of-type': { mt: 1 } }}>
      <TextField label="Email" type="email" value={u.email} disabled={!!u.id} onChange={e => setU({ ...u, email: e.target.value })} /><TextField label="Department" value={u.department} onChange={e => setU({ ...u, department: e.target.value })} helperText="People see only their own department's tasks" />
      <TextField label={u.id ? 'New password (leave empty to keep)' : 'Password'} type="password" autoComplete="new-password" value={u.password ?? ''} onChange={e => setU({ ...u, password: e.target.value })} helperText="At least 12 characters" />
      <Box>{ROLES.map(([r, d]) => <FormControlLabel key={r} sx={{ display: 'flex', alignItems: 'flex-start', mb: .5 }} control={<Checkbox sx={{ pt: .25 }} checked={u.roles.includes(r)} onChange={(_, c) => setU({ ...u, roles: c ? [...u.roles, r] : u.roles.filter((x: string) => x !== r) })} />} label={<><b>{words(r)}</b><br />{d}</>} />)}</Box>
      {u.id && <TextField select label="Status" value={u.status} onChange={e => setU({ ...u, status: e.target.value })}><MenuItem value="ACTIVE">Active</MenuItem><MenuItem value="DISABLED">Disabled</MenuItem></TextField>}
      {fail && <Alert severity="error">{fail}</Alert>}</DialogContent><DialogActions><Button onClick={() => setU(null)}>Cancel</Button><Button variant="contained" onClick={save}>Save</Button></DialogActions></Dialog>}
  </Panel>
}

function Keys() {
  const { data, reload } = useApi<any[]>('/admin/api-keys')
  const [f, setF] = useState({ name: '', department: '' })
  const [key, setKey] = useState('')
  const [fail, setFail] = useState('')
  const add = () => api('/admin/api-keys', { body: f }).then(r => { setKey(r.key); setF({ name: '', department: '' }); setFail(''); reload() }, e => setFail(e.message))
  return <Panel title="Keys for AI agents" note="An agent can protect data and run approved tasks. It can never read an original value.">
    {!!data?.length && <DataTable head={['Name', 'Department', 'Status', 'Last used', 'Expires', '']} rows={data.map(k => [k.name, k.department, <Status value={k.status} />, k.last_used_at ? when(k.last_used_at) : 'Never', when(k.expires_at), k.status === 'ACTIVE' && <Button size="small" color="error" onClick={() => api(`/admin/api-keys/${k.id}`, { method: 'DELETE' }).then(reload)}>Revoke</Button>])} />}
    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mt: 1 }}><TextField size="small" label="Name" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /><TextField size="small" label="Department" value={f.department} onChange={e => setF({ ...f, department: e.target.value })} /><Button variant="outlined" onClick={add} disabled={f.name.length < 2}>Create key</Button></Box>
    {fail && <Alert severity="error" sx={{ mt: 1.5 }}>{fail}</Alert>}
    {key && <Alert severity="info" sx={{ mt: 1.5 }} onClose={() => setKey('')}>Copy this key now. It is not shown again.<Box component="code" sx={{ display: 'block', overflowWrap: 'anywhere', mt: .5 }}>{key}</Box></Alert>}
  </Panel>
}

function Sources() {
  const { data, reload } = useApi<any[]>('/sources')
  const [f, setF] = useState({ name: '', secret_name: '', relation: '', departments: '' })
  const [fail, setFail] = useState('')
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value })
  const add = () => api('/sources', { body: { ...f, departments: f.departments.split(',').map(x => x.trim()).filter(Boolean) } }).then(() => { setF({ name: '', secret_name: '', relation: '', departments: '' }); setFail(''); reload() }, e => setFail(e.message))
  return <Panel title="Databases" note="PrivAI reads one table or view. The connection details stay in a secret on the server; enter only the name of that secret.">
    {!!data?.length && <DataTable head={['Name', 'Table or view', 'Secret', 'Departments', '']} rows={data.map(s => [s.name, s.relation, s.secret_name, s.departments.join(', ') || 'All', <Button size="small" color="error" onClick={() => api(`/sources/${s.id}`, { method: 'DELETE' }).then(reload, e => setFail(e.message))}>Remove</Button>])} />}
    <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', mt: 1 }}><TextField size="small" label="Name" value={f.name} onChange={set('name')} /><TextField size="small" label="Secret name" value={f.secret_name} onChange={set('secret_name')} /><TextField size="small" label="Table or view" value={f.relation} onChange={set('relation')} /><TextField size="small" label="Departments" value={f.departments} onChange={set('departments')} /><Button variant="outlined" onClick={add} disabled={!f.name || !f.secret_name || !f.relation}>Add database</Button></Box>
    {fail && <Alert severity="error" sx={{ mt: 1.5 }}>{fail}</Alert>}</Panel>
}

function Vault() {
  const { say } = useApp()
  const [ask, setAsk] = useState(false)
  const [fail, setFail] = useState('')
  const go = () => api('/admin/vault/rotate', { method: 'POST' }).then(r => { setAsk(false); say(`New key version ${r.key_version}. ${r.rewrapped} values updated.`) }, e => { setAsk(false); setFail(e.message) })
  return <Panel title="Vault keys" note="Rotation creates a new master key and re-protects every stored value with it. People can keep working."><Button variant="outlined" onClick={() => setAsk(true)}>Rotate key</Button>{fail && <Alert severity="error" sx={{ mt: 1.5 }}>{fail}</Alert>}
    <Dialog open={ask} onClose={() => setAsk(false)}><DialogTitle>Rotate the vault key?</DialogTitle><DialogContent><Typography>Existing tokens keep working.</Typography></DialogContent><DialogActions><Button onClick={() => setAsk(false)}>Cancel</Button><Button variant="contained" onClick={go}>Rotate key</Button></DialogActions></Dialog></Panel>
}
