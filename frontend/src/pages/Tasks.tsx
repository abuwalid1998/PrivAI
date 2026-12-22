import { Alert, Box, Button, LinearProgress, MenuItem, TextField, ToggleButton, ToggleButtonGroup, Typography } from '@mui/material'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, useApi, when, words, type Provider, type Task } from '../api'
import { useApp } from '../App'
import { DataTable, Loading, Page, Panel, Status } from '../components/ui'
import { ink } from '../theme'

const SAMPLE = `Customer,Account,Balance,Country,Notes
Ahmad Khalil,123456789,4500,Palestine,Ahmad Khalil asked about a new card
Sara Ahmad,987654321,3200,Palestine,Prefers email: sara.ahmad@example.com
Omar Haddad,556677889,2900,Jordan,
Layla Nasser,223344556,3900,Palestine,Call after 3 pm on +970 599 123 456
Yousef Darwish,667788990,4100,Jordan,
Rania Odeh,778899001,87500,Palestine,Large deposit on 12/03/2026
`

export default function Tasks() {
  const { can } = useApp()
  const { data, error } = useApi<Task[]>('/tasks')
  return <Page title="Reports" lead="Choose your data and a task. PrivAI protects the data, shows you what it did, and only then lets the AI write.">
    {can('task.create') && <NewTask />}
    <Panel title="Recent work">
      {!data ? <Loading error={error} /> : data.length === 0 ? <Typography color="text.secondary">Nothing yet. Your protected data and reports will be listed here.</Typography> :
        <DataTable head={['Started', 'Task', 'Data', 'Records', 'Risk before', 'Risk after', 'Status']} rows={data.map(t => [
          when(t.created_at), <Link to={`/tasks/${t.id}`} style={{ color: ink.petrol, fontWeight: 600 }}>{words(t.purpose)}</Link>, t.source, t.records, t.original_score,
          t.status === 'BLOCKED' ? '-' : t.residual_score, <Status value={t.status} />])} />}
    </Panel>
  </Page>
}

function NewTask() {
  const go = useNavigate()
  const { data: policy, error: noPolicy } = useApi('/policies/active')
  const { data: providers } = useApi<Provider[]>('/ai/providers')
  const { data: sources } = useApi<any[]>('/sources')
  const [kind, setKind] = useState('file')
  const [file, setFile] = useState<File | null>(null)
  const [text, setText] = useState('')
  const [source, setSource] = useState('')
  const [purpose, setPurpose] = useState('')
  const [provider, setProvider] = useState('')
  const [ask, setAsk] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const doc = policy?.document
  const usable = (providers ?? []).filter(p => doc?.allowed_providers.includes(p.id))
  useEffect(() => { if (doc && !purpose) setPurpose(doc.purposes[0]) }, [doc, purpose])
  useEffect(() => { if (!provider && usable.length) setProvider((usable.find(p => p.uses_ai_model && p.available) ?? usable[0]).id) }, [usable, provider])
  const ready = kind === 'file' ? !!file : kind === 'text' ? !!text.trim() : !!source

  async function start() {
    const form = new FormData()
    if (kind === 'file') form.set('file', file!); else if (kind === 'text') form.set('text', text); else form.set('source_id', source)
    form.set('purpose', purpose); form.set('provider', provider); form.set('instructions', ask)
    setBusy(true); setError('')
    try { go(`/tasks/${(await api<Task>('/tasks', { form })).id}`) } catch (e) { setError((e as Error).message); setBusy(false) }
  }
  return <Panel title="New report">
    {noPolicy && <Alert severity="warning" sx={{ mb: 2 }}>{noPolicy}</Alert>}
    <Box sx={{ display: 'grid', gridTemplateColumns: { md: '1.2fr 1fr' }, gap: 3 }}>
      <Box sx={{ minWidth: 0 }}>
        <ToggleButtonGroup exclusive size="small" value={kind} onChange={(_, v) => v && setKind(v)} aria-label="Where the data comes from" sx={{ mb: 1.5 }}>
          <ToggleButton value="file">File</ToggleButton><ToggleButton value="text">Text</ToggleButton>{!!sources?.length && <ToggleButton value="source">Database</ToggleButton>}
        </ToggleButtonGroup>
        {kind === 'file' && <Box onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={e => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0] ?? null) }}
          sx={{ border: `2px dashed ${over ? ink.carbon : ink.line}`, bgcolor: over ? ink.carbonSoft : ink.ground, borderRadius: 1, p: 3, minHeight: 168, display: 'grid', placeItems: 'center', textAlign: 'center' }}>
          <Box>
            <input ref={input} type="file" hidden data-testid="file" accept=".json,.csv,.xlsx,.pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.tif,.tiff" onChange={e => setFile(e.target.files?.[0] ?? null)} />
            {file ? <Typography sx={{ mb: 1, fontWeight: 600, overflowWrap: 'anywhere' }}>{file.name}</Typography> : <Typography sx={{ mb: 1 }}>Drop a file here</Typography>}
            <Button variant="outlined" size="small" onClick={() => input.current?.click()}>{file ? 'Choose another file' : 'Choose a file'}</Button>
            <Button size="small" sx={{ ml: 1 }} onClick={() => setFile(new File([SAMPLE], 'sample-customers.csv'))}>Use sample customers</Button>
            <Typography color="text.secondary" sx={{ mt: 1, fontSize: '.88rem' }}>Excel, CSV, JSON, Word, PDF, text or a scan. The original file is not kept.</Typography>
          </Box></Box>}
        {kind === 'text' && <TextField label="Text to protect" multiline minRows={6} maxRows={14} fullWidth value={text} onChange={e => setText(e.target.value)} slotProps={{ htmlInput: { dir: 'auto' } }} />}
        {kind === 'source' && <TextField select label="Data source" fullWidth value={source} onChange={e => setSource(e.target.value)}>{sources!.map(s => <MenuItem key={s.id} value={s.id}>{s.name}</MenuItem>)}</TextField>}
      </Box>
      <Box sx={{ display: 'grid', gap: 2, alignContent: 'start' }}>
        <TextField select label="Task" value={purpose} onChange={e => setPurpose(e.target.value)}>{(doc?.purposes ?? []).map((p: string) => <MenuItem key={p} value={p}>{words(p)}</MenuItem>)}</TextField>
        <TextField select label="Written by" value={provider} onChange={e => setProvider(e.target.value)} helperText={usable.find(p => p.id === provider)?.uses_ai_model === false ? 'Exact calculations, without an AI model' : undefined}>
          {usable.map(p => <MenuItem key={p.id} value={p.id} disabled={!p.available}>{p.label}{p.available ? '' : ' (not running)'}{p.external ? ' (outside the institution)' : ''}</MenuItem>)}</TextField>
        <TextField label="What should the report cover? (optional)" multiline minRows={2} value={ask} onChange={e => setAsk(e.target.value)} slotProps={{ htmlInput: { maxLength: 4000, dir: 'auto' } }} />
        {error && <Alert severity="error">{error}</Alert>}
        <Button variant="contained" size="large" disabled={!ready || busy || !provider || !purpose} onClick={start}>Protect data</Button>
        {busy && <LinearProgress aria-label="Protecting data" />}
      </Box>
    </Box>
  </Panel>
}
