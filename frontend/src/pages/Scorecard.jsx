import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Loading, Page, TopBar, popIn, stagger } from '../components/Layout'
import AnimatedNumber from '../components/AnimatedNumber'
import PixelMascot from '../components/PixelMascot'
import { useApp } from '../context/AppContext'
import { scoreInterview } from '../api'

const verdict = (s) => (s >= 80 ? 'hire-ready.' : s >= 65 ? 'nearly there.' : s >= 50 ? 'good bones.' : 'warm-up done.')

export default function Scorecard() {
  const { lastInterview, addHistory } = useApp()
  const navigate = useNavigate()
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const logged = useRef(false)

  useEffect(() => {
    if (!lastInterview) return
    let cancelled = false
    scoreInterview(lastInterview.interviewId, lastInterview.transcript, lastInterview.elapsed)
      .then((r) => {
        if (cancelled) return
        setResult(r)
        if (!logged.current) {
          logged.current = true
          addHistory({ type: 'Interview', summary: `${lastInterview.role}, ${r.answered} of ${lastInterview.total} answered, score ${r.overall}` })
        }
      })
      .catch((e) => !cancelled && setError(e.message))
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastInterview])

  if (!lastInterview) return <Navigate to="/interview" replace />

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">{result ? verdict(result.overall) : 'scoring…'}</h1>
          <p className="subtitle">{lastInterview.role}, {lastInterview.difficulty}, {Math.ceil(lastInterview.elapsed / 60)} min</p>
        </div>
      </div>

      {error && <p className="error-text">Couldn’t score the interview: {error}</p>}
      {!result && !error && <Loading text="Tallying up your answers…" />}

      {result && (
        <motion.div variants={stagger} initial="hidden" animate="show">
          <motion.div className="card yellow score-hero" variants={popIn}>
            <PixelMascot shape="star" />
            <div>
              <div className="big-score"><AnimatedNumber value={result.overall} duration={1.2} /></div>
              <div>overall, {result.answered} of {lastInterview.total} questions answered</div>
            </div>
          </motion.div>

          <motion.div className="card" variants={popIn} style={{ marginBottom: 24 }}>
            {result.metrics.map((m, i) => (
              <div className="metric" key={m.name}>
                <div className="metric-head"><span>{m.name}</span><span>{m.score}</span></div>
                <div className="bar">
                  <motion.div initial={{ width: 0 }} animate={{ width: `${m.score}%` }} transition={{ delay: 0.3 + i * 0.1, duration: 0.8, ease: 'easeOut' }} />
                </div>
              </div>
            ))}
          </motion.div>

          <div className="two-col">
            <motion.div className="card lavender" variants={popIn}>
              <p className="label">What worked</p>
              <ul className="list">{result.strengths.map((s) => <li key={s}>{s}</li>)}</ul>
            </motion.div>
            <motion.div className="card butter" variants={popIn}>
              <p className="label">Try next time</p>
              <ul className="list">{result.improvements.map((s) => <li key={s}>{s}</li>)}</ul>
            </motion.div>
          </div>

          <motion.div className="row" variants={popIn}>
            <button className="btn dark" onClick={() => navigate('/interview')}>Practice again</button>
            <button className="btn" onClick={() => navigate('/')}>Back home</button>
          </motion.div>
        </motion.div>
      )}
    </Page>
  )
}
