import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { Loading, Page, TopBar, popIn, stagger } from '../components/Layout'
import AnimatedNumber from '../components/AnimatedNumber'
import Roamer from '../components/Roamer'
import { useApp } from '../context/AppContext'
import { useNavigate } from 'react-router-dom'
import { improveResume, saveDecisions, usingBackend } from '../api'

function Rewrite({ item, status, text, onText, onAccept, onSkip }) {
  const [editing, setEditing] = useState(false)
  const hasBlanks = /\[[A-Z]+\]/.test(text)

  return (
    <motion.div
      className={`card rewrite${status === 'skipped' ? ' skipped' : ''}`}
      variants={popIn}
    >
      <p className="label">{item.section}</p>
      <div className="rewrite-body">
        <p className="before">{item.before}</p>
        <div>
          {editing ? (
            <textarea
              className="after"
              autoFocus
              value={text}
              onChange={(e) => onText(e.target.value)}
              onBlur={() => setEditing(false)}
              onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && (e.preventDefault(), setEditing(false))}
            />
          ) : (
            <p className="after" onClick={() => setEditing(true)} title="Click to edit">{text}</p>
          )}
          {hasBlanks && !editing && <p className="hint">Click the text to fill in the [BLANKS] with your real numbers.</p>}
          <div className="buttons">
            <button className={`btn${status === 'skipped' ? ' dark' : ''}`} onClick={onSkip}>
              {status === 'skipped' ? 'Skipped' : 'Skip'}
            </button>
            <button className={`btn ${status === 'accepted' ? 'purple pop' : 'dark'}`} onClick={onAccept}>
              {status === 'accepted' ? 'Accepted' : 'Accept'}
            </button>
          </div>
        </div>
      </div>
    </motion.div>
  )
}

export default function Improve() {
  const { resume, setResume, addHistory } = useApp()
  const navigate = useNavigate()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState({}) // id -> 'accepted' | 'skipped'
  const [texts, setTexts] = useState({})

  useEffect(() => {
    let cancelled = false
    improveResume(resume.id)
      .then((d) => {
        if (cancelled) return
        setData(d)
        // Restore any choices saved on the server from an earlier visit
        const saved = d.decisions || {}
        setStatus(Object.fromEntries(Object.entries(saved).map(([id, v]) => [id, v.status])))
        setTexts(Object.fromEntries(d.items.map((i) => [i.id, saved[i.id]?.text || i.after])))
      })
      .catch((e) => {
        if (cancelled) return
        if (e.status === 404) setResume(null)
        else setError(e.message)
      })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resume.id])

  const toggle = (id, next) => setStatus((s) => ({ ...s, [id]: s[id] === next ? undefined : next }))

  const reviewed = Object.values(status).filter(Boolean).length
  const score = data ? data.baseScore + data.items.reduce((n, i) => n + (status[i.id] === 'accepted' ? i.points : 0), 0) : 0

  const currentDecisions = () => Object.fromEntries(
    Object.entries(status).filter(([, s]) => s).map(([id, s]) => [id, { status: s, text: texts[id] }]),
  )

  // Save choices to the server shortly after they change
  useEffect(() => {
    if (!data?.improvementId) return
    const t = setTimeout(() => saveDecisions(data.improvementId, currentDecisions(), score).catch(() => {}), 600)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, texts, score, data])

  async function openEditor() {
    try {
      await saveDecisions(data.improvementId, currentDecisions(), score)
      navigate('/improve/edit')
    } catch (e) {
      setError(e.message)
    }
  }

  function download() {
    const bySection = {}
    for (const item of data.items) {
      const line = status[item.id] === 'accepted' ? texts[item.id] : item.before
      ;(bySection[item.section] ||= []).push(line)
    }
    const body = Object.entries(bySection)
      .map(([section, lines]) => `${section.toUpperCase()}\n${lines.map((l) => `- ${l}`).join('\n')}`)
      .join('\n\n')
    const blob = new Blob([body + '\n'], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = resume.name.replace(/\.[^.]+$/, '') + '_improved.txt'
    a.click()
    URL.revokeObjectURL(url)
    addHistory({ type: 'Improve', summary: `${Object.values(status).filter((s) => s === 'accepted').length} rewrites accepted, score ${score}` })
  }

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">same you, sharper.</h1>
          <p className="subtitle">{data ? `${reviewed} of ${data.items.length} rewrites reviewed.` : 'Finding lines to tighten…'}</p>
        </div>
        {data && (
          <motion.div className="card score-badge" initial={{ rotate: -6, scale: 0.8, opacity: 0 }} animate={{ rotate: 0, scale: 1, opacity: 1 }} transition={{ type: 'spring' }}>
            <div>Resume score</div>
            <div>
              <span className="old">{data.baseScore}</span>
              <motion.span key={score} className="new" initial={{ scale: 1.25 }} animate={{ scale: 1 }} style={{ display: 'inline-block' }}>
                <AnimatedNumber value={score} />
              </motion.span>
            </div>
          </motion.div>
        )}
      </div>

      {error && <p className="error-text">Couldn’t load rewrites: {error}</p>}
      {!data && !error && <Loading text="Sharpening your bullet points…" shape="star" />}

      {data && (
        <>
          <motion.div variants={stagger} initial="hidden" animate="show">
            {data.items.map((item) => (
              <Rewrite
                key={item.id}
                item={item}
                status={status[item.id]}
                text={texts[item.id]}
                onText={(v) => setTexts((t) => ({ ...t, [item.id]: v }))}
                onAccept={() => toggle(item.id, 'accepted')}
                onSkip={() => toggle(item.id, 'skipped')}
              />
            ))}
          </motion.div>
          {usingBackend() ? (
            <button className="btn dark" onClick={openEditor}>Edit &amp; download PDF</button>
          ) : (
            <button className="btn dark" onClick={download}>Download resume</button>
          )}
        </>
      )}

      <Roamer shape="star" bottom={24} />
    </Page>
  )
}
