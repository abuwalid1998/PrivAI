import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Switch, TextField, Typography } from '@mui/material'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, useApi, when } from '../api'
import { useApp } from '../App'
import { Loading, Page, Panel, Report, Status } from '../components/ui'
import { ink } from '../theme'

const KIND: Record<string, string> = { assessment: 'Use protected data', artifact: 'Release a held report', detokenize: 'Restore real values' }

export default function Approvals() {
  const { can, say, refreshCount } = useApp()
  const [all, setAll] = useState(false)
  const { data, error, reload } = useApi<any[]>(`/approvals?status=${all ? 'ALL' : 'PENDING'}`)
  const [pick, setPick] = useState<{ a: any; approve: boolean } | null>(null)
  const [note, setNote] = useState('')
  const [fail, setFail] = useState('')
  const [shown, setShown] = useState<Record<string, string>>({})
  async function decide() {
    try { await api(`/approvals/${pick!.a.id}/decide`, { body: { approve: pick!.approve, note } }); say(pick!.approve ? 'Approved' : 'Rejected'); setPick(null); setNote(''); setFail(''); reload(); refreshCount() } catch (e) { setFail((e as Error).message) }
  }
  return <Page title="Approvals" lead={can('approve') ? 'Requests that need a person to decide.' : 'Your requests and what was decided.'} action={<FormControlLabel control={<Switch checked={all} onChange={(_, c) => setAll(c)} />} label="Show decided" />}>
    {!data ? <Loading error={error} /> : data.length === 0 ? <Panel><Typography>Nothing is waiting.</Typography></Panel> : data.map(a => <Panel key={a.id} title={KIND[a.kind]}>
      <Typography>{a.summary}</Typography>
      <Typography color="text.secondary">{a.requested_by}{a.department && `, ${a.department}`}, {when(a.created_at)}{a.details.residual_score != null && `, remaining risk ${a.details.residual_score}`}</Typography>
      {a.details.reasons && <Box component="ul" sx={{ pl: 2.5, my: 1 }}>{a.details.reasons.map((r: string) => <li key={r}>{r}</li>)}</Box>}
      {shown[a.id] && <Box sx={{ borderLeft: `3px solid ${ink.warn}`, pl: 2, my: 1 }}><Report md={shown[a.id]} /></Box>}
      <Box sx={{ display: 'flex', gap: 1, mt: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
        {a.status !== 'PENDING' ? <><Status value={a.status} />{a.note && <span>{a.note}</span>}</> : can('approve') && <>
          <Button variant="contained" onClick={() => setPick({ a, approve: true })}>Approve</Button><Button variant="outlined" color="error" onClick={() => setPick({ a, approve: false })}>Reject</Button></>}
        {a.kind !== 'artifact' && can('task.read') && <Button component={Link} to={`/tasks/${a.target_id}`}>Open task</Button>}
        {a.kind === 'artifact' && can('approve') && a.status === 'PENDING' && !shown[a.id] && <Button onClick={() => api(`/artifacts/${a.target_id}`).then(r => setShown({ ...shown, [a.id]: r.report }), e => setFail(e.message))}>Read the report</Button>}
      </Box></Panel>)}
    <Dialog open={!!pick} onClose={() => setPick(null)} fullWidth maxWidth="xs"><DialogTitle>{pick?.approve ? 'Approve this request?' : 'Reject this request?'}</DialogTitle>
      <DialogContent sx={{ display: 'grid', gap: 2 }}><Typography>{pick?.a.summary}</Typography><TextField label="Note" value={note} onChange={e => setNote(e.target.value)} multiline />{fail && <Alert severity="error">{fail}</Alert>}</DialogContent>
      <DialogActions><Button onClick={() => { setPick(null); setFail('') }}>Cancel</Button><Button variant="contained" color={pick?.approve ? 'primary' : 'error'} onClick={decide}>{pick?.approve ? 'Approve' : 'Reject'}</Button></DialogActions></Dialog>
  </Page>
}
