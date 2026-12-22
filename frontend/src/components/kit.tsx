import { AnimatePresence, animate, motion, useDragControls, useMotionValue, useReducedMotion } from 'motion/react'
import { useEffect, useId, useLayoutEffect, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

/** Critically damped by default. Bounce only where a gesture carried momentum. */
export const spring = { type: 'spring', bounce: 0, duration: .4 } as const
export const flick = { type: 'spring', bounce: .2, duration: .4 } as const
/** Where a flick would come to rest (scroll deceleration). */
export const project = (v: number, rate = .998) => v / 1000 * rate / (1 - rate)
export const rubber = (over: number, size: number) => over * size * .55 / (size + .55 * Math.abs(over))

const PATHS = {
  reports: 'M7 3.5h7l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5zM13.5 3.5V8H18M8.5 12.5h7M8.5 16h4.5',
  approvals: 'M12 3l7 2.5v5.5c0 4.5-3 8-7 9.5-4-1.5-7-5-7-9.5V5.5zM8.8 12l2.3 2.3 4.2-4.6',
  policies: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4zM9 14.8a2.2 2.2 0 1 0 0 4.4 2.2 2.2 0 0 0 0-4.4z',
  dashboards: 'M4.5 20h15M7 16.5V11M12 16.5V5M17 16.5V8.5', audit: 'M12 4a8 8 0 1 1-7.4 5M4 4.5V9h4.5M12 8v4.3l3 1.7',
  admin: 'M9 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 19.5c0-3 2.5-5 6-5s6 2 6 5M15.5 5a3.2 3.2 0 0 1 0 6.2M17.5 14.8c2.2.6 3.5 2.3 3.5 4.7',
  guide: 'M12 6.5C10 5 7.5 4.5 4 4.8v13.4c3.5-.3 6 .2 8 1.8 2-1.6 4.5-2.1 8-1.8V4.8c-3.5-.3-6 .2-8 1.7zM12 6.5V20',
  upload: 'M12 15.5V4.5M7.5 9L12 4.5 16.5 9M4.5 15v3.5A1.5 1.5 0 0 0 6 20h12a1.5 1.5 0 0 0 1.5-1.5V15', download: 'M12 4.5v11M7.5 11l4.5 4.5 4.5-4.5M4.5 19.5h15',
  account: 'M12 11.5a3.75 3.75 0 1 0 0-7.5 3.75 3.75 0 0 0 0 7.5zM5 20c.4-3.3 3.2-5.3 7-5.3s6.6 2 7 5.3', chevron: 'M9.5 6l6 6-6 6', back: 'M14.5 6l-6 6 6 6', close: 'M6.5 6.5l11 11M17.5 6.5l-11 11', check: 'M5.5 12.5l4.3 4.3 8.7-9.6', plus: 'M12 5.5v13M5.5 12h13', more: 'M5.5 12h.01M12 12h.01M18.5 12h.01', help: 'M9 9.3a3 3 0 1 1 4.3 2.7c-.9.5-1.3 1-1.3 2M12 17.2v.01',
  lock: 'M7 10.5h10a1.5 1.5 0 0 1 1.5 1.5v6.5A1.5 1.5 0 0 1 17 20H7a1.5 1.5 0 0 1-1.5-1.5V12A1.5 1.5 0 0 1 7 10.5zM8 10.5V8a4 4 0 0 1 8 0v2.5', file: 'M7 3.5h7l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5zM13.5 3.5V8H18',
  search: 'M11 4.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM16 16l4 4', pen: 'M4.5 19.5l1-4L16 5l3 3L8.5 18.5zM14 7l3 3', out: 'M10 4.5H6A1.5 1.5 0 0 0 4.5 6v12A1.5 1.5 0 0 0 6 19.5h4M14.5 8l4 4-4 4M18.5 12H9.5', drag: 'M9 8l-4 4 4 4M15 8l4 4-4 4',
  cpu: 'M7.5 6h9A1.5 1.5 0 0 1 18 7.5v9a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 6 16.5v-9A1.5 1.5 0 0 1 7.5 6zM10 10h4v4h-4zM9.5 6V3.5M14.5 6V3.5M9.5 20.5V18M14.5 20.5V18M6 9.5H3.5M6 14.5H3.5M20.5 9.5H18M20.5 14.5H18', scan: 'M4.5 8.5V6A1.5 1.5 0 0 1 6 4.5h2.5M15.5 4.5H18A1.5 1.5 0 0 1 19.5 6v2.5M19.5 15.5V18a1.5 1.5 0 0 1-1.5 1.5h-2.5M8.5 19.5H6A1.5 1.5 0 0 1 4.5 18v-2.5M8 12h8',
} as const
export type IconName = keyof typeof PATHS
export const Icon = ({ name, size = 22, width = 1.7 }: { name: IconName; size?: number; width?: number }) =>
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === 'more' ? 2.8 : width} strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={PATHS[name]} /></svg>

