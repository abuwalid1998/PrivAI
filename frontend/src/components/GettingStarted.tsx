import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useApi, type Start } from '../api'
import { useApp } from '../App'
import { remember } from '../theme'
import { Button, Icon, spring } from './kit'

const STEPS: Record<string, [title: string, why: string, to: string]> = {
  protect: ['Protect some data', 'Add a file above, or use the sample customers.', '#data'],
  report: ['Write a report', 'Open a protected task and choose Write report.', 'task'],
  download: ['Download a report', 'With tokens, or with the real names if you may restore them.', 'task'],
  terms: ['Add your own terms', 'Project names or codes that PrivAI should treat as sensitive.', '/policies'],
  people: ['Add your colleagues', 'Give each person only the roles they need.', '/admin'],
  model: ['Connect an AI model', 'Optional. The built-in analyst works without one.', '/guide/ai-model'],
}
/** What this person has not tried yet. The server works it out from what is really there. */
export function GettingStarted({ latest }: { latest?: string }) {
  const { me } = useApp(), { pathname } = useLocation()
  const { data, reload } = useApi<Start>('/start')
  useEffect(() => { window.addEventListener('saved', reload); return () => window.removeEventListener('saved', reload) }, [reload])
  const [hidden, setHidden] = useState(remember.get('steps-hidden:' + me.id) === '1')
  const steps = data?.steps ?? [], done = steps.filter(s => s.done).length, open = !hidden && steps.length > 0 && done < steps.length
  return <AnimatePresence>{open && <motion.section className="card" aria-labelledby="gs" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: .97 }} transition={spring}>
    <div className="row" style={{ marginBottom: '.625rem', flexWrap: 'nowrap' }}>
      <svg className="ring" width="44" height="44" viewBox="0 0 44 44" aria-hidden><circle cx="22" cy="22" r="18" fill="none" stroke="var(--well-2)" strokeWidth="5" /><motion.circle cx="22" cy="22" r="18" fill="none" stroke="var(--accent-fill)" strokeWidth="5" strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: done / steps.length }} transition={{ ...spring, duration: .9, delay: .2 }} opacity={done ? 1 : 0} /></svg>
      <div className="grow"><h2 id="gs">Getting started</h2><span className="soft small">{done} of {steps.length} done</span></div>
      <Button look="bare" size="tiny" onClick={() => { remember.set('steps-hidden:' + me.id, '1'); setHidden(true) }}>Hide</Button></div>
    {steps.map(s => { const [title, why, to] = STEPS[s.id], inner = <><span className={`tick ${s.done ? 'on' : ''}`}><Icon name="check" size={15} width={3} /></span><span className="grow"><b>{title}</b>{s.done ? <span className="hide"> (done)</span> : <><br /><span className="soft small">{why}</span></>}</span></>
      const href = s.done ? '' : to === 'task' ? latest && `/tasks/${latest}` : to === pathname ? '' : to
      return !href ? <div key={s.id} className={`step ${s.done ? 'done' : ''}`}>{inner}</div> : href === '#data' ? <a key={s.id} className="step" href="#data" onClick={e => { e.preventDefault(); document.getElementById('data')?.focus() }}>{inner}<span className="chev"><Icon name="chevron" size={18} width={2.2} /></span></a>
        : <Link key={s.id} className="step" to={href}>{inner}<span className="chev"><Icon name="chevron" size={18} width={2.2} /></span></Link> })}
  </motion.section>}</AnimatePresence>
}
