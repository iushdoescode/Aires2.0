import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { Page, TopBar, popIn, stagger } from '../components/Layout'
import PixelMascot from '../components/PixelMascot'
import { useApp } from '../context/AppContext'
import { createPrep, listPreps } from '../api'

const MAX_JOBS = 12
const DAY_PRESETS = [7, 14, 30]
const HOUR_PRESETS = [1, 2, 3, 4]
const STATUS = { queued: 'Starting…', running: 'Building…', review: 'Needs review', done: 'Ready', failed: 'Failed' }

const isUrl = (s) => /^https?:\/\/\S+$/i.test(s.trim())

// Job boards that block automatic reading (kept in step with BLOCKED_SITES in backend/app/jd_fetch.py)
const BLOCKED = [['linkedin.com', 'LinkedIn'], ['indeed.com', 'Indeed'], ['glassdoor.com', 'Glassdoor'], ['glassdoor.co.in', 'Glassdoor'],
  ['naukri.com', 'Naukri'], ['ziprecruiter.com', 'ZipRecruiter'], ['monster.com', 'Monster']]
function blockedSite(url) {
  let host = ''
  try { host = new URL(url.trim()).hostname.toLowerCase() } catch { return null }
  const hit = BLOCKED.find(([d]) => host === d || host.endsWith(`.${d}`) || (d === 'indeed.com' && `.${host}`.includes('.indeed.')))
  return hit ? hit[1] : null
}
const preview = (text) => text.trim().split('\n').find((l) => l.trim())?.slice(0, 90) || 'Job description'

