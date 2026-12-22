import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, count, useApi, when, words, type Provider, type Task } from '../api'
import { Page, useApp } from '../App'
import { Button, Card, Empty, Icon, Loading, Notice, Reveal, Rows, Segmented, SelectField, spring, Status, TextField } from '../components/kit'
import { GettingStarted } from '../components/GettingStarted'
import { woven } from '../components/weave'
import { sampleFile } from '../sample'

export default function Tasks() {
  const { can } = useApp()
  const { data, error, reload } = useApi<Task[]>('/tasks')
  return <Page title="Reports" help="first-report" lead={can('task.create') ? 'Add your data. PrivAI protects it and shows you the result before any AI reads it.' : 'Protected data and the reports written from it.'}>
    <div className="stack" style={{ gap: '1.25rem' }}>
      {can('task.create') && <Composer />}
      <GettingStarted latest={data?.find(t => t.status === 'APPROVED')?.id} />
      <Card title="Recent work">{!data ? <Loading error={error} retry={reload} /> : !data.length ? <Empty icon="reports">Nothing here yet. Each task you start is listed with its risk before and after protection.</Empty> :
        <Rows>{data.map(t => <Link key={t.id} className="item" to={`/tasks/${t.id}`}><span className="glyph hide-s"><Icon name="reports" /></span>
          <span className="grow"><b>{words(t.purpose)}</b><br /><span className="soft small">{t.source}, {count(t.records, 'record')}, {when(t.created_at)}</span></span>
          <span style={{ textAlign: 'end' }}><Status value={t.status} /><br /><span className="soft small">{t.status === 'BLOCKED' ? `Risk ${t.original_score}` : `Risk ${t.original_score} to ${t.residual_score}`}</span></span>
          <span className="chev"><Icon name="chevron" size={18} width={2.2} /></span></Link>)}</Rows>}</Card>
    </div></Page>
}

/** Data first. The other choices appear once there is something to protect. */
function Composer() {
  const go = useNavigate()
  const { data: policy, error: noPolicy } = useApi('/policies/active')
  const { data: providers } = useApi<Provider[]>('/ai/providers')
  const { data: sources } = useApi<any[]>('/sources')
  const [kind, setKind] = useState('file'), [file, setFile] = useState<File | null>(null), [text, setText] = useState(''), [source, setSource] = useState('')
  const [purpose, setPurpose] = useState(''), [provider, setProvider] = useState(''), [ask, setAsk] = useState('')
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const doc = policy?.document, usable = (providers ?? []).filter(p => doc?.allowed_providers.includes(p.id))
  useEffect(() => { if (doc && !purpose) setPurpose(doc.purposes[0]) }, [doc, purpose])
  useEffect(() => { if (!provider && usable.length) setProvider((usable.find(p => p.uses_ai_model && p.available) ?? usable[0]).id) }, [usable, provider])
  const ready = kind === 'file' ? !!file : kind === 'text' ? !!text.trim() : !!source, picked = usable.find(p => p.id === provider)
  async function start() {
    const form = new FormData()
    if (kind === 'file') form.set('file', file!); else if (kind === 'text') form.set('text', text); else form.set('source_id', source)
    form.set('purpose', purpose); form.set('provider', provider); form.set('instructions', ask)
    setBusy(true); setError('')
    try { go(`/tasks/${(await api<Task>('/tasks', { form })).id}`) } catch (e) { setError((e as Error).message); setBusy(false) }
  }
  return <section className="card stack" aria-label="New report">
    <div className="row" style={{ justifyContent: 'space-between' }}><h2>New report</h2>
      <Segmented label="Where the data comes from" value={kind} onChange={setKind} options={[['file', 'File'], ['text', 'Text'], ...(sources?.length ? [['source', 'Database'] as const] : [])]} /></div>
    {noPolicy && <Notice tone="warn">{noPolicy}</Notice>}
    {busy ? <Scan /> : <>
      {kind === 'file' && <div className={`drop ${over ? 'over' : ''}`} onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }} onDrop={e => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0] ?? null) }}>
        <input ref={input} type="file" hidden data-testid="file" accept=".json,.csv,.xlsx,.pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.tif,.tiff" onChange={e => { setFile(e.target.files?.[0] ?? null); e.target.value = '' }} />
        <motion.span key={file ? 'f' : 'n'} initial={{ scale: .8, opacity: 0 }} animate={{ scale: 1, opacity: 1, y: over ? -6 : 0 }} transition={spring} style={{ color: 'var(--ink)' }}><Icon name={file ? 'file' : 'upload'} size={46} width={1.4} /></motion.span>
        <div><b className="print">{file ? file.name : over ? 'Let go to add it' : TOUCH ? 'Add a file' : 'Drop a file here'}</b><br /><span className="soft small">Excel, CSV, JSON, Word, PDF, text or a scan. PrivAI does not keep the original.</span></div>
        <div className="row"><Button id="data" look={file ? '' : 'main-act'} onClick={() => input.current?.click()}>{file ? 'Choose another' : 'Choose a file'}</Button>{!file && <Button look="bare" onClick={() => setFile(sampleFile())}>Use sample customers</Button>}</div>
      </div>}
      {kind === 'text' && <TextField id="data" label="Text to protect" area rows={7} value={text} onChange={setText} dir="auto" />}
      {kind === 'source' && <SelectField label="Data source" value={source} onChange={setSource} options={[['', 'Choose one', true], ...sources!.map(s => [s.id, s.name] as const)]} />}
      <Reveal open={ready}><div className="form" style={{ paddingTop: '.25rem' }}>
        <SelectField label="Task" value={purpose} onChange={setPurpose} options={(doc?.purposes ?? []).map((p: string) => [p, words(p)] as const)} />
        <SelectField label="Written by" value={provider} onChange={setProvider} hint={picked && !picked.uses_ai_model ? 'Exact calculations, without an AI model' : picked?.external ? 'Outside your institution. A reviewer has to approve.' : undefined}
          options={usable.map(p => [p.id, p.label + (p.available ? '' : ' (not running)'), !p.available] as const)} />
        <TextField className="full" label="What should the report cover? (optional)" area rows={2} value={ask} onChange={setAsk} maxLength={4000} dir="auto" />
        <div className="full row" style={{ justifyContent: 'flex-end' }}><Button look="main-act" size="big" icon="lock" disabled={!provider || !purpose} onClick={start}>Protect data</Button></div></div></Reveal>
      {error && <Notice tone="bad">{error}</Notice>}</>}
  </section>
}

const TOUCH = matchMedia('(hover: none)').matches
const LINES = [['Ahmad', 34, 12], [28, 'Sara', 26], ['Omar', 20, 30], [14, 36, 'Rania']] as const
/** Names in the data are printed over, again and again, until the server answers. */
const Scan = () => <motion.div role="status" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="stack"><div className="scan" aria-hidden>{LINES.map((l, r) => <div key={r}>{l.map((w, c) => typeof w === 'string' ? <i key={c} className="hot" style={{ '--i': r } as any}><i style={woven(w)} /></i> : <i key={c} style={{ width: `${w}%` }} />)}</div>)}</div><p>Looking for names, numbers and addresses</p></motion.div>
