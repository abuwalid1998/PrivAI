import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import source from '../../../docs/user-guide.md?raw'
import { Page } from '../App'
import { Markdown, Risk } from '../components/data'
import { Button, Card, Empty, Icon, SelectField, TextField } from '../components/kit'
import Lens from '../components/Lens'

/** The guide is docs/user-guide.md. Each "## Title <!-- id -->" is a page; <!-- lens --> and <!-- risk --> become live examples.
 *  Its links are written to work on GitHub, and are turned into links inside the app here. */
const slug = (t: string) => t.toLowerCase().replace(/[^\w\s-]/g, '').trim().replace(/\s+/g, '-')
const ids = new Map([...source.matchAll(/^## (.+?) <!-- ([\w-]+) -->$/gm)].map(m => [slug(m[1]), m[2]]))
const text = source.replace(/\]\(http:\/\/localhost:8080/g, '](').replace(/\]\(#([\w-]+)\)/g, (_, a) => `](/guide/${ids.get(a) ?? ''})`)
const PARTS = [...text.matchAll(/^## (.+?) <!-- ([\w-]+) -->\n([\s\S]*?)(?=^## |$(?![\s\S]))/gm)].map(([, title, id, body]) => ({ id, title, body: body.trim(), text: (title + ' ' + body).toLowerCase() }))
const EXAMPLE: Record<string, () => any> = { '<!-- lens -->': () => <div style={{ maxWidth: '34rem', margin: '1.5rem 0' }}><Lens /></div>, '<!-- risk -->': () => <div style={{ maxWidth: '30rem', margin: '1.5rem 0' }}><Risk before={78} after={16} /></div> }

export default function Guide() {
  const { part } = useParams(), go = useNavigate(), [q, setQ] = useState('')
  const words = q.toLowerCase().split(/\s+/).filter(Boolean)
  const hits = useMemo(() => PARTS.filter(p => words.every(w => p.text.includes(w))), [q])
  const i = Math.max(0, PARTS.findIndex(p => p.id === part)), now = PARTS[i], next = PARTS[i + 1]
  useEffect(() => { window.scrollTo(0, 0) }, [part])
  return <Page title="User guide" lead="How to protect data, write reports and restore names, one short part at a time.">
    <div className="guide"><div className="toc">
      <TextField label="Search the guide" type="search" value={q} onChange={setQ} />
      <nav className="nav hide-s" aria-label="Parts of the guide">{hits.map(p => <Link key={p.id} to={`/guide/${p.id}`} aria-current={p === now ? 'page' : undefined}>{p === now && <span className="thumb" />}<span>{p.title}</span></Link>)}</nav>
      {hits.length > 0 && <div className="phone-only"><SelectField label={q ? `${hits.length} found` : 'Part'} value={hits.includes(now) ? now.id : ''} onChange={v => go(`/guide/${v}`)} options={[...(hits.includes(now) ? [] : [['', 'Choose a part', true] as const]), ...hits.map(p => [p.id, p.title] as const)]} /></div>}
      {!hits.length && <Empty icon="search">Nothing about “{q}”. Try another word.</Empty>}</div>
      <Card key={now.id}><article><div className="report"><h2>{now.title}</h2></div><div className="stack" style={{ marginTop: '1rem' }}>{now.body.split(/^(<!-- (?:lens|risk) -->)$/m).map((s, n) => EXAMPLE[s] ? <div key={n}>{EXAMPLE[s]()}</div> : s.trim() && <Markdown key={n} md={s} own />)}</div></article>
        {next && <div style={{ marginTop: '2.25rem' }}><Button to={`/guide/${next.id}`}>Next: {next.title}<Icon name="chevron" size={16} width={2.2} /></Button></div>}</Card></div>
  </Page>
}
