import { animate, motion, useMotionValue, useMotionValueEvent, useReducedMotion, useTransform } from 'motion/react'
import { Fragment, useEffect, useRef, useState, type PointerEvent } from 'react'
import { Token } from './data'
import { flick, Icon, project, rubber } from './kit'

const ROWS: [string, string, string, string, string][] = [
  ['Ahmad Khalil', 'PERSON_7K2M9QXA', '123456789', 'ACCOUNT_4F8TRW2N', '4,500'],
  ['Sara Ahmad', 'PERSON_M3XC81VD', '987654321', 'ACCOUNT_9QH2KB6E', '3,200'],
  ['Rania Odeh', 'PERSON_T5WN0RGP', '778899001', 'ACCOUNT_1ZVD7M4J', '87,500'],
]
const MIN = 5, MAX = 95

/** One table, two readers. Drag the divider to see what the AI sees.
 *  The divider follows the finger exactly, resists at the ends, and keeps its speed when let go. */
export default function Lens({ rest = 40 }: { rest?: number }) {
  const at = useMotionValue(MAX), box = useRef<HTMLDivElement>(null), still = useReducedMotion()
  const clip = useTransform(at, v => `inset(0 0 0 ${v}%)`), left = useTransform(at, v => `${v}%`)
  const [now, setNow] = useState(rest)
  const grip = useRef<{ offset: number; path: [number, number][] } | null>(null)
  const touched = useRef(false)
  useMotionValueEvent(at, 'change', v => setNow(Math.round(Math.min(MAX, Math.max(MIN, v)))))
  useEffect(() => { if (still) { at.jump(rest); return } 
    // Shows the whole change once, then settles between two columns. Touching it at any moment takes over.
    let c = animate(at, MIN, { type: 'spring', bounce: 0, duration: 1.4, delay: .6 }), off = false
    c.then(() => { if (!off && !touched.current) c = animate(at, rest, { type: 'spring', bounce: 0, duration: 1.1, delay: .5 }) })
    return () => { off = true; c.stop() }
  }, [at, rest, still])

  const pct = (x: number) => { const r = box.current!.getBoundingClientRect(); return (x - r.left) / r.width * 100 }
  function down(e: PointerEvent) {
    touched.current = true
    at.stop()
    box.current!.setPointerCapture(e.pointerId)
    // Keep the distance between finger and divider when it is grabbed near by; a press elsewhere brings it over
    const gap = at.get() - pct(e.clientX)
    grip.current = { offset: Math.abs(gap) < 8 ? gap : 0, path: [[e.timeStamp, pct(e.clientX)]] }
    if (Math.abs(gap) >= 8) animate(at, Math.min(MAX, Math.max(MIN, pct(e.clientX))), { type: 'spring', bounce: 0, duration: .3 })
  }
  function move(e: PointerEvent) {
    const g = grip.current
    if (!g) return
    const x = pct(e.clientX)
    if (g.path.length === 1 && Math.abs(x - g.path[0][1]) < .4) return
    g.path = [...g.path.slice(-5), [e.timeStamp, x]]
    const want = x + g.offset
    at.stop()
    at.set(want < MIN ? MIN - rubber(MIN - want, 30) : want > MAX ? MAX + rubber(want - MAX, 30) : want)
  }
  function up() {
    const g = grip.current
    grip.current = null
    if (!g || g.path.length < 2) return
    const [t0, x0] = g.path[0], [t1, x1] = g.path[g.path.length - 1], v = t1 > t0 ? (x1 - x0) / (t1 - t0) * 1000 : 0
    animate(at, Math.min(MAX, Math.max(MIN, at.get() + project(v, .99))), { ...flick, velocity: v })
  }
  const step = (d: number) => { touched.current = true; animate(at, Math.min(MAX, Math.max(MIN, now + d)), { type: 'spring', bounce: 0, duration: .25 }) }
  const layer = (ai: boolean) => <><span>Customer</span><span>Account</span><span>Balance</span>{ROWS.map(r => <Fragment key={r[0]}><span>{ai ? <Token>{r[1].slice(0, 11)}</Token> : r[0]}</span><span>{ai ? <Token>{r[3].slice(0, 12)}</Token> : r[2]}</span><span>{r[4]}</span></Fragment>)}</>
  return <figure>
    <div className="lens" ref={box} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
      <div className="lens-layer" aria-hidden>{layer(false)}</div>
      <motion.div className="lens-layer ai" aria-hidden style={{ clipPath: clip }}>{layer(true)}</motion.div>
      <motion.div className="lens-bar" style={{ left }} role="slider" tabIndex={0} aria-label="Compare what you see with what the AI sees" aria-valuemin={MIN} aria-valuemax={MAX} aria-valuenow={now} aria-valuetext={`${100 - now}% shown as the AI sees it`}
        onKeyDown={e => { const d = { ArrowLeft: -8, ArrowDown: -8, ArrowRight: 8, ArrowUp: 8, Home: -100, End: 100 }[e.key]; if (d) { e.preventDefault(); step(d) } }}>
        <span className="lens-knob"><Icon name="drag" size={22} width={2} /></span></motion.div>
    </div>
    <figcaption className="lens-key"><span>What you see</span><span>What the AI sees</span></figcaption>
  </figure>
}
