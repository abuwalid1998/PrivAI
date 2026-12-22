import { Alert, Box, CircularProgress, Tooltip, Typography } from '@mui/material'
import type { ReactNode } from 'react'
import { ink } from '../theme'

const TOKEN = /\b[A-Z][A-Z_]{1,30}_[0-9A-HJKMNP-TV-Z]{8,16}\b/g
const REMOVED = /\[[A-Z]+ REMOVED\]/

/** The mark left where a real value used to be. */
export function Token({ children }: { children: string }) {
  return <Box component="span" sx={{ bgcolor: ink.carbonSoft, color: ink.carbon, borderRadius: '3px', px: .6, py: .1, fontWeight: 500, fontSize: '.93em', whiteSpace: 'nowrap' }}>{children}</Box>
}

export function WithTokens({ text }: { text: string }) {
  const out: ReactNode[] = []
  let last = 0
  const rx = new RegExp(`${TOKEN.source}|${REMOVED.source}`, 'g')
  for (const m of text.matchAll(rx)) {
    out.push(text.slice(last, m.index))
    out.push(m[0].startsWith('[')
      ? <Box key={m.index} component="span" sx={{ bgcolor: ink.text, color: '#fff', borderRadius: '3px', px: .6, fontSize: '.85em', whiteSpace: 'nowrap' }}>Removed</Box>
      : <Token key={m.index}>{m[0]}</Token>)
    last = m.index + m[0].length
  }
  return <>{out}{text.slice(last)}</>
}

export function Page({ title, lead, action, children }: { title: string; lead?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return <>
    <Box sx={{ display: 'flex', gap: 2, alignItems: 'flex-start', justifyContent: 'space-between', flexWrap: 'wrap', mb: 3 }}>
      <Box><Typography variant="h1">{title}</Typography>{lead && <Typography color="text.secondary" sx={{ mt: .75, maxWidth: '68ch' }}>{lead}</Typography>}</Box>
      {action}
    </Box>
    {children}
  </>
}

export function Panel({ title, note, children, sx }: { title?: string; note?: ReactNode; children: ReactNode; sx?: any }) {
  return <Box component="section" sx={{ bgcolor: ink.paper, border: `1px solid ${ink.line}`, borderRadius: 1, p: { xs: 2, md: 2.5 }, mb: 2.5, minWidth: 0, ...sx }}>
    {title && <Typography variant="h2" sx={{ mb: note ? .25 : 1.5 }}>{title}</Typography>}
    {note && <Typography color="text.secondary" sx={{ mb: 1.5, maxWidth: '75ch' }}>{note}</Typography>}
    {children}
  </Box>
}

export function Loading({ error }: { error?: string }) {
  return error ? <Alert severity="error">{error}</Alert> : <Box sx={{ p: 4, textAlign: 'center' }}><CircularProgress aria-label="Loading" /></Box>
}

const STATUS: Record<string, [string, string, string]> = {
  APPROVED: ['Approved', ink.good, 'M3 8l3.5 3.5L13 5'], ALLOW: ['Approved', ink.good, 'M3 8l3.5 3.5L13 5'], COMPLETED: ['Ready', ink.good, 'M3 8l3.5 3.5L13 5'],
  ACTIVE: ['Active', ink.good, 'M3 8l3.5 3.5L13 5'], AVAILABLE: ['Ready', ink.good, 'M3 8l3.5 3.5L13 5'],
  REVIEW: ['Waiting for approval', ink.warn, 'M8 3v6M8 12v1'], PENDING: ['Waiting for approval', ink.warn, 'M8 3v6M8 12v1'], HELD: ['Held for review', ink.warn, 'M8 3v6M8 12v1'],
  BLOCKED: ['Blocked', ink.bad, 'M4 4l8 8M12 4l-8 8'], REJECTED: ['Rejected', ink.bad, 'M4 4l8 8M12 4l-8 8'], FAILED: ['Failed', ink.bad, 'M4 4l8 8M12 4l-8 8'],
}
export function Status({ value }: { value: string }) {
  const [label, color, d] = STATUS[value] ?? [value.charAt(0) + value.slice(1).toLowerCase(), '#8a9aa0', 'M4 8h8']
  return <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: .75, whiteSpace: 'nowrap', fontWeight: 500 }}>
    <svg width="18" height="18" viewBox="-1 -1 18 18" aria-hidden><circle cx="8" cy="8" r="8" fill={color} /><path d={d} stroke={color === ink.warn ? '#14252b' : '#fff'} strokeWidth="2" fill="none" strokeLinecap="round" /></svg>{label}</Box>
}

const BANDS: [number, number, string, string][] = [[0, 20, 'Allow', ink.good], [20, 40, 'Allow with controls', ink.good], [40, 60, 'Review', ink.warn], [60, 80, 'Block external', ink.serious], [80, 100, 'Block', ink.bad]]

