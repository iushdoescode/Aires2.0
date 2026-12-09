import { useEffect, useState } from 'react'
import { motion, useAnimationControls } from 'framer-motion'
import PixelMascot from './PixelMascot'

// A mascot that slowly swims back and forth along the bottom of the screen.
export default function Roamer({ shape = 'fish', bottom = 40, cell = 16 }) {
  const controls = useAnimationControls()
  const [flip, setFlip] = useState(false)

  useEffect(() => {
    let alive = true
    const width = cell * 12
    async function swim() {
      let goingRight = true
      while (alive) {
        const max = Math.max(window.innerWidth - width - 24, 24)
        setFlip(!goingRight)
        await controls.start({
          x: goingRight ? max : 24,
          transition: { duration: 14 + Math.random() * 6, ease: 'easeInOut' },
        })
        goingRight = !goingRight
      }
    }
    controls.set({ x: 24 })
    swim()
    return () => {
      alive = false
      controls.stop()
    }
  }, [controls, cell])

  return (
    <motion.div className="roamer" style={{ bottom, left: 0 }} animate={controls}>
      <PixelMascot shape={shape} cell={cell} flip={shape === 'fish' && flip} />
    </motion.div>
  )
}
