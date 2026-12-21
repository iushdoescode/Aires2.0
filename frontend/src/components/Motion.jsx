import { useEffect, useRef } from 'react'
import { animate, motion, useInView, useReducedMotion, useScroll, useTransform } from 'framer-motion'

const EASE = [0.22, 1, 0.36, 1]

// A purple wave under a word that draws itself in.
export function Squiggle({ children, delay = 0.6 }) {
  const ref = useRef(null)
  const seen = useInView(ref, { once: true })
  return (
    <span className="squiggle" ref={ref}>
      {children}
      <svg viewBox="0 0 120 16" preserveAspectRatio="none" aria-hidden>
        <motion.path
          d="M2 10c10-9 18-9 28 0s18 9 28 0 18-9 28 0 18 9 28 0"
          initial={{ pathLength: 0 }}
          animate={seen ? { pathLength: 1 } : undefined}
          transition={{ duration: 0.9, delay, ease: 'easeInOut' }}
        />
      </svg>
    </span>
  )
}

// Text whose words slide up from behind a mask, one after another.
// `lines` is a list of lines; each line is a list of words. A word is a string,
// or { text, squiggle: true } to draw a wave under it.
export function RevealText({ as = 'h2', lines, className, delay = 0, onView = true }) {
  const Tag = motion[as]
  const ref = useRef(null)
  const seen = useInView(ref, { once: true, margin: '-60px' })
  const show = onView ? seen : true
  let i = 0
  return (
    <Tag ref={ref} className={className} aria-label={lines.map((l) => l.map((w) => w.text ?? w).join(' ')).join(' ')}>
      {lines.map((line, li) => (
        <span className="reveal-line" key={li} aria-hidden>
          {line.map((w, wi) => {
            const n = i++
            const word = typeof w === 'string' ? w : w.text
            return (
              <span key={wi}>
              <span className="reveal-mask">
                <motion.span
                  className="reveal-word"
                  initial={{ y: '110%' }}
                  animate={show ? { y: '0%' } : undefined}
                  transition={{ duration: 0.8, delay: delay + n * 0.07, ease: EASE }}
                >
                  {w.squiggle ? <Squiggle delay={delay + n * 0.07 + 0.5}>{word}</Squiggle> : word}
                </motion.span>
              </span>
              {wi < line.length - 1 ? ' ' : ''}
              </span>
            )
          })}
        </span>
      ))}
    </Tag>
  )
}

// Moves its children vertically as the page scrolls past, for a layered, parallax feel.
export function Parallax({ children, from = 40, to = -40, className, style }) {
  const ref = useRef(null)
  const reduce = useReducedMotion()
  // On narrow screens blocks are stacked, so keep the drift small enough that they never overlap
  const k = typeof window !== 'undefined' && window.innerWidth < 960 ? 0.25 : 1
  from *= k
  to *= k
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start end', 'end start'] })
  const y = useTransform(scrollYProgress, [0, 1], reduce ? [0, 0] : [from, to])
  return (
    <motion.div ref={ref} className={className} style={{ ...style, y }}>
      {children}
    </motion.div>
  )
}

// A rounded block that grows to full size as it scrolls into view.
export function GrowIn({ children, className, as = 'section', ...rest }) {
  const ref = useRef(null)
  const reduce = useReducedMotion()
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start end', 'start 35%'] })
  const scale = useTransform(scrollYProgress, [0, 1], reduce ? [1, 1] : [0.9, 1])
  const radius = useTransform(scrollYProgress, [0, 1], reduce ? [44, 44] : [96, 44])
  const Tag = motion[as]
  return (
    <Tag ref={ref} className={className} style={{ scale, borderRadius: radius }} {...rest}>
      {children}
    </Tag>
  )
}

// A number that counts up the first time it scrolls into view.
export function CountUp({ value, duration = 1.4 }) {
  const ref = useRef(null)
  const seen = useInView(ref, { once: true, margin: '-40px' })
  const reduce = useReducedMotion()
  useEffect(() => {
    if (!seen || reduce) return
    const controls = animate(0, value, {
      duration,
      ease: 'easeOut',
      onUpdate: (v) => { if (ref.current) ref.current.textContent = Math.round(v) },
    })
    return () => controls.stop()
  }, [seen, reduce, value, duration])
  return <span ref={ref}>{reduce ? value : 0}</span>
}

// Fade-and-rise when a block scrolls into view.
export const reveal = {
  initial: { opacity: 0, y: 40 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: true, margin: '-80px' },
  transition: { duration: 0.8, ease: EASE },
}
