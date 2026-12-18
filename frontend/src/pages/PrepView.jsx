import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Page, TopBar, popIn, stagger } from '../components/Layout'
import PixelMascot from '../components/PixelMascot'
import { deletePrep, downloadPrepPdf, getPrep, retryPrep, reviewPrep } from '../api'

const LEVELS = ['None yet', 'Mentioned', 'Used', 'Strong']
const TABS = [['skills', 'Skill map'], ['plan', 'Study plan'], ['questions', 'Questions'], ['sources', 'Sources']]
const POLL_MS = 2500

export default function PrepView() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [prep, setPrep] = useState(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState('skills')
  const [downloading, setDownloading] = useState('')
  const [poll, setPoll] = useState(0) // bump to restart polling (after Try again)

  // Poll while the prep is being built. One request at a time; stops when the page closes.
  useEffect(() => {
    let alive = true
    let timer
    const load = async () => {
      try {
        const p = await getPrep(id)
        if (!alive) return
        setPrep(p)
        setError('')
        if (p.status === 'queued' || p.status === 'running') timer = setTimeout(load, POLL_MS)
      } catch (e) {
        if (!alive) return
        setError(e.message)
        if (e.status !== 404) timer = setTimeout(load, POLL_MS * 2) // brief network trouble: keep trying
      }
    }
    load()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [id, poll])

  async function retry() {
    try {
      setPrep(await retryPrep(id))
      setPoll((n) => n + 1)
    } catch (e) {
      setError(e.message)
    }
  }

  async function submitReview(edits) {
    try {
      setPrep(await reviewPrep(id, edits))
      setPoll((n) => n + 1)
    } catch (e) {
      setError(e.message)
    }
  }

  async function remove() {
    try {
      await deletePrep(id)
      navigate('/prep')
    } catch (e) {
      setError(e.message)
    }
  }

  async function download(kind, name) {
    setDownloading(kind)
    try {
      await downloadPrepPdf(id, kind, name)
    } catch (e) {
      setError(e.message)
    } finally {
      setDownloading('')
    }
  }

  if (!prep) {
    return (
      <Page>
        <TopBar />
        {error ? <ErrorCard text={error} /> : <div className="loading"><PixelMascot shape="star" active /><span>Loading…</span></div>}
      </Page>
    )
  }

  const building = prep.status === 'queued' || prep.status === 'running'
  const reviewing = prep.status === 'review'
  const result = prep.status === 'done' ? prep.result : null

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">{prep.role.toLowerCase()}.</h1>
          <p className="subtitle">
            {prep.days} days × {prep.hoursPerDay} h a day
            {result ? ` · from ${result.jobCount} job post${result.jobCount === 1 ? '' : 's'} and your resume` : ''}
          </p>
        </div>
        {result && (
          <div className="row">
            <button className="btn dark" disabled={!!downloading} onClick={() => download('study-plan', `${prep.role} - study plan.pdf`)}>
              {downloading === 'study-plan' ? 'Preparing…' : 'Study plan PDF'}
            </button>
            <button className="btn dark" disabled={!!downloading} onClick={() => download('questions', `${prep.role} - question bank.pdf`)}>
              {downloading === 'questions' ? 'Preparing…' : 'Question bank PDF'}
            </button>
          </div>
        )}
      </div>

      {building && (
        <motion.div className="card prep-progress" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
          <PixelMascot shape="star" active />
          <div style={{ flex: 1 }}>
            <p className="label">{prep.step || 'Starting…'}</p>
            <div className="bar"><motion.div className="bar-fill" animate={{ width: `${Math.max(4, prep.progress)}%` }} transition={{ duration: 0.6 }} /></div>
            <p className="hint">This takes a few minutes on the free AI tier. You can leave and come back; it keeps going.</p>
          </div>
        </motion.div>
      )}

      {prep.status === 'failed' && (
        <div className="card prep-progress">
          <PixelMascot shape="fish" />
          <div style={{ flex: 1 }}>
            <p className="label">Couldn’t build this prep</p>
            <p className="error-text" style={{ textAlign: 'left' }}>{prep.error}</p>
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn dark" onClick={retry}>Try again</button>
              <Link to="/prep" className="btn">Start a new one</Link>
            </div>
          </div>
        </div>
      )}

      {reviewing && prep.result && <Review draft={prep.result} onSubmit={submitReview} onDelete={remove} />}

      {error && prep && <p className="error-text">{error}</p>}

      {result && (
        <>
          <div className="chips prep-tabs" role="tablist">
            {TABS.map(([key, label]) => (
              <button key={key} role="tab" aria-selected={tab === key} className={`btn chip${tab === key ? ' active' : ''}`} onClick={() => setTab(key)}>
                {label}
              </button>
            ))}
          </div>
          {tab === 'skills' && <SkillMap result={result} />}
          {tab === 'plan' && <Plan plan={result.plan} />}
          {tab === 'questions' && <Questions sections={result.questions} />}
          {tab === 'sources' && <Sources result={result} />}
          <p className="foot-note">
            <button className="btn" onClick={remove}>Delete this prep</button>
          </p>
        </>
      )}
    </Page>
  )
}

