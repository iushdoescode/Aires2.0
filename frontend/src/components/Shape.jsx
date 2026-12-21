import { motion, useReducedMotion } from 'framer-motion'

// Soft, flat illustrations drawn from simple shapes. They replace the old ASCII mascots.
//   <Shape kind="buddy" />   the AIRES character: used for the interviewer and loading states
//   <Shape kind="spark" />   a small sparkle cluster: used for empty states and side panels
//   <HeroArt />              the landing-page illustration: a resume being marked up

const P = {
  purple: '#8a6cff',
  deep: '#6c4ef2',
  lilac: '#e6deff',
  yellow: '#f7dc3b',
  coral: '#ff705d',
  blue: '#2ba0ff',
  ink: '#2b2a30',
  white: '#ffffff',
}

function Buddy({ talking }) {
  return (
    <svg viewBox="0 0 160 140" width="100%" height="100%" aria-hidden>
      <circle cx="122" cy="28" r="11" fill={P.yellow} />
      <path d="M18 112c0-34 26-62 62-62s62 28 62 62v4a10 10 0 0 1-10 10H28a10 10 0 0 1-10-10Z" fill={P.purple} />
      <circle cx="80" cy="56" r="30" fill={P.lilac} />
      <circle cx="69" cy="54" r="4" fill={P.ink} />
      <circle cx="91" cy="54" r="4" fill={P.ink} />
      <motion.ellipse
        cx="80" cy="68" rx="8" fill={P.coral}
        animate={{ ry: talking ? [2, 6, 2] : 2.5 }}
        transition={{ duration: 0.4, repeat: talking ? Infinity : 0 }}
      />
      <path d="M8 70c8-6 14-6 22 0" stroke={P.blue} strokeWidth="5" fill="none" strokeLinecap="round" />
    </svg>
  )
}

function Spark() {
  return (
    <svg viewBox="0 0 160 130" width="100%" height="100%" aria-hidden>
      <circle cx="44" cy="84" r="34" fill={P.coral} />
      <path d="M100 14c4 24 13 33 37 37-24 4-33 13-37 37-4-24-13-33-37-37 24-4 33-13 37-37Z" fill={P.yellow} />
      <circle cx="128" cy="104" r="12" fill={P.blue} />
      <path d="M20 22c8-8 16-8 24 0s16 8 24 0" stroke={P.purple} strokeWidth="6" fill="none" strokeLinecap="round" />
    </svg>
  )
}

export default function Shape({ kind = 'buddy', size = 150, active = false, float = true }) {
  return (
    <motion.div
      className="shape"
      style={{ width: size, height: size * 0.87 }}
      animate={float ? { y: [0, -8, 0], scale: active ? [1, 1.04, 1] : 1 } : undefined}
      transition={{ duration: active ? 1 : 3.4, repeat: Infinity, ease: 'easeInOut' }}
      aria-hidden
    >
      {kind === 'spark' ? <Spark /> : <Buddy talking={active} />}
    </motion.div>
  )
}

// The landing illustration: a resume page with a few edits being made to it.
// Each part moves a little on its own, so the scene feels alive without being busy.
export function HeroArt() {
  const reduce = useReducedMotion()
  const loop = (duration, delay = 0) => ({ duration, delay, repeat: Infinity, ease: 'easeInOut' })
  const bob = (dy, duration, delay) => (reduce ? {} : { animate: { y: [0, dy, 0] }, transition: loop(duration, delay) })
  const line = (y, w, c = '#e3ddcc') => <rect x="92" y={y} width={w} height="9" rx="4.5" fill={c} />
  return (
    <svg viewBox="0 0 440 360" width="100%" height="100%" aria-hidden style={{ overflow: 'visible' }}>
      <motion.circle cx="350" cy="70" r="48" fill={P.yellow} {...bob(-12, 4.2, 0)} />
      <motion.circle cx="60" cy="300" r="40" fill={P.coral} {...bob(10, 5, 0.6)} />
      <motion.path
        d="M30 70c14-14 28-14 42 0s28 14 42 0" stroke={P.white} strokeWidth="8" fill="none" strokeLinecap="round"
        initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.2, delay: 0.8, ease: 'easeInOut' }}
      />
      <motion.g
        style={{ originX: '220px', originY: '190px' }}
        initial={{ rotate: 6, y: 40, opacity: 0 }}
        animate={{ rotate: -4, y: 0, opacity: 1 }}
        transition={{ type: 'spring', stiffness: 70, damping: 14, delay: 0.3 }}
      >
        <rect x="70" y="40" width="270" height="300" rx="22" fill={P.white} />
        <circle cx="112" cy="84" r="20" fill={P.lilac} />
        <rect x="142" y="72" width="110" height="12" rx="6" fill={P.ink} />
        <rect x="142" y="92" width="74" height="8" rx="4" fill="#cfc8b6" />
        {line(130, 200)}
        {line(148, 220)}
        <motion.rect
          x="88" y="162" width="236" height="30" rx="10" fill={P.lilac}
          style={{ originX: '88px' }} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.7, delay: 1.1, ease: [0.22, 1, 0.36, 1] }}
        />
        <motion.rect
          x="92" y="173" width="170" height="9" rx="4.5" fill={P.purple}
          style={{ originX: '92px' }} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.8, delay: 1.4, ease: [0.22, 1, 0.36, 1] }}
        />
        {line(206, 190)}
        {line(224, 150)}
        {line(256, 210)}
        {line(274, 120)}
        <rect x="88" y="296" width="70" height="22" rx="11" fill={P.yellow} />
      </motion.g>
      <motion.g
        style={{ originX: '360px', originY: '236px' }}
        initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', stiffness: 260, damping: 12, delay: 1.9 }}
      >
        <circle cx="360" cy="236" r="34" fill={P.purple} />
        <motion.path
          d="M345 237l10 10 20-22" stroke={P.white} strokeWidth="7" fill="none" strokeLinecap="round" strokeLinejoin="round"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.4, delay: 2.1 }}
        />
      </motion.g>
      <motion.path
        d="M392 150c4 20 11 27 31 31-20 4-27 11-31 31-4-20-11-27-31-31 20-4 27-11 31-31Z" fill={P.white}
        style={{ originX: '392px', originY: '181px' }}
        animate={reduce ? undefined : { rotate: [0, 90, 180], scale: [1, 0.8, 1] }}
        transition={loop(6)}
      />
      <motion.circle cx="402" cy="318" r="14" fill={P.blue} {...bob(-8, 3.4, 1)} />
    </svg>
  )
}
