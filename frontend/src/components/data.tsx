import { motion } from 'motion/react'
import { useMemo, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Count, spring } from './kit'

const MARKS = /\b[A-Z][A-Z_]{1,30}_[0-9A-HJKMNP-TV-Z]{8,16}\b|\[[A-Z]+ REMOVED\]/g

/** The mark left where a real value used to be. */
export const Token = ({ children, i = 0 }: { children: string; i?: number }) => <span className="token" style={{ '--i': i } as any}>{children}</span>

export function WithTokens({ text, start = 0 }: { text: string; start?: number }) {
  const out: ReactNode[] = []
  let last = 0, n = start
  for (const m of text.matchAll(MARKS)) {
    out.push(text.slice(last, m.index), m[0].startsWith('[') ? <span key={m.index} className="removed" style={{ '--i': Math.min(n++, 24) } as any}>Removed</span> : <Token key={m.index} i={Math.min(n++, 24)}>{m[0]}</Token>)
    last = m.index + m[0].length
  }
  return <>{out}{text.slice(last)}</>
}

export function DataTable({ head, rows, label }: { head: ReactNode[]; rows: ReactNode[][]; label?: string }) {
  const numeric = (c: ReactNode) => typeof c === 'number' || (typeof c === 'string' && /^-?[\d.,]+%?$/.test(c))
  const right = head.map((_, j) => rows.length > 0 && rows.every(r => numeric(r[j]) || r[j] === '' || r[j] === '-'))
  return <div className="scroll" tabIndex={0} role="region" aria-label={label ?? 'Table'}><table className="data">
    <thead><tr>{head.map((h, j) => <th key={j} dir="auto" className={right[j] ? 'num' : ''}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}>{head.map((_, j) => <td key={j} dir="auto" className={right[j] ? 'num' : ''}>{typeof r[j] === 'string' ? <WithTokens text={r[j] as string} start={i + j} /> : typeof r[j] === 'number' ? (r[j] as number).toLocaleString() : r[j]}</td>)}</tr>)}</tbody>
  </table></div>
}

const colour = (n: number) => n < 40 ? 'var(--good)' : n < 60 ? 'var(--warn)' : n < 80 ? 'var(--serious)' : 'var(--bad)'
/** The striped part is the risk that protection took away. */
export function Risk({ before, after, blocked }: { before: number; after: number; blocked?: boolean }) {
  const now = blocked ? before : after
  return <div className="stack" style={{ gap: '1.125rem' }}>
    <div className="row" style={{ gap: '2rem', alignItems: 'flex-end' }}>
      {blocked ? <div><div className="soft">Risk</div><div className="score"><Count to={before} /></div></div> : <>
        <div><div className="soft">Risk before</div><div className="score" style={{ color: 'var(--soft)', fontWeight: 600 }}>{before.toLocaleString()}</div></div>
        <div><div className="soft">Risk after protection</div><div className="score"><Count from={before} to={after} /></div></div></>}
    </div>
    <div><div className="meter" role="img" aria-label={blocked ? `Risk ${before} out of 100` : `Risk fell from ${before} to ${after} out of 100`}>
      {!blocked && <div className="was" style={{ width: `${before}%` }} />}
      <motion.div initial={{ width: `${blocked ? 0 : before}%` }} animate={{ width: `${Math.max(now, 1.5)}%` }} transition={{ ...spring, duration: 1 }} style={{ background: colour(now) }} /></div>
      <div className="row soft small" style={{ justifyContent: 'space-between', marginTop: '.4375rem' }}><span>0, low</span><span>100, high</span></div></div>
  </div>
}

/** Small Markdown. Text is always rendered as text, never as HTML.
 *  Links work only in our own guide: a link written by a model could carry data out. */
export function Markdown({ md, own }: { md: string; own?: boolean }) {
  return useMemo(() => <div className="report">{blocks(md, own)}</div>, [md, own])
}
function inline(s: string, own?: boolean): ReactNode[] {
  return s.split(/(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g).map((p, i) => {
    if (/^\*\*.+\*\*$/.test(p)) return <b key={i}><WithTokens text={p.slice(2, -2)} /></b>
    if (/^`.+`$/.test(p)) return own ? <code key={i}>{p.slice(1, -1)}</code> : <WithTokens key={i} text={p.slice(1, -1)} />
    const l = own && p.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
    if (l) return l[2].startsWith('/') ? <Link key={i} to={l[2]}>{l[1]}</Link> : <a key={i} href={l[2]} target="_blank" rel="noreferrer">{l[1]}</a>
    return <WithTokens key={i} text={p.replace(/(^|\s)\*(\S.*?)\*/g, '$1$2')} />
  })
}
function blocks(md: string, own?: boolean) {
  const out: ReactNode[] = [], lines = md.split('\n'), BUL = /^[-*+•]\s+/, NUM = /^\d+[.)]\s+/
  for (let i = 0; i < lines.length; i++) {
    const ln = lines[i].trim(), h = ln.match(/^(#{1,6})\s+(.*)/)
    if (h) out.push(h[1].length < 3 ? <h2 key={i} dir="auto">{inline(h[2], own)}</h2> : <h3 key={i} dir="auto">{inline(h[2], own)}</h3>)
    else if (ln.startsWith('```')) { const code: string[] = []; for (i++; i < lines.length && !lines[i].trim().startsWith('```'); i++) code.push(lines[i]); out.push(<pre key={i} tabIndex={0}><code>{code.join('\n')}</code></pre>) }
    else if (ln.startsWith('|')) {
      const rows: string[][] = []
      for (; i < lines.length && lines[i].trim().startsWith('|'); i++) { const c = lines[i].trim().replace(/^\||\|$/g, '').split('|').map(x => x.trim()); if (!c.every(x => /^:?-+:?$/.test(x))) rows.push(c) }
      i--
      const bare = (s: string) => s.replace(/\*\*(.+?)\*\*/g, '$1').replace(/`(.+?)`/g, '$1')
      if (rows.length) out.push(<DataTable key={'t' + i} head={rows[0].map(bare)} rows={rows.slice(1).map(r => r.map(c => own && /[*[`]/.test(c) ? <>{inline(c, own)}</> : bare(c)))} />)
    } else if (BUL.test(ln) || NUM.test(ln)) {
      const rx = BUL.test(ln) ? BUL : NUM, items: ReactNode[] = [], first = parseInt(ln) || 1
      for (; i < lines.length && rx.test(lines[i].trim()); i++) items.push(<li key={i} dir="auto">{inline(lines[i].trim().replace(rx, ''), own)}</li>)
      i--
      out.push(rx === BUL ? <ul key={i}>{items}</ul> : <ol key={i} start={first}>{items}</ol>)
    } else if (ln && !/^[-*_=`]{3,}/.test(ln)) out.push(<p key={i} dir="auto">{inline(ln, own)}</p>)
  }
  return out
}