function ErrorCard({ text }) {
  return (
    <div className="card crash-card">
      <p className="label">{text}</p>
      <Link to="/prep" className="btn dark">Back to prep</Link>
    </div>
  )
}

function SkillMap({ result }) {
  const hours = Object.fromEntries((result.plan?.topics || []).map((t) => [t.name, t.hours]))
  return (
    <motion.div variants={stagger} initial="hidden" animate="show">
      <p className="hint" style={{ marginBottom: 12 }}>
        Ranked by how many posts ask for each skill. Your study time goes mostly to skills that are in demand and thin on your resume.
      </p>
      {result.skills.map((s) => (
        <motion.div key={s.name} className="card skill-row" variants={popIn}>
          <div className="skill-name">
            <b>{s.name}</b>
            {s.aliases?.length > 0 && <span className="muted"> ({s.aliases.join(', ')})</span>}
          </div>
          <div className="skill-demand">
            <div className="bar"><div className="bar-fill" style={{ width: `${Math.round(s.demand * 100)}%` }} /></div>
            <span className="hint" style={{ margin: 0 }}>{s.jobs} of {result.jobCount} posts{s.must ? `, ${s.must} required` : ''}</span>
          </div>
          <div className="skill-level">
            <span className={`level-badge l${s.level}`}>{LEVELS[s.level]}</span>
            {s.note && <span className="hint" style={{ margin: 0 }}>{s.note}</span>}
          </div>
          <span className="skill-hours">{hours[s.name] ? `${hours[s.name]} h` : '-'}</span>
        </motion.div>
      ))}
    </motion.div>
  )
}

// The graph is paused (LangGraph interrupt) until the user confirms the skill map
function Review({ draft, onSubmit, onDelete }) {
  const [removed, setRemoved] = useState(() => new Set())
  const [levels, setLevels] = useState({})
  const [sending, setSending] = useState(false)
  const kept = draft.skills.length - removed.size

  function toggle(name) {
    setRemoved((prev) => {
      const next = new Set(prev)
      if (next.has(name)) next.delete(name)
      else next.add(name)
      return next
    })
  }

  async function send() {
    setSending(true)
    await onSubmit({ remove: [...removed], levels })
    setSending(false)
  }

  return (
    <motion.div variants={stagger} initial="hidden" animate="show">
      <div className="card mint prep-review-head">
        <div>
          <p className="label">Check your skill map</p>
          <p className="hint" style={{ margin: 0 }}>
            These are the skills {draft.jobCount} job post{draft.jobCount === 1 ? '' : 's'} ask for, and how well your resume shows each one.
            Untick anything you don’t want to study, and fix a level if it’s wrong. The plan and questions are written from this list.
          </p>
        </div>
        <button className="btn dark" onClick={send} disabled={sending || kept === 0}>
          {sending ? 'Starting…' : `Build my plan (${kept} skill${kept === 1 ? '' : 's'})`}
        </button>
      </div>
      {draft.skills.map((s) => {
        const off = removed.has(s.name)
        const level = levels[s.name] ?? s.level
        return (
          <motion.div key={s.name} className={`card skill-row review-row${off ? ' off' : ''}`} variants={popIn}>
            <label className="skill-name prep-check">
              <input type="checkbox" checked={!off} onChange={() => toggle(s.name)} aria-label={`Study ${s.name}`} />
              <b>{s.name}</b>
            </label>
            <span className="hint" style={{ margin: 0 }}>{s.jobs} of {draft.jobCount} posts{s.must ? `, ${s.must} required` : ''}</span>
            <div className="skill-level">
              <select className="input level-select" value={level} disabled={off} aria-label={`Your level in ${s.name}`}
                onChange={(e) => setLevels((prev) => ({ ...prev, [s.name]: Number(e.target.value) }))}>
                {LEVELS.map((l, i) => <option key={l} value={i}>{l}</option>)}
              </select>
              {s.note && <span className="hint" style={{ margin: 0 }}>{s.note}</span>}
            </div>
          </motion.div>
        )
      })}
      <p className="foot-note"><button className="btn" onClick={onDelete}>Delete this prep</button></p>
    </motion.div>
  )
}

