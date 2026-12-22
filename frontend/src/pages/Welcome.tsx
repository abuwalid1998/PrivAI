import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api, useApi, type Me, type Task } from '../api'
import type { Config } from '../App'
import { Button, Icon, Loading, Mark, Notice, spring, TextField, type IconName } from '../components/kit'
import { Token } from '../components/data'
import Lens from '../components/Lens'
import { sampleFile } from '../sample'

/** First use: what this is, an account, is everything working, what happens to data, a first report. */
export default function Welcome({ me, cfg, onAccount, onLeave }: { me: Me | null; cfg: Config; onAccount: () => Promise<void>; onLeave: (to: string) => void }) {
  const [plan] = useState(() => cfg.needs_setup ? ['hello', 'account', 'check', 'rules', 'first'] : ['hello', 'check', 'rules', 'first'])
  const [[i, way], move] = useState([0, 1])
  const [f, setF] = useState({ institution: '', email: '', password: '' })
  const [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const stage = useRef<HTMLDivElement>(null)
  const id = plan[i], last = i === plan.length - 1, makes = !!me?.permissions.includes('task.create')
  const go = (n: number) => { setError(''); move([n, n > i ? 1 : -1]) }
  useEffect(() => { document.title = 'Welcome · PrivAI Guard'; window.scrollTo(0, 0); if (i) stage.current?.querySelector<HTMLElement>(id === 'account' ? 'input' : 'h1')?.focus({ preventScroll: true }) }, [i, id])
  async function create() {
    setBusy(true); setError('')
    try { await api('/auth/setup', { body: f }); await onAccount(); go(i + 1) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  async function sample() {
    setBusy(true); setError('')
    try {
      const { document: doc } = await api('/policies/active'), form = new FormData()
      form.set('file', sampleFile()); form.set('purpose', doc.purposes[0]); form.set('provider', 'builtin')
      onLeave(`/tasks/${(await api<Task>('/tasks', { form })).id}`)
    } catch (e) { setError((e as Error).message); setBusy(false) }
  }
  const steps: Record<string, ReactNode> = {
    hello: <><Head title="Your AI reads the numbers, not the names">PrivAI swaps names and account numbers for tokens before an AI sees your data. Drag the divider to compare.</Head><Lens /></>,
    account: <><Head title="Create your account">{'It stays on this computer. Nobody can reset the password for you, so keep it somewhere safe.'}</Head>
      <form id="account" className="card stack" onSubmit={e => { e.preventDefault(); create() }}>
        <TextField label="Institution name" value={f.institution} onChange={v => setF({ ...f, institution: v })} required minLength={2} autoComplete="organization" />
        <TextField label="Email" type="email" value={f.email} onChange={v => setF({ ...f, email: v })} required autoComplete="username" />
        <TextField label="Password" type="password" value={f.password} onChange={v => setF({ ...f, password: v })} required minLength={12} autoComplete="new-password" hint={<Length n={f.password.length} />} />
      </form></>,
    check: <><Head title="Is everything working?">PrivAI looks at each part it depends on.</Head><Checks /></>,
    rules: <><Head title="What happens to your data">These rules are active now. You can change them under Policies at any time.</Head><Rules /></>,
    first: <><Head title={makes ? 'Try it with sample customers' : 'You are ready'}>{makes ? 'Six invented customers, protected in a few seconds. You will see what was found and what the AI is allowed to read.' : 'Your role does not protect data itself. The user guide explains the parts you will use.'}</Head>
      {makes ? <Six sealed={busy} /> : null}</>,
  }
  return <div className="welcome">
    <div className="welcome-top"><div className="brand"><img src="/icon.svg" width={30} height={30} alt="" />PrivAI Guard</div>{me && !last && <Button look="bare" onClick={() => onLeave('/')}>Skip</Button>}</div>
    <main className="welcome-stage" ref={stage}><AnimatePresence mode="popLayout" initial={false} custom={way}>
      <motion.div key={id} className="welcome-step" custom={way} variants={{ from: (w: number) => ({ x: 90 * w, opacity: 0, scale: .98 }), at: { x: 0, opacity: 1, scale: 1 }, to: (w: number) => ({ x: -90 * w, opacity: 0, scale: .98 }) }} initial="from" animate="at" exit="to" transition={{ ...spring, duration: .5 }}>
        {steps[id]}{error && <Notice tone="bad">{error}</Notice>}</motion.div></AnimatePresence></main>
    <div className="stack" style={{ gap: '1.25rem' }}>
      <div className="welcome-foot">
        {i > 0 && id !== 'account' && plan[i - 1] !== 'account' && <Button size="big" onClick={() => go(i - 1)} disabled={busy}>Back</Button>}
        {id === 'account' ? <><Button size="big" onClick={() => go(i - 1)} disabled={busy}>Back</Button><Button look="main-act" size="big" type="submit" form="account" disabled={busy}>{busy ? 'Creating' : 'Create account'}</Button></>
          : !last ? <Button look="main-act" size="big" onClick={() => go(i + 1)}>Continue</Button>
          : makes ? <><Button size="big" onClick={() => onLeave('/')} disabled={busy}>Use my own data</Button><Button look="main-act" size="big" onClick={sample} disabled={busy}>{busy ? 'Protecting' : 'Protect sample customers'}</Button></>
          : <><Button size="big" onClick={() => onLeave('/guide')}>Read the guide</Button><Button look="main-act" size="big" onClick={() => onLeave('/')}>Open PrivAI</Button></>}
      </div>
      <div className="dots" role="img" aria-label={`Step ${i + 1} of ${plan.length}`}>{plan.map((p, n) => <motion.i key={p} initial={false} animate={{ width: n === i ? 26 : 7, backgroundColor: n === i ? 'var(--accent-fill)' : 'var(--line-2)' }} transition={spring} />)}</div>
    </div>
  </div>
}

const Head = ({ title, children }: { title: string; children: ReactNode }) => <header><h1 tabIndex={-1} style={{ outline: 0 }}>{title}</h1><p>{children}</p></header>
const Length = ({ n }: { n: number }) => <span className="row" style={{ gap: '.5rem' }}><span className="meter" style={{ height: 5, width: 84 }} aria-hidden><motion.div initial={false} animate={{ width: `${Math.min(100, n / 12 * 100)}%`, backgroundColor: n < 12 ? 'var(--warn)' : 'var(--good)' }} transition={spring} /></span>{n < 12 ? `At least 12 characters${n ? `, ${12 - n} to go` : ''}` : 'Long enough'}</span>

const SIX = [['Ahmad Khalil', 'PERSON_7K2M9QXA'], ['Sara Ahmad', 'PERSON_M3XC81VD'], ['Omar Haddad', 'PERSON_B6RY4ZTE'], ['Layla Nasser', 'PERSON_H0QD52WK'], ['Yousef Darwish', 'PERSON_P8FJ3NAG'], ['Rania Odeh', 'PERSON_T5WN0RGP']]
/** The names turn into tokens at the moment the person asks for it. */
const Six = ({ sealed }: { sealed: boolean }) => <ul className="six">{SIX.map(([name, token], n) => <motion.li key={name} className="card" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ ...spring, delay: .1 + n * .05 }}>
  <motion.span initial={false} animate={sealed ? { opacity: 0, filter: 'blur(7px)', scale: .9 } : { opacity: 1, filter: 'blur(0px)', scale: 1 }} transition={{ duration: .35, delay: sealed ? n * .07 : 0 }}>{name}</motion.span>
  <motion.span aria-hidden={!sealed} initial={false} animate={sealed ? { opacity: 1, filter: 'blur(0px)', scale: 1 } : { opacity: 0, filter: 'blur(7px)', scale: 1.15 }} transition={{ duration: .4, delay: sealed ? .12 + n * .07 : 0 }}><Token>{token}</Token></motion.span></motion.li>)}</ul>

const PARTS: Record<string, [IconName, string, string, string]> = {
  detector: ['scan', 'Finds sensitive data', 'Reads names, numbers and addresses in your data.', 'The detection model did not load. PrivAI blocks all data until it does. Run the installer again.'],
  vault: ['lock', 'Token vault', 'Keeps the real values encrypted.', 'The vault cannot be reached. PrivAI blocks all data until it is back.'],
  policy: ['policies', 'Policy', 'A set of rules is active.', 'No policy is active. Publish one under Policies.'],
  model: ['cpu', 'AI model', '', 'None yet. The built-in analyst works without one. For written reports, install Ollama and run: ollama pull qwen2.5:7b'],
  scans: ['file', 'Scanned documents', '', 'Tesseract is not installed, so images cannot be read. Everything else works.'],
}
export function Checks() {
  const { data, error, loading, reload } = useApi<{ edition: string; checks: { id: string; state: string; detail: string[] }[] }>('/start/check', true)
  if (error) return <Loading error={error} retry={reload} />
  const ready = (id: string, d: string[]) => id === 'model' ? `Ready: ${d.join(', ')}` : id === 'scans' ? `Reads ${d.map(l => l === 'ara' ? 'Arabic' : 'English').join(' and ')}.` : PARTS[id][2]
  return <div className="card stack">
    <ul className="list">{Object.keys(PARTS).map((id, n) => { const c = data?.checks.find(x => x.id === id); return <li key={id}><div className="item"><span className="glyph"><Icon name={PARTS[id][0]} /></span>
      <span className="grow"><b>{PARTS[id][1]}</b><br /><span className="soft small">{!c ? 'Checking' : c.state === 'ready' ? ready(id, c.detail) : id === 'model' && data?.edition === 'enterprise' ? 'None yet. The built-in analyst works without one. The deployment guide explains how to add a model.' : PARTS[id][3]}</span></span>
      {c ? <motion.span key={c.state} className="status" initial={{ scale: .4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ ...spring, delay: n * .09 }}><Mark tone={c.state === 'ready' ? 'good' : c.state === 'problem' ? 'bad' : 'idle'} size={22} /><span className="hide">{c.state === 'ready' ? 'Ready' : c.state === 'problem' ? 'Problem' : 'Optional'}</span></motion.span> : <span className="bone" style={{ width: 22, height: 22, borderRadius: 99 }} />}</div></li> })}</ul>
    <div><Button size="tiny" onClick={reload} disabled={loading}>{loading ? 'Checking' : 'Check again'}</Button></div>
  </div>
}

const FATE: [string, string][] = [['TOKENIZE', 'Replaced with a token'], ['MASK', 'Partly hidden'], ['REDACT', 'Removed'], ['GENERALIZE', 'Made less precise'], ['BLOCK', 'Stops the task'], ['RETAIN', 'Kept, so the AI can calculate']]
function Rules() {
  const { data: p, error, reload } = useApi('/policies/active'), { data: cat } = useApi('/catalog')
  if (!p || !cat) return <div className="card"><Loading error={error} retry={reload} /></div>
  const label = (r: any) => r.entity_type ? cat.entities.find((x: any) => x.id === r.entity_type)?.label ?? r.entity_type : `Field ${r.field}`
  return <div className="card stack">{FATE.map(([a, name]) => [name, p.document.rules.filter((r: any) => r.action === a)] as const).filter(x => x[1].length).map(([name, rules], n) =>
    <motion.div key={name} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ ...spring, delay: .12 + n * .07 }}><h3>{name}</h3><p className="soft">{rules.map(label).join(', ')}</p></motion.div>)}</div>
}
