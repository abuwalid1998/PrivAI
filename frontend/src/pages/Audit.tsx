import { Alert, Box, Button, MenuItem, TextField } from '@mui/material'
import { useState } from 'react'
import { api, useApi, when, words } from '../api'
import { DataTable, Loading, Page, Panel } from '../components/ui'
import { ink } from '../theme'

const KINDS = [['all', 'Everything'], ['task', 'Protected data'], ['ai', 'AI reports'], ['detokenize', 'Restored values'], ['artifact', 'Files'], ['policy', 'Policies'], ['approval', 'Approvals'], ['login', 'Sign-ins'], ['user', 'People'], ['vault', 'Vault keys']]

export default function Audit() {
  const [kind, setKind] = useState('all')
  const query = `/audit/events?event=${kind === 'all' ? '' : kind}`
  const { data, error, setData } = useApi<any[]>(query)
  const [check, setCheck] = useState<any>(null)
  const more = () => api<any[]>(`${query}&before=${data![data!.length - 1].sequence}`).then(d => setData([...data!, ...d]))
  return <Page title="Audit trail" lead="Every action, in order. Each entry is sealed to the one before it, so a change or a gap can be detected. Original values are never recorded here."
    action={<Box sx={{ display: 'flex', gap: 1.5 }}><TextField select size="small" label="Show" value={kind} onChange={e => setKind(e.target.value)} sx={{ minWidth: 170 }}>{KINDS.map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}</TextField>
      <Button variant="outlined" onClick={() => api('/audit/verify').then(setCheck)}>Check integrity</Button></Box>}>
    {check && <Alert severity={check.intact ? 'success' : 'error'} sx={{ mb: 2 }} onClose={() => setCheck(null)}>{check.intact ? `All ${check.events} entries are intact.` : `The trail was altered at entry ${check.first_bad_sequence}.`}</Alert>}
    <Panel>{!data ? <Loading error={error} /> : <><DataTable head={['No.', 'Time', 'Who', 'What', 'Decision', 'Details']} rows={data.map(e => [e.sequence, when(e.at), e.actor, words(e.event.replace('.', ' ')), e.decision ? words(e.decision) : '',
      <details><summary style={{ cursor: 'pointer', color: ink.petrol }}>Show</summary><Box component="pre" sx={{ m: 0, whiteSpace: 'pre-wrap', fontFamily: 'inherit', fontSize: '.85rem', maxWidth: 460, overflowWrap: 'anywhere' }}>{JSON.stringify(e.metadata, null, 1)}</Box></details>])} />
      {data.length > 0 && data.length % 100 === 0 && <Button onClick={more}>Show older entries</Button>}</>}</Panel>
  </Page>
}
