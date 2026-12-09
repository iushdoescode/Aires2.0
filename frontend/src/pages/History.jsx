import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { Loading, Page, TopBar } from '../components/Layout'
import PixelMascot from '../components/PixelMascot'
import { useApp } from '../context/AppContext'
import { clearHistory as apiClearHistory, getHistory, usingBackend } from '../api'

const TAG_COLOR = { Roast: 'var(--salmon)', Improve: 'var(--butter)', Interview: 'var(--lavender)' }
const LINK = { Roast: '/roast', Improve: '/improve', Interview: '/interview' }

export default function History() {
  const { history: localHistory, clearHistory: clearLocal, resume } = useApp()
  const [serverHistory, setServerHistory] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!usingBackend()) return
    getHistory().then(setServerHistory).catch((e) => setError(e.message))
  }, [])

  const history = usingBackend() ? serverHistory || [] : localHistory
  const clearHistory = () => {
    clearLocal()
    if (usingBackend()) apiClearHistory().then(() => setServerHistory([])).catch((e) => setError(e.message))
  }

  if (usingBackend() && !serverHistory && !error) return <Page><TopBar /><Loading text="Digging up the paper trail…" shape="star" /></Page>

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">the paper trail.</h1>
          <p className="subtitle">Everything you’ve run on your account.</p>
        </div>
        {history.length > 0 && <button className="btn" onClick={clearHistory}>Clear history</button>}
      </div>
      {error && <p className="error-text">Couldn’t load history: {error}</p>}

      {history.length === 0 ? (
        <motion.div className="card empty-state" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
          <PixelMascot shape="star" />
          <p className="label">Nothing here yet.</p>
          <Link to="/" className="btn dark">Upload a resume</Link>
        </motion.div>
      ) : (
        <AnimatePresence initial={false}>
          {history.map((h, i) => (
            <motion.div
              key={h.id}
              className="card history-item"
              initial={{ opacity: 0, x: -20 }}
              animate={{ opacity: 1, x: 0, transition: { delay: Math.min(i, 10) * 0.04 } }}
              exit={{ opacity: 0, x: 20 }}
            >
              <div>
                <span className="tag" style={{ background: TAG_COLOR[h.type] }}>{h.type}</span>
                <span>{h.summary}</span>
                <div className="muted" style={{ fontSize: 14, marginTop: 6 }}>
                  {h.resume} · {new Date(h.at).toLocaleString()}
                </div>
              </div>
              {resume && <Link className="btn" to={LINK[h.type]}>Run again</Link>}
            </motion.div>
          ))}
        </AnimatePresence>
      )}
    </Page>
  )
}