export default function Prep() {
  const { resume } = useApp()
  const navigate = useNavigate()
  const [role, setRole] = useState('')
  const [review, setReview] = useState(true)
  const [jobs, setJobs] = useState([]) // [{ id, kind: 'url' | 'text', value }]
  const [draft, setDraft] = useState('')
  const [days, setDays] = useState(14)
  const [hours, setHours] = useState(2)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [past, setPast] = useState([])

  useEffect(() => {
    listPreps().then(setPast).catch(() => setPast([]))
  }, [])

  function addJob() {
    const value = draft.trim()
    if (!value) return
    if (jobs.length >= MAX_JOBS) return setError(`Use at most ${MAX_JOBS} job posts.`)
    // One link per line can be pasted at once
    const lines = value.split('\n').map((l) => l.trim()).filter(Boolean)
    const site = lines.every(isUrl) && lines.map(blockedSite).find(Boolean)
    if (site) {
      return setError(`${site} blocks automatic reading, so its links can't be used. Open the job on ${site}, click “See more”, select the whole description, copy it and paste the text here.`)
    }
    const added = lines.every(isUrl)
      ? lines.map((u) => ({ id: crypto.randomUUID(), kind: 'url', value: u }))
      : value.length < 200
        ? null
        : [{ id: crypto.randomUUID(), kind: 'text', value }]
    if (!added) return setError('That looks too short for a job description. Paste the full post, or a link to it.')
    setJobs((j) => [...j, ...added].slice(0, MAX_JOBS))
    setDraft('')
    setError('')
  }

  async function start() {
    if (role.trim().length < 2) return setError('Add the role you’re preparing for.')
    if (draft.trim()) return setError('Click “Add” to include the job post you pasted, or clear the box.')
    if (!jobs.length) return setError('Add at least one job description or job link.')
    if (!(days >= 1 && days <= 60)) return setError('Pick a timeframe between 1 and 60 days.')
    if (!(hours >= 0.5 && hours <= 12)) return setError('Pick between 0.5 and 12 hours a day.')
    setBusy(true)
    setError('')
    try {
      const prep = await createPrep({
        resumeId: resume.id,
        role: role.trim(),
        jobTexts: jobs.filter((j) => j.kind === 'text').map((j) => j.value),
        jobUrls: jobs.filter((j) => j.kind === 'url').map((j) => j.value),
        days: Number(days),
        hoursPerDay: Number(hours),
        reviewSkills: review,
      })
      navigate(`/prep/${prep.id}`)
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">prep for the job.</h1>
          <p className="subtitle">Add real job posts. You get a study plan and a question bank built from them and {resume.name}.</p>
        </div>
      </div>

      <div className="setup-grid">
        <motion.div variants={stagger} initial="hidden" animate="show">
          <motion.div variants={popIn}>
            <p className="field-label">Role you’re preparing for</p>
            <input className="input" value={role} maxLength={120} onChange={(e) => setRole(e.target.value)} placeholder="e.g. Backend Engineer" />
          </motion.div>

          <motion.div variants={popIn} style={{ marginTop: 18 }}>
            <p className="field-label">Job posts <span className="muted">({jobs.length} of {MAX_JOBS}, more posts = better skill map)</span></p>
            <textarea
              className="input prep-draft"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={'Paste a full job description, or job links (one per line).\nLinkedIn and Indeed block automatic reading, so paste their text instead.'}
            />
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn dark" onClick={addJob} disabled={!draft.trim()}>Add</button>
              <span className="hint" style={{ margin: 0 }}>Links from company career pages, Greenhouse, Lever and Ashby usually work. For LinkedIn, Indeed or Naukri, paste the text.</span>
            </div>

            <div className="prep-jobs">
              <AnimatePresence initial={false}>
                {jobs.map((j, i) => (
                  <motion.div key={j.id} className="card prep-job" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, height: 0, marginBottom: 0 }}>
                    <span className="prep-job-kind">{j.kind === 'url' ? 'Link' : 'Text'}</span>
                    <span className="prep-job-text">{j.kind === 'url' ? j.value : preview(j.value)}</span>
                    <button className="btn" aria-label={`Remove job post ${i + 1}`} onClick={() => setJobs((list) => list.filter((x) => x.id !== j.id))}>Remove</button>
                  </motion.div>
                ))}
              </AnimatePresence>
            </div>
          </motion.div>

          <motion.div variants={popIn} style={{ marginTop: 18 }}>
            <p className="field-label">Time until the interview</p>
            <div className="chips">
              {DAY_PRESETS.map((d) => (
                <button key={d} className={`btn chip${days === d ? ' active' : ''}`} onClick={() => setDays(d)}>{d} days</button>
              ))}
              <label className="prep-num">
                <input className="input" type="number" min={1} max={60} value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Days" />
                days
              </label>
            </div>
          </motion.div>

          <motion.div variants={popIn} style={{ marginTop: 14 }}>
            <p className="field-label">Study time per day</p>
            <div className="chips">
              {HOUR_PRESETS.map((h) => (
                <button key={h} className={`btn chip${hours === h ? ' active' : ''}`} onClick={() => setHours(h)}>{h} h</button>
              ))}
              <label className="prep-num">
                <input className="input" type="number" min={0.5} max={12} step={0.5} value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Hours per day" />
                hours
              </label>
            </div>
          </motion.div>
        </motion.div>

        <motion.div className="card mint interviewer-card" initial={{ opacity: 0, x: 30 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2, type: 'spring' }}>
          <PixelMascot shape="star" />
          <h3>What you’ll get</h3>
          <ul className="list">
            <li>A skill map: what these employers ask for most, and how your resume covers it</li>
            <li>A {days || '…'}-day study plan, {hours || '…'} h a day, weighted toward your gaps</li>
            <li>A question bank per technology plus your own projects, each citing the job post or resume line behind it</li>
            <li>Both as PDFs</li>
          </ul>
          <label className="prep-check">
            <input type="checkbox" checked={review} onChange={(e) => setReview(e.target.checked)} />
            Let me check the skill map before the plan is written
          </label>
          <button className="btn dark wide" onClick={start} disabled={busy}>{busy ? 'Starting…' : 'Build my prep'}</button>
          {error && <p className="error-text" style={{ textAlign: 'left', margin: 0 }}>{error}</p>}
          <p className="hint" style={{ margin: 0 }}>Takes a few minutes. You can leave the page and come back.</p>
        </motion.div>
      </div>

      {past.length > 0 && (
        <section style={{ marginTop: 34 }}>
          <h2 className="section-title">Your preps</h2>
          {past.map((p) => (
            <Link key={p.id} to={`/prep/${p.id}`} className="card history-item prep-past">
              <div>
                <p className="label">{p.role}</p>
                <p className="muted" style={{ margin: 0 }}>{p.days} days × {p.hoursPerDay} h · {new Date(p.createdAt).toLocaleDateString()}</p>
              </div>
              <span className={`prep-status ${p.status}`}>{STATUS[p.status] || p.status}</span>
            </Link>
          ))}
        </section>
      )}
    </Page>
  )
}
