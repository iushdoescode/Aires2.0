import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion, useAnimationControls } from 'framer-motion'
import { Page, TopBar } from '../components/Layout'
import { HeroArt } from '../components/Shape'
import { CountUp, GrowIn, Parallax, RevealText, reveal } from '../components/Motion'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { listResumes, uploadResume } from '../api'
import { ACCEPTED_EXT, INTERVIEW_PRICE, MAX_FILE_BYTES } from '../config'

const formatSize = (bytes) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`)

const TOOLS = [
  { tone: 'coral', title: 'Roast it', text: 'Blunt, funny feedback on every section. Each burn comes with a fix.', to: '/roast' },
  { tone: 'yellow', title: 'Improve it', text: 'Line-by-line rewrites you accept or skip, then download the new file.', to: '/improve' },
  { tone: 'blue', title: 'Interview me', text: `A spoken mock interview built from your resume. Paid: ${INTERVIEW_PRICE}`, to: '/interview' },
  { tone: 'purple', title: 'Prep for a job', text: 'A study plan and question bank built from real job posts.', to: '/prep' },
]

const STATS = [
  { tone: 'white', value: 8, range: [60, -20], text: 'questions in a typical mock interview, asked out loud and scored at the end.' },
  { tone: 'purple', value: 12, range: [110, -40], text: 'job posts can feed one prep plan, so the skill map reflects the whole market.' },
  { tone: 'coral', value: 4, range: [160, -60], text: 'scores on every interview: clarity, specific results, structure and confidence.' },
]

// The four tool rows slide in one after another
const list = { hidden: {}, show: { transition: { staggerChildren: 0.09 } } }
const row = { hidden: { opacity: 0, y: 24 }, show: { opacity: 1, y: 0, transition: { duration: 0.6, ease: [0.22, 1, 0.36, 1] } } }

export default function Home() {
  const { resume, setResume } = useApp()
  const { user } = useAuth()
  const [mine, setMine] = useState([])
  const navigate = useNavigate()
  const location = useLocation()
  const inputRef = useRef(null)
  const uploadRef = useRef(null)
  const shake = useAnimationControls()
  const [drag, setDrag] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')
  const [showAll, setShowAll] = useState(false)

  const toUpload = () => uploadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })

  const nudge = (msg) => {
    setError(msg)
    toUpload()
    shake.start({ x: [0, -10, 10, -6, 6, 0], transition: { duration: 0.45, delay: 0.3 } })
  }

  useEffect(() => {
    if (location.state?.needFile) nudge('Upload a resume first.')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function handleFile(file) {
    if (!file) return
    const ext = file.name.split('.').pop().toLowerCase()
    if (!ACCEPTED_EXT.includes(ext)) return nudge('That file type isn’t supported. Use PDF, DOC or DOCX.')
    if (file.size > MAX_FILE_BYTES) return nudge('That file is over 5 MB.')
    setError('')
    setUploading(true)
    try {
      setResume(await uploadResume(file))
    } catch (e) {
      nudge(`Upload failed: ${e.message}`)
    } finally {
      setUploading(false)
    }
  }

  const onDrop = (e) => {
    e.preventDefault()
    setDrag(false)
    handleFile(e.dataTransfer.files?.[0])
  }

  // Signed-in users can pick any of their earlier uploads, on any device
  useEffect(() => {
    if (!user) return setMine([])
    listResumes().then(setMine).catch(() => setMine([]))
  }, [user, resume?.id])

  const go = (to) => (resume ? navigate(to) : nudge('Upload a resume first.'))
  const others = mine.filter((r) => r.id !== resume?.id)
  // Keep the upload card compact: the three most recent, the rest behind a toggle
  const RECENT = 3
  const shown = showAll ? others : others.slice(0, RECENT)

  return (
    <Page>
      <TopBar center />

      <section className="hero">
        <RevealText as="h1" onView={false} delay={0.1} lines={[['Let', 'AI', { text: 'fix', squiggle: true }], ['your', 'resume.']]} />
        <motion.p className="hero-sub" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.55, duration: 0.6 }}>
          One resume. Four ways to get hired.
        </motion.p>
        <motion.button className="btn arrow" onClick={toUpload} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.7, duration: 0.5 }}>
          {resume ? 'Your resume is ready' : 'Upload your resume'}
        </motion.button>
      </section>

      <GrowIn className="band">
        <div className="card band-card" ref={uploadRef}>
          <h2 className="h3">Start with your resume.</h2>
          <p className="muted band-copy">Drop it in once. Every tool below works from the same file.</p>
          <motion.div animate={shake}>
            <div
              className={`dropzone${drag ? ' drag' : ''}`}
              onClick={() => inputRef.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
              onDragLeave={() => setDrag(false)}
              onDrop={onDrop}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && inputRef.current?.click()}
            >
              {uploading ? (
                <motion.span animate={{ opacity: [0.4, 1, 0.4] }} transition={{ duration: 1.2, repeat: Infinity }}>Uploading…</motion.span>
              ) : resume ? (
                <>
                  <span className="file-name">{resume.name}</span>
                  <span className="muted">{formatSize(resume.size)}, ready</span>
                  <div className="row" style={{ justifyContent: 'center' }}>
                    <button className="btn" onClick={(e) => { e.stopPropagation(); inputRef.current?.click() }}>Replace</button>
                    <button className="btn" onClick={(e) => { e.stopPropagation(); setResume(null) }}>Remove</button>
                  </div>
                </>
              ) : (
                <>
                  <span>Drop your resume here or</span>
                  <button className="btn dark" onClick={(e) => { e.stopPropagation(); inputRef.current?.click() }}>Browse files</button>
                </>
              )}
              <input
                ref={inputRef}
                type="file"
                accept=".pdf,.doc,.docx"
                hidden
                onChange={(e) => { handleFile(e.target.files?.[0]); e.target.value = '' }}
              />
            </div>
            {error && <p className="error-text">{error}</p>}
          </motion.div>

          {others.length > 0 && (
            <div className="my-resumes">
              <span className="label">{resume ? 'Or switch to' : 'Your resumes'}</span>
              <div className="chips">
                {shown.map((r) => (
                  <button key={r.id} className="btn chip" title={`Uploaded ${new Date(r.createdAt).toLocaleDateString()}`}
                    onClick={() => { setError(''); setResume({ id: r.id, name: r.name, size: r.size }) }}>
                    {r.name}
                  </button>
                ))}
                {others.length > RECENT && (
                  <button className="btn chip more" onClick={() => setShowAll((v) => !v)}>
                    {showAll ? 'Show fewer' : `+${others.length - RECENT} more`}
                  </button>
                )}
              </div>
            </div>
          )}
          <p className="hint">PDF, DOC or DOCX, up to 5 MB</p>
        </div>
        <Parallax className="band-art" from={40} to={-40}><HeroArt /></Parallax>
      </GrowIn>

      <section className="block">
        <div className="block-head">
          <RevealText className="h2" lines={[['Four', 'tools.'], ['One', 'goal.']]} />
          <motion.p className="block-copy" {...reveal}>Each one reads the resume you uploaded, so you can go from feedback to rewrite to rehearsal without starting over.</motion.p>
        </div>
        <motion.div className="card tool-list" variants={list} initial="hidden" whileInView="show" viewport={{ once: true, margin: '-60px' }}>
          {TOOLS.map((t) => (
            <motion.button key={t.to} className="tool-row" variants={row} onClick={() => go(t.to)}>
              <span className={`tool-dot ${t.tone}`} />
              <span className="tool-title">{t.title}</span>
              <span className="tool-text">{t.text}</span>
              <span className="tool-go" aria-hidden />
            </motion.button>
          ))}
        </motion.div>
      </section>

      <section className="block numbers">
        <div className="numbers-copy">
          <RevealText className="h2" lines={[['A', 'few', 'numbers'], ['behind', 'the'], [{ text: 'feedback', squiggle: true }]]} />
          <motion.p className="block-copy small" {...reveal}>Everything AIRES says comes from your own resume and the jobs you’re after, not a generic checklist.</motion.p>
        </div>
        <div className="stat-grid">
          {STATS.map((s, i) => (
            <Parallax key={s.value} className={`stat ${s.tone}`} from={s.range[0]} to={s.range[1]}>
              <motion.div className="stat-inner" {...reveal} transition={{ ...reveal.transition, delay: i * 0.12 }}>
                <span className="stat-value"><CountUp value={s.value} /></span>
                <p>{s.text}</p>
              </motion.div>
            </Parallax>
          ))}
        </div>
      </section>

      <GrowIn className="cta-band">
        <RevealText className="h2" lines={[['Ready', 'when', 'you', 'are.']]} />
        <p className="block-copy">Upload a resume and start with whichever tool you need.</p>
        <button className="btn dark arrow" onClick={toUpload}>{resume ? 'Pick a tool' : 'Upload your resume'}</button>
      </GrowIn>
    </Page>
  )
}
