import { animate, motion, useMotionValue, useMotionValueEvent, useReducedMotion, useTransform } from 'motion/react'
import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { flick, Icon, project, rubber } from './kit'
import { woven } from './weave'

const MIN = 4, MAX = 96

/** A carbon form with one line on it. Roll the white sheet back and the AI's pink copy shows what the AI gets.
 *  The roll follows the finger exactly, resists at the ends, keeps its speed when let go, and grows as paper gathers on it. */
export default function Peel({ rest = 46 }: { rest?: number }) {
  const at = useMotionValue(MAX), box = useRef<HTMLDivElement>(null), still = useReducedMotion()
  const clip = useTransform(at, v => `inset(0 ${100 - v}% 0 0)`), left = useTransform(at, v => `${v}%`), width = useTransform(at, v => 18 + (100 - v) * .3)
  const [now, setNow] = useState(rest)
  const grip = useRef<{ offset: number; path: [number, number][] } | null>(null)
  const touched = useRef(false)
  useMotionValueEvent(at, 'change', v => setNow(Math.round(Math.min(MAX, Math.max(MIN, v)))))
  useEffect(() => { if (still) { at.jump(rest); return } 
    // Shows the whole change once, then settles in the middle of the name. Touching it at any moment takes over.
    let c = animate(at, MIN + 8, { type: 'spring', bounce: 0, duration: 1.4, delay: .6 }), off = false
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
  const line = (ai: boolean) => <p className="peel-line">{ai ? <span className="peel-name"><i style={woven('PERSON_T5WN0RGP')} />Sara Ahmad</span> : 'Sara Ahmad'}<br />saved 3,200<br />in May.</p>
  return <div className="peel" ref={box} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
    <div className="peel-sheet ai" aria-hidden>{line(true)}<b>What the AI sees</b></div>
    <motion.div className="peel-sheet" aria-hidden style={{ clipPath: clip }}>{line(false)}<b>What you see</b></motion.div>
    <motion.div className="peel-roll" style={{ left, width, x: '-50%' }} role="slider" tabIndex={0} aria-label="Compare what you see with what the AI sees" aria-valuemin={MIN} aria-valuemax={MAX} aria-valuenow={now} aria-valuetext={`${100 - now}% shown as the AI sees it`}
      onKeyDown={e => { const d = { ArrowLeft: -8, ArrowDown: -8, ArrowRight: 8, ArrowUp: 8, Home: -100, End: 100 }[e.key]; if (d) { e.preventDefault(); step(d) } }}>
      <span><Icon name="drag" size={26} width={2.2} /></span></motion.div>
  </div>
}