type Look = 'main-act' | 'bare' | 'danger' | 'risky' | 'bare risky' | ''
type BtnProps = { look?: Look; size?: 'big' | 'tiny' | 'round' | ''; to?: string; href?: string; icon?: IconName } & ButtonHTMLAttributes<HTMLButtonElement>
export function Button({ look = '', size = '', to, href, icon, children, className = '', ...rest }: BtnProps) {
  const cls = `btn ${look} ${size} ${className}`, inner = <>{icon && <Icon name={icon} size={size === 'tiny' ? 17 : 20} />}{children}</>
  if (to) return <Link className={cls} to={to} aria-label={rest['aria-label']} title={rest.title}>{inner}</Link>
  if (href) return <a className={cls} href={href}>{inner}</a>
  return <button type="button" className={cls} {...rest}>{inner}</button>
}

type FieldBase = { label: string; hint?: ReactNode; className?: string }
export function TextField({ label, hint, className = '', value, onChange, area, rows = 3, ...rest }: FieldBase & { value?: string | number; onChange?: (v: string) => void; area?: boolean; rows?: number } & Omit<InputHTMLAttributes<any>, 'onChange' | 'value'>) {
  const own = useId(), id = rest.id ?? own, p = { className: 'input', value, onChange: (e: any) => onChange?.(e.target.value), 'aria-describedby': hint ? id + 'h' : undefined, ...rest, id }
  return <div className={`field ${className}`}><label htmlFor={id}>{label}</label>{area ? <textarea rows={rows} {...p} /> : <input {...p} />}{hint && <small id={id + 'h'}>{hint}</small>}</div>
}
export type Option = readonly [value: string, label: string, disabled?: boolean]
export function SelectField({ label, hint, className = '', value, onChange, options, disabled }: FieldBase & { value: string; onChange: (v: string) => void; options: readonly Option[]; disabled?: boolean }) {
  const id = useId()
  return <div className={`field ${className}`}><label htmlFor={id}>{label}</label><select id={id} className="input" value={value} disabled={disabled} onChange={e => onChange(e.target.value)} aria-describedby={hint ? id + 'h' : undefined}>
    {options.map(([v, l, off]) => <option key={v} value={v} disabled={off}>{l}</option>)}</select>{hint && <small id={id + 'h'}>{hint}</small>}</div>
}
export function Check({ checked, onChange, children, disabled, radio, pick }: { checked: boolean; onChange: (c: boolean) => void; children: ReactNode; disabled?: boolean; radio?: string; pick?: boolean }) {
  return <label className={`check ${pick ? 'pick' : ''}`}><input type={radio ? 'radio' : 'checkbox'} name={radio} checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)} /><span>{children}</span></label>
}
export const Switch = ({ checked, onChange, children }: { checked: boolean; onChange: (c: boolean) => void; children: ReactNode }) =>
  <label className="switch"><input type="checkbox" role="switch" checked={checked} onChange={e => onChange(e.target.checked)} />{children}</label>