/** Risk ruler: where the data stood before protection and where it stands now. */
export function RiskRuler({ before, after, blocked }: { before: number; after: number; blocked?: boolean }) {
  return <Box role="img" aria-label={`Risk before protection ${before}, after protection ${after}, on a scale from 0 to 100`} sx={{ pt: 5.5, pb: blocked ? 1 : 5.5, px: 1 }}>
    <Box sx={{ position: 'relative' }}>
      <Box sx={{ display: 'flex', gap: '2px' }}>
        {BANDS.map(([a, b, name, c]) => <Tooltip key={a} title={`${a} to ${b}: ${name}`}><Box sx={{ flex: 1, height: 14, bgcolor: c, opacity: a === 20 ? .55 : .9, borderRadius: a === 0 ? '4px 0 0 4px' : b === 100 ? '0 4px 4px 0' : 0 }} /></Tooltip>)}
      </Box>
      {!blocked && <Box aria-hidden sx={{ position: 'absolute', top: 6, height: 2, bgcolor: ink.text, left: `${Math.min(before, after)}%`, width: `${Math.abs(before - after)}%` }} />}
      <Mark at={before} label="Before" up />
      {!blocked && <Mark at={after} label="After" strong />}
    </Box>
  </Box>
}
function Mark({ at, label, up, strong }: { at: number; label: string; up?: boolean; strong?: boolean }) {
  const shift = at < 12 ? '0%' : at > 88 ? '-100%' : '-50%'
  return <Box sx={{ position: 'absolute', left: `${at}%`, top: up ? -8 : -4, height: 26, transition: 'left .7s cubic-bezier(.2,.8,.2,1)' }}>
    <Box sx={{ width: strong ? 4 : 2, height: up ? 22 : 26, bgcolor: ink.text, ml: strong ? '-2px' : '-1px', boxShadow: '0 0 0 2px #fff' }} />
    <Box sx={{ position: 'absolute', whiteSpace: 'nowrap', transform: `translateX(${shift})`, ...(up ? { bottom: 26 } : { top: 28 }), fontSize: strong ? '1.05rem' : '.95rem', fontWeight: strong ? 600 : 500 }}>
      {label} {at}</Box>
  </Box>
}

/** Minimal Markdown for reports. Text is always rendered as text, never as HTML. */
export function Report({ md }: { md: string }) {
  const out: ReactNode[] = [], lines = md.split('\n')
  const plain = (s: string) => s.replace(/\*\*(.+?)\*\*/g, '$1').replace(/`(.+?)`/g, '$1').replace(/(^|\s)\*(\S.*?)\*/g, '$1$2')
  for (let i = 0; i < lines.length; i++) {
    const ln = lines[i].trim()
    const h = ln.match(/^(#{1,6})\s+(.*)/)
    if (h) out.push(<Typography key={i} variant={h[1].length === 1 ? 'h2' : 'h3'} component={h[1].length === 1 ? 'h2' : 'h3'} dir="auto" sx={{ mt: 2.5, mb: 1 }}><WithTokens text={plain(h[2])} /></Typography>)
    else if (ln.startsWith('|')) {
      const rows: string[][] = []
      for (; i < lines.length && lines[i].trim().startsWith('|'); i++) {
        const c = lines[i].trim().replace(/^\||\|$/g, '').split('|').map(x => plain(x.trim()))
        if (!c.every(x => /^:?-+:?$/.test(x))) rows.push(c)
      }
      i--
      out.push(<DataTable key={'t' + i} head={rows[0]} rows={rows.slice(1)} />)
    } else if (/^([-*+•]|\d+[.)])\s+/.test(ln)) out.push(<Box key={i} dir="auto" sx={{ display: 'flex', gap: 1, mb: .5, maxWidth: '78ch' }}><span aria-hidden>•</span><span><WithTokens text={plain(ln.replace(/^([-*+•]|\d+[.)])\s+/, ''))} /></span></Box>)
    else if (ln && !/^[-*_=`]{3,}/.test(ln)) out.push(<Typography key={i} dir="auto" sx={{ mb: 1, maxWidth: '78ch' }}><WithTokens text={plain(ln)} /></Typography>)
  }
  return <>{out}</>
}

export function DataTable({ head, rows }: { head: ReactNode[]; rows: ReactNode[][] }) {
  const numeric = (c: ReactNode) => typeof c === 'number' || (typeof c === 'string' && /^-?[\d.,]+$/.test(c))
  const right = head.map((_, j) => rows.length > 0 && rows.every(r => numeric(r[j]) || r[j] === '' || r[j] === '-'))
  return <Box sx={{ overflowX: 'auto', my: 1 }} tabIndex={0}>
    <Box component="table" sx={{ borderCollapse: 'collapse', minWidth: '60%', '& th': { fontWeight: 500, color: ink.soft, borderBottom: `1px solid ${ink.text}`, whiteSpace: 'nowrap' }, '& td': { borderBottom: `1px solid ${ink.line}` }, '& th, & td': { py: .75, pr: 3, verticalAlign: 'top' } }}>
      <thead><tr>{head.map((h, j) => <th key={j} dir="auto" style={{ textAlign: right[j] ? 'right' : 'start' }}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{head.map((_, j) => <td key={j} dir="auto" style={{ textAlign: right[j] ? 'right' : 'start' }}>{typeof r[j] === 'string' ? <WithTokens text={r[j] as string} /> : r[j]}</td>)}</tr>)}</tbody>
    </Box>
  </Box>
}
