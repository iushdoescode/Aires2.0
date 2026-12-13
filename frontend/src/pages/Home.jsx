import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { motion, useAnimationControls } from 'framer-motion'
import { Page, TopBar, popIn, stagger } from '../components/Layout'
import PixelMascot from '../components/PixelMascot'
import { useApp } from '../context/AppContext'
import { useAuth } from '../context/AuthContext'
import { listResumes, uploadResume } from '../api'
import { ACCEPTED_EXT, INTERVIEW_PRICE, MAX_FILE_BYTES } from '../config'

const formatSize = (bytes) => (bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`)

const ACTIONS = [
  { tone: 'salmon', title: 'Roast it', text: 'Blunt, funny feedback. Every burn has a fix.', cta: 'Roast my resume', to: '/roast' },
  { tone: 'butter', title: 'Improve it', text: 'Line-by-line rewrites you accept or skip.', cta: 'Improve my resume', to: '/improve' },
  { tone: 'lavender', title: 'Interview me', text: `A spoken mock interview. Paid: ${INTERVIEW_PRICE}`, cta: 'Set up interview', to: '/interview' },
  { tone: 'mint', title: 'Prep for a job', text: 'Study plan and question bank from real job posts.', cta: 'Start prepping', to: '/prep' },
]

export default function Home() {
  const { resume, setResume } = useApp()
  const { user } = useAuth()
  const [mine, setMine] = useState([])
  const navigate = useNavigate()
  const location = useLocation()
  const inputRef = useRef(null)
  const shake = useAnimationControls()
  const [drag, setDrag] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')

  const nudge = (msg) => {
    setError(msg)
    shake.start({ x: [0, -10, 10, -6, 6, 0], transition: { duration: 0.45 } })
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

  return (
    <Page>
      <TopBar center />

      <section className="hero">
        <motion.div className="hero-left" initial={{ x: -60, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ delay: 0.15, type: 'spring' }}>
          <PixelMascot shape="fish" />
        </motion.div>
        <motion.h1 initial={{ opacity: 0, scale: 0.94 }} animate={{ opacity: 1, scale: 1 }} transition={{ type: 'spring', stiffness: 200, damping: 18 }}>
          Let AI
          <br />
          Fix your resume.
        </motion.h1>
        <motion.div className="hero-right" initial={{ x: 60, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ delay: 0.25, type: 'spring' }}>
          <PixelMascot shape="star" />
        </motion.div>
      </section>

      <motion.div className="card" style={{ padding: 16 }} initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}>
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
                <span>{formatSize(resume.size)}, ready</span>
                <div className="row" style={{ justifyContent: 'center' }}>
                  <button className="btn" onClick={(e) => { e.stopPropagation(); inputRef.current?.click() }}>Replace file</button>
                  <button className="btn" onClick={(e) => { e.stopPropagation(); setResume(null) }}>Remove</button>
                </div>
              </>
            ) : (
              <>
                <span><b>Drop your resume here</b> or</span>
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

        {mine.filter((r) => r.id !== resume?.id).length > 0 && (
          <div className="my-resumes">
            <span className="label">Your resumes</span>
            <div className="chips">
              {mine.filter((r) => r.id !== resume?.id).map((r) => (
                <button key={r.id} className="btn chip" title={`Uploaded ${new Date(r.createdAt).toLocaleDateString()}`}
                  onClick={() => { setError(''); setResume({ id: r.id, name: r.name, size: r.size }) }}>
                  {r.name}
                </button>
              ))}
            </div>
          </div>
        )}

        <motion.div className="actions-grid four" variants={stagger} initial="hidden" animate="show">
          {ACTIONS.map((a) => (
            <motion.div key={a.to} className={`card action-card ${a.tone}`} variants={popIn} whileHover={{ y: -4, rotate: -0.5 }}>
              <h3>{a.title}</h3>
              <p>{a.text}</p>
              <button className="btn dark" onClick={() => go(a.to)}>{a.cta}</button>
            </motion.div>
          ))}
        </motion.div>
      </motion.div>

      <p className="foot-note">PDF, DOC or DOCX, up to 5 MB</p>
    </Page>
  )
}
