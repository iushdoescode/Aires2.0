import { useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import PixelMascot from './PixelMascot'

// A mascot that slowly swims back and forth along the bottom of the screen.
//
// framer-motion repeats the animation itself. An earlier version looped on
// `await controls.start(...)`: when the page changed, the element went away before the
// loop's cleanup ran, start() then resolved instantly, and the loop spun forever and
// froze the tab.
export default function Roamer({ shape = 'fish', bottom = 40, cell = 16 }) {
  const width = cell * 12
  const travel = () => Math.max(window.innerWidth - width - 24, 24)
  const [max, setMax] = useState(travel)
  const [flip, setFlip] = useState(false)
  const last = useRef(24)
  const [duration] = useState(() => 14 + Math.random() * 6)

  useEffect(() => {
    const onResize = () => setMax(travel())
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [width])

  return (
    <motion.div
      className="roamer"
      style={{ bottom, left: 0 }}
      initial={{ x: 24 }}
      animate={{ x: [24, max] }}
      transition={{ duration, ease: 'easeInOut', repeat: Infinity, repeatType: 'reverse' }}
      onUpdate={({ x }) => {
        // Face the way it's swimming
        const goingLeft = x < last.current
        if (goingLeft !== flip && Math.abs(x - last.current) > 0.01) setFlip(goingLeft)
        last.current = x
      }}
    >
      <PixelMascot shape={shape} cell={cell} flip={shape === 'fish' && flip} />
    </motion.div>
  )
}