/** One choice of a few. Real radio buttons, so arrow keys and screen readers work. */
export function Segmented({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: readonly Option[] }) {
  const id = useId()
  return <div className="seg" role="radiogroup" aria-label={label}>{options.map(([v, l]) => <label key={v}>
    {v === value && <motion.span layoutId={id} className="thumb" transition={spring} style={{ borderRadius: 5 }} />}
    <span>{l}</span><input type="radio" name={id} checked={v === value} onChange={() => onChange(v)} /></label>)}</div>
}

const TONE = { info: ['var(--ink)', 'M8 7.5V12M8 4.5v.01', '#fff'], good: ['var(--good)', 'M4.5 8.3l2.5 2.5 4.5-5', '#fff'], warn: ['var(--warn)', 'M8 4v5M8 11.8v.01', '#1b1c1f'], bad: ['var(--bad)', 'M5.2 5.2l5.6 5.6M10.8 5.2l-5.6 5.6', '#fff'], idle: ['#8b8f99', 'M5 8h6', '#fff'] } as const
export type Tone = keyof typeof TONE
export const Mark = ({ tone, size = 19 }: { tone: Tone; size?: number }) => <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden><circle cx="8" cy="8" r="8" fill={TONE[tone][0]} /><path d={TONE[tone][1]} stroke={tone === 'info' ? 'var(--sheet)' : TONE[tone][2]} strokeWidth="1.9" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
export function Notice({ tone = 'info', children, action, onClose }: { tone?: Exclude<Tone, 'idle'>; children: ReactNode; action?: ReactNode; onClose?: () => void }) {
  return <motion.div className={`notice ${tone}`} role={tone === 'bad' ? 'alert' : 'status'} initial={{ opacity: 0, scale: .97 }} animate={{ opacity: 1, scale: 1 }} transition={spring}><Mark tone={tone} /><div className="grow">{children}</div>{action}
    {onClose && <Button look="bare" size="tiny" onClick={onClose}>Dismiss</Button>}</motion.div>
}
const STATUS: Record<string, [string, Tone]> = {
  APPROVED: ['Approved', 'good'], ALLOW: ['Approved', 'good'], COMPLETED: ['Ready', 'good'], ACTIVE: ['Active', 'good'], AVAILABLE: ['Ready', 'good'], REVIEW: ['Waiting for approval', 'warn'], PENDING: ['Waiting for approval', 'warn'],
  HELD: ['Held for review', 'warn'], BLOCKED: ['Blocked', 'bad'], REJECTED: ['Rejected', 'bad'], FAILED: ['Failed', 'bad'], RUNNING: ['Writing', 'info'], QUEUED: ['Starting', 'info'], CANCELLED: ['Stopped', 'idle'],
}
export function Status({ value }: { value: string }) {
  const [label, tone] = STATUS[value] ?? [value.charAt(0) + value.slice(1).toLowerCase(), 'idle' as const]
  return <span className="status"><Mark tone={tone} size={17} />{label}</span>
}

export function Loading({ error, retry, rows = 4 }: { error?: string; retry?: () => void; rows?: number }) {
  if (error) return <Notice tone="bad" action={retry && <Button size="tiny" onClick={retry}>Try again</Button>}>{error}</Notice>
  return <div role="status" aria-label="Loading" style={{ display: 'grid', gap: '.875rem', padding: '.25rem 0' }}>{Array.from({ length: rows }, (_, i) => <div key={i} className="bone" style={{ height: '1.125rem', width: `${[92, 74, 84, 58, 80, 66][i % 6]}%` }} />)}</div>
}
export const Empty = ({ icon, children, action }: { icon: IconName; children: ReactNode; action?: ReactNode }) => <div className="empty"><span className="glyph" style={{ width: '3.25rem', height: '3.25rem' }}><Icon name={icon} size={28} /></span><p>{children}</p>{action}</div>
export function Card({ title, note, children, className = '' }: { title?: ReactNode; note?: ReactNode; children?: ReactNode; className?: string }) {
  return <section className={`card ${className}`}>{title && <h2>{title}</h2>}{note && <p className="note">{note}</p>}{children}</section>
}
/** Opens in place and can be reversed at any moment. */
export const Reveal = ({ open, children }: { open: boolean; children: ReactNode }) => <AnimatePresence initial={false}>{open &&
  <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={spring} style={{ overflow: 'clip', overflowClipMargin: 8 }}>{children}</motion.div>}</AnimatePresence>

