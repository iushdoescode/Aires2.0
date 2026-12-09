import { useEffect, useMemo, useState } from 'react'
import { motion } from 'framer-motion'

// Each string is a row; a space is an empty cell, '@' is the white eye.
const SHAPES = {
  fish: {
    color: 'var(--coral)',
    rows: [
      '   S%S%',
      ';  $;$;$;',
      'tx xtxt@tx',
      'S%S%S%S%S%S',
      '$; ;$;$;$;',
      'x  txtxtx',
      '   S%S%',
    ],
  },
  star: {
    color: 'var(--yellow)',
    rows: [
      '    %S',
      '    ;$',
      'txtxtxtxtx',
      ' %S%S%S%S',
      '  $;$;$;',
      ' txt  xtx',
      ' S%    S%',
    ],
  },
}

const GLYPHS = 'S%$;tx'

export default function PixelMascot({ shape = 'fish', cell = 18, color, active = false, flip = false, float = true }) {
  const def = SHAPES[shape]
  const cols = Math.max(...def.rows.map((r) => r.length))
  const base = useMemo(() => def.rows.map((r) => r.padEnd(cols, ' ').split('')), [def, cols])
  const [grid, setGrid] = useState(base)
  const [blink, setBlink] = useState(false)

  // Shuffle a few glyphs now and then so the mascot feels alive; faster while "active".
  useEffect(() => {
    const id = setInterval(() => {
      setGrid((g) =>
        g.map((row) =>
          row.map((ch) =>
            ch !== ' ' && ch !== '@' && Math.random() < (active ? 0.25 : 0.06)
              ? GLYPHS[Math.floor(Math.random() * GLYPHS.length)]
              : ch,
          ),
        ),
      )
    }, active ? 160 : 700)
    return () => clearInterval(id)
  }, [active])

  useEffect(() => {
    const id = setInterval(() => {
      setBlink(true)
      setTimeout(() => setBlink(false), 160)
    }, 3200)
    return () => clearInterval(id)
  }, [])

  return (
    <motion.div
      className="pixel"
      style={{ '--cell': `${cell}px`, gridTemplateColumns: `repeat(${cols}, auto)`, scaleX: flip ? -1 : 1 }}
      animate={float ? { y: [0, -8, 0], rotate: active ? [0, -3, 3, 0] : [0, -1.5, 0] } : undefined}
      transition={{ duration: active ? 0.9 : 3.2, repeat: Infinity, ease: 'easeInOut' }}
      aria-hidden
    >
      {grid.flatMap((row, r) =>
        row.map((ch, c) => {
          const empty = ch === ' '
          const eye = ch === '@'
          return (
            <span
              key={`${r}-${c}`}
              className={`pixel-cell${empty ? ' empty' : ''}${eye ? ' eye' : ''}`}
              style={empty ? undefined : { background: color || def.color }}
            >
              {empty ? '' : eye ? (blink ? '-' : '@') : ch}
            </span>
          )
        }),
      )}
    </motion.div>
  )
}
