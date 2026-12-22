import { useState } from 'react'
import { api, count, useApi, when, words } from '../api'
import { Page } from '../App'
import { DataTable } from '../components/data'
import { Button, Card, Empty, Loading, Notice, SelectField, Sheet } from '../components/kit'

const KINDS: [string, string][] = [['all', 'Everything'], ['task', 'Protected data'], ['ai', 'AI reports'], ['detokenize', 'Restored values'], ['artifact', 'Files'], ['policy', 'Policies'], ['approval', 'Approvals'], ['login', 'Sign-ins'], ['user', 'People'], ['vault', 'Vault keys']]

export default function Audit() {
  const [kind, setKind] = useState('all'), query = `/audit/events?event=${kind === 'all' ? '' : kind}`
  const { data, error, setData, reload } = useApi<any[]>(query, true)
  const [check, setCheck] = useState<any>(null), [busy, setBusy] = useState(false), [one, setOne] = useState<any>(null), [open, setOpen] = useState(false), [fail, setFail] = useState('')
  const verify = () => { setBusy(true); api('/audit/verify').then(r => { setCheck(r); setFail('') }, e => setFail(e.message)).finally(() => setBusy(false)) }
  const more = () => api<any[]>(`${query}&before=${data![data!.length - 1].sequence}`).then(d => setData([...data!, ...d]), e => setFail(e.message))
  return <Page title="Audit trail" help="audit" lead="Every action, in order. Each entry is sealed to the one before it, so a change or a gap can be detected. Original values are never recorded here." action={<Button look="main-act" icon="approvals" onClick={verify} disabled={busy}>{busy ? 'Checking' : 'Check integrity'}</Button>}>
    <div className="stack">
      {fail && <Notice tone="bad">{fail}</Notice>}
      {check && <Notice tone={check.intact ? 'good' : 'bad'} onClose={() => setCheck(null)}>{check.intact ? `All ${count(check.events, 'entry', 'entries')} are intact.` : `The trail was altered at entry ${check.first_bad_sequence}.`}</Notice>}
      <div style={{ maxWidth: '15rem', marginBottom: '2rem' }}><SelectField label="Show" value={kind} onChange={setKind} options={KINDS} /></div>
      <Card>{!data ? <Loading error={error} retry={reload} rows={8} /> : !data.length ? <Empty icon="audit">Nothing of this kind has happened yet.</Empty> : <><DataTable label="Audit trail" head={['No.', 'Time', 'Who', 'What', 'Decision', '']} rows={data.map(e => [e.sequence, <span style={{ whiteSpace: 'nowrap' }}>{when(e.at)}</span>, e.actor, <b>{words(e.event.replace('.', ' '))}</b>, e.decision ? words(e.decision) : '',
        <Button size="tiny" onClick={() => { setOne(e); setOpen(true) }} aria-label={`Details of entry ${e.sequence}`}>Details</Button>])} />{data.length % 100 === 0 && <div style={{ marginTop: '1rem' }}><Button onClick={more}>Show older entries</Button></div>}</>}</Card></div>
    <Sheet open={open} title={one ? `Entry ${one.sequence}` : ''} onClose={() => setOpen(false)}>{one && <><p><b>{words(one.event.replace('.', ' '))}</b><br /><span className="soft">{one.actor}, {when(one.at)}</span></p>{Object.keys(one.metadata).length === 0 ? <p className="soft">There are no further details for this entry.</p> : <DataTable label="Details" head={['Detail', 'Value']} rows={Object.entries(one.metadata).map(([k, v]) => [words(k), <span style={{ overflowWrap: 'anywhere' }}>{typeof v === 'string' ? v : JSON.stringify(v)}</span>])} />}</>}</Sheet>
  </Page>
}