/** List rows arrive one after another, but never keep anyone waiting. */
export const Rows = ({ children }: { children: ReactNode[] }) => <ul className="list">{children.map((c: any, i) => <motion.li key={c?.key ?? i} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ ...spring, delay: Math.min(i, 8) * .03 }}>{c}</motion.li>)}</ul>

/** A modal surface. Rises from below, leaves the same way, and on a phone follows the finger. */
export function Sheet({ open, ...p }: { open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  return <AnimatePresence>{open && <SheetBody key="s" {...p} />}</AnimatePresence>
}
function SheetBody({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null), body = useRef<HTMLDivElement>(null), id = useId()
  const y = useMotionValue(0), grab = useDragControls(), still = useReducedMotion()
  const narrow = typeof matchMedia === 'function' && matchMedia('(max-width: 860px)').matches
  useLayoutEffect(() => { const before = document.activeElement as HTMLElement | null; ref.current?.showModal(); body.current?.focus({ preventScroll: true }); return () => before?.focus?.({ preventScroll: true }) }, [])
  const away = narrow ? { y: '100%' } : { y: 36, scale: .96, opacity: 0 }
  return <motion.dialog ref={ref} className="sheet" aria-labelledby={id} onCancel={e => { e.preventDefault(); onClose() }} onPointerDown={e => { if (e.target === ref.current) onClose() }}
    initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: .22 }}>
    <motion.div ref={body} tabIndex={-1} className="sheet-body" style={{ y }} initial={still ? { opacity: 0 } : away} animate={still ? { opacity: 1 } : { y: 0, scale: 1, opacity: 1 }} exit={still ? { opacity: 0 } : away} transition={spring}
      drag={narrow ? 'y' : false} dragListener={false} dragControls={grab} dragConstraints={{ top: 0, bottom: 0 }} dragElastic={{ top: .06, bottom: 1 }} dragMomentum={false}
      onDragEnd={(_, i) => { if (i.offset.y + project(i.velocity.y) > (body.current?.offsetHeight ?? 400) / 2) onClose(); else animate(y, 0, { ...flick, velocity: i.velocity.y }) }}>
      <div className="grab" onPointerDown={e => grab.start(e)} /><div className="sheet-head"><h2 id={id}>{title}</h2><Button size="round" aria-label="Close" onClick={onClose}><Icon name="close" size={18} width={2} /></Button></div>
      <div className="sheet-main">{children}</div>{footer && <div className="sheet-foot">{footer}</div>}
    </motion.div></motion.dialog>
}

/** Counts to its value. Screen readers get the final number at once. */
export function Count({ from = 0, to, suffix = '' }: { from?: number; to: number; suffix?: string }) {
  const still = useReducedMotion(), [n, setN] = useState(still ? to : from), now = useRef(still ? to : from)
  useEffect(() => { if (still) { setN(to); return } const c = animate(now.current, to, { type: 'spring', bounce: 0, duration: 1, onUpdate: v => { now.current = v; setN(v) } }); return () => c.stop() }, [to, still])
  const places = Number.isInteger(to) ? 0 : 1
  return <><span aria-hidden>{n.toLocaleString(undefined, { minimumFractionDigits: places, maximumFractionDigits: places })}{suffix}</span><span className="hide">{to}{suffix}</span></>
}
