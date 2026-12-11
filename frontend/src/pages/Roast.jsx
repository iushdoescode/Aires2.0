import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { Loading, Page, TopBar, popIn, stagger } from '../components/Layout'
import Roamer from '../components/Roamer'
import { useApp } from '../context/AppContext'
import { roastResume } from '../api'

const HEATS = [
  { id: 'mild', label: 'Mild' },
  { id: 'spicy', label: 'Spicy' },
  { id: 'scorched', label: 'Scorched' },
]

const TITLES = {
  mild: 'medium rare. gently.',
  spicy: 'well done. charred, even.',
  scorched: 'extra crispy. no survivors.',
}

export default function Roast() {
  const { resume, setResume, addHistory } = useApp()
  const navigate = useNavigate()
  const [heat, setHeat] = useState('spicy')
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    setData(null)
    setError('')
    roastResume(resume.id, heat)
      .then((d) => {
        if (cancelled) return
        setData(d)
        addHistory({ type: 'Roast', summary: `${heat} roast, burn meter ${d.meter}/10` })
      })
      .catch((e) => {
        if (cancelled) return
        if (e.status === 404) setResume(null) // server no longer has this resume
        else setError(e.message)
      })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [heat, resume.id])

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <AnimatePresence mode="wait">
            <motion.h1 key={heat} className="title" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }}>
              {TITLES[heat]}
            </motion.h1>
          </AnimatePresence>
          <p className="subtitle">About the page, never about you.</p>
        </div>
        <div className="chips">
          {HEATS.map((h) => (
            <button key={h.id} className={`btn chip${heat === h.id ? ' active coral' : ''}`} onClick={() => setHeat(h.id)}>
              {h.label}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="error-text">Couldn’t roast that: {error}</p>}
      {!data && !error && <Loading text="Preheating the grill…" />}

      {data && (
        <motion.div key={heat} variants={stagger} initial="hidden" animate="show">
          <motion.div className="card yellow burn-card" variants={popIn}>
            <div className="burn-meter">
              Burn meter: {data.meter} of 10
              <div className="burn-bars">
                {Array.from({ length: 10 }, (_, i) => (
                  <motion.span
                    key={i}
                    className={i < data.meter ? 'on' : ''}
                    initial={{ scale: 0 }}
                    animate={{ scale: 1 }}
                    transition={{ delay: 0.2 + i * 0.05, type: 'spring', stiffness: 400 }}
                  />
                ))}
              </div>
            </div>
            <h2>{data.headline}</h2>
          </motion.div>

          <div className="roast-grid">
            {data.items.map((item, i) => (
              // Sections can repeat (two "Experience" burns), so the index keeps keys unique
              <motion.div key={`${i}-${item.section}`} className="card roast-card" variants={popIn} whileHover={{ y: -4 }}>
                <h4>{item.section}</h4>
                <p className="quote">“{item.quote}”</p>
                <p className="burn">{item.burn}</p>
                <div className="fix">Fix: {item.fix}</div>
              </motion.div>
            ))}
          </div>

          <motion.div className="row" variants={popIn}>
            <button className="btn dark" onClick={() => navigate('/improve')}>Fix these for me</button>
            <button className="btn" onClick={() => { setResume(null); navigate('/') }}>Upload another</button>
          </motion.div>
        </motion.div>
      )}

      <Roamer shape="fish" />
    </Page>
  )
}
