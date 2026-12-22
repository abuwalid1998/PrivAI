import { AnimatePresence, motion } from 'motion/react'
import { useState } from 'react'
import { api, useApi, when } from '../api'
import { Page, useApp } from '../App'
import { Markdown } from '../components/data'
import { Button, Card, Empty, Loading, Notice, Segmented, Sheet, spring, Status, TextField } from '../components/kit'

const KIND: Record<string, string> = { assessment: 'Use protected data', artifact: 'Release a held report', detokenize: 'Restore real values' }

export default function Approvals() {
  const { can, say, refreshCount } = useApp()
  const [show, setShow] = useState('PENDING')
  const { data, error, reload } = useApi<any[]>(`/approvals?status=${show}`)
  const [pick, setPick] = useState<{ a: any; approve: boolean } | null>(null), [open, setOpen] = useState(false)
  const [note, setNote] = useState(''), [fail, setFail] = useState(''), [text, setText] = useState<Record<string, string>>({}), [busy, setBusy] = useState(false)
  const ask = (a: any, approve: boolean) => { setPick({ a, approve }); setNote(''); setFail(''); setOpen(true) }
  async function decide() {
    setBusy(true)
    try { await api(`/approvals/${pick!.a.id}/decide`, { body: { approve: pick!.approve, note } }); say(pick!.approve ? 'Approved' : 'Rejected'); setOpen(false); reload(); refreshCount() } catch (e) { setFail((e as Error).message) } finally { setBusy(false) }
  }
  return <Page title="Approvals" help="approvals" lead={can('approve') ? 'Requests that need a person to decide.' : 'Your requests and what was decided.'} action={<Segmented label="Show" value={show} onChange={setShow} options={[['PENDING', 'Waiting'], ['ALL', 'All']]} />}>
    {!data ? <Card><Loading error={error} retry={reload} /></Card> : !data.length ? <Card><Empty icon="approvals">{show === 'ALL' ? 'No requests yet.' : 'Nothing is waiting for a decision.'}</Empty></Card> :
      <div className="stack"><AnimatePresence mode="popLayout" initial={false}>{data.map(a => <motion.div key={a.id} layout exit={{ opacity: 0, scale: .96 }} transition={spring}><Card>
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: '.375rem' }}><h2>{KIND[a.kind]}</h2>{a.status !== 'PENDING' && <Status value={a.status} />}</div>
        <p>{a.summary.replace(/[A-Z]+(_[A-Z]+)+/g, (code: string) => code.replace(/_/g, ' ').toLowerCase())}</p><p className="soft small">{a.requested_by}{a.department && `, ${a.department}`}, {when(a.created_at)}{a.details.residual_score != null && `, remaining risk ${a.details.residual_score}`}</p>
        {a.details.reasons && <ul style={{ paddingInlineStart: '1.125rem', marginTop: '.75rem' }}>{a.details.reasons.map((r: string) => <li key={r}>{r}</li>)}</ul>}
        {a.status !== 'PENDING' && a.note && <p style={{ marginTop: '.5rem' }}><b>Note:</b> {a.note}</p>}
        {text[a.id] && <div style={{ margin: '1rem 0', padding: '1.125rem', borderRadius: '1rem', background: 'var(--well)' }}><Markdown md={text[a.id]} /></div>}
        <div className="row" style={{ marginTop: '1rem' }}>
          {a.status === 'PENDING' && can('approve') && <><Button look="main-act" onClick={() => ask(a, true)}>Approve</Button><Button look="risky" onClick={() => ask(a, false)}>Reject</Button></>}
          {a.kind !== 'artifact' && can('task.read') && <Button look="bare" to={`/tasks/${a.target_id}`}>Open task</Button>}
          {a.kind === 'artifact' && can('approve') && a.status === 'PENDING' && !text[a.id] && <Button look="bare" onClick={() => api(`/artifacts/${a.target_id}`).then(r => setText({ ...text, [a.id]: r.report }), e => say(e.message))}>Read the report</Button>}</div>
      </Card></motion.div>)}</AnimatePresence></div>}
    <Sheet open={open} title={pick?.approve ? 'Approve this request?' : 'Reject this request?'} onClose={() => setOpen(false)} footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button look={pick?.approve ? 'main-act' : 'danger'} onClick={decide} disabled={busy}>{pick?.approve ? 'Approve' : 'Reject'}</Button></>}>
      <p>{pick?.a.summary}</p><TextField label="Note (optional)" area rows={3} value={note} onChange={setNote} hint="Shown to the person who asked, and kept in the audit trail" />{fail && <Notice tone="bad">{fail}</Notice>}</Sheet>
  </Page>
}
