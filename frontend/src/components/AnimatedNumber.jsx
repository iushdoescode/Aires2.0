import { useEffect, useRef } from 'react'
import { animate } from 'framer-motion'

export default function AnimatedNumber({ value, duration = 0.6 }) {
  const ref = useRef(null)
  const from = useRef(value)

  useEffect(() => {
    const controls = animate(from.current, value, {
      duration,
      ease: 'easeOut',
      onUpdate: (v) => { if (ref.current) ref.current.textContent = Math.round(v) },
    })
    from.current = value
    return () => controls.stop()
  }, [value, duration])

  return <span ref={ref}>{value}</span>
}