function Plan({ plan }) {
  return (
    <div className="plan-days">
      {plan.days.map((d) => (
        <details key={d.day} className="card plan-day" open={d.day <= 2}>
          <summary>
            <span className="plan-day-num">Day {d.day}</span>
            <span className="plan-day-focus">{d.focus}</span>
            <span className="hint" style={{ margin: 0 }}>{d.scheduled?.map((s) => `${s.topic} ${s.hours}h`).join(' · ')}</span>
          </summary>
          {d.goals?.length > 0 && (<><p className="field-label">Goals</p><ul className="list">{d.goals.map((g, i) => <li key={i}>{g}</li>)}</ul></>)}
          {d.tasks?.length > 0 && (
            <>
              <p className="field-label">Tasks</p>
              <ul className="list">{d.tasks.map((t, i) => <li key={i}>{t.task} <span className="muted">({t.minutes} min)</span></li>)}</ul>
            </>
          )}
          {d.resources?.length > 0 && (<><p className="field-label">Resources</p><ul className="list">{d.resources.map((r, i) => <li key={i}>{r}</li>)}</ul></>)}
          {d.checkpoint && <p className="fix" style={{ marginTop: 10 }}><b>Checkpoint:</b> {d.checkpoint}</p>}
        </details>
      ))}
    </div>
  )
}

function Questions({ sections }) {
  let n = 0
  return sections.map((sec) => (
    <section key={sec.topic} style={{ marginBottom: 26 }}>
      <h2 className="section-title">{sec.topic}</h2>
      {sec.items.map((q) => {
        n += 1
        return (
          <details key={n} className="card question">
            <summary>
              <span className="q-num">{n}.</span>
              <span className="q-text">{q.question}</span>
              <span className="q-tags">{q.type} · {q.difficulty}</span>
            </summary>
            {q.why && <p className="hint"><b>Why they ask:</b> {q.why}</p>}
            {q.answer?.length > 0 && (<><p className="field-label">A strong answer covers</p><ul className="list">{q.answer.map((a, i) => <li key={i}>{a}</li>)}</ul></>)}
            {q.sources?.map((s, i) => (
              <p key={i} className="resume-quote q-source"><b>{s.source}:</b> “{s.quote}”</p>
            ))}
          </details>
        )
      })}
    </section>
  ))
}

function Sources({ result }) {
  return (
    <div>
      {result.sources.map((s, i) => (
        <div key={i} className="card history-item">
          <div style={{ minWidth: 0 }}>
            <p className="label">{s.label}</p>
            {s.url && <a className="auth-link prep-url" href={s.url} target="_blank" rel="noreferrer noopener">{s.url}</a>}
            {s.error && <p className="error-text" style={{ textAlign: 'left' }}>{s.error}</p>}
          </div>
          <span className={`prep-status ${s.used ? 'done' : 'failed'}`}>{s.used ? 'Used' : 'Skipped'}</span>
        </div>
      ))}
      <p className="hint">
        Retrieval: {result.engine.embeddings === 'local' ? 'local word vectors (add a Voyage key for semantic search)' : `${result.engine.embeddings} embeddings`} ·
        Generation: {result.engine.llm}
        {result.engine.orchestration && ` · Pipeline: ${result.engine.orchestration === 'langgraph' ? 'LangGraph' : result.engine.orchestration}`}
        {result.engine.vectorStore && ` · Vector store: ${result.engine.vectorStore === 'chroma' ? 'Chroma' : result.engine.vectorStore}`}
      </p>
    </div>
  )
}
