import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Page, TopBar, popIn, stagger } from '../components/Layout'
import PixelMascot from '../components/PixelMascot'
import { useApp } from '../context/AppContext'

const DURATIONS = [15, 30, 45]
const DIFFICULTIES = ['friendly', 'realistic', 'tough']
const questionCount = (m) => (m <= 15 ? 5 : m <= 30 ? 8 : 12)
const cap = (s) => s[0].toUpperCase() + s.slice(1)

function playTestSound() {
  const ctx = new (window.AudioContext || window.webkitAudioContext)()
  ;[523.25, 659.25, 783.99].forEach((freq, i) => {
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.frequency.value = freq
    osc.type = 'triangle'
    const t = ctx.currentTime + i * 0.18
    gain.gain.setValueAtTime(0.0001, t)
    gain.gain.exponentialRampToValueAtTime(0.25, t + 0.02)
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.3)
    osc.connect(gain).connect(ctx.destination)
    osc.start(t)
    osc.stop(t + 0.32)
  })
  setTimeout(() => ctx.close(), 1200)
}

function Ok({ children }) {
  return (
    <motion.span className="status" initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}>
      <span className="dot-ok" /> {children}
    </motion.span>
  )
}

export default function InterviewSetup() {
  const { resume, interview, setInterview } = useApp()
  const navigate = useNavigate()
  const [mic, setMic] = useState('idle') // idle | granted | denied
  const [soundPlayed, setSoundPlayed] = useState(false)
  const [camStream, setCamStream] = useState(null)
  const [camError, setCamError] = useState('')
  const [error, setError] = useState('')
  const videoRef = useRef(null)
  const camRef = useRef(null)

  const update = (patch) => setInterview((i) => ({ ...i, ...patch }))

  useEffect(() => {
    navigator.permissions?.query({ name: 'microphone' }).then((p) => p.state === 'granted' && setMic('granted')).catch(() => {})
    return () => camRef.current?.getTracks().forEach((t) => t.stop())
  }, [])

  useEffect(() => {
    if (videoRef.current) videoRef.current.srcObject = camStream
  }, [camStream])

  async function allowMic() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach((t) => t.stop())
      setMic('granted')
      setError('')
      return true
    } catch {
      setMic('denied')
      return false
    }
  }

  async function toggleCamera() {
    if (camStream) {
      camStream.getTracks().forEach((t) => t.stop())
      camRef.current = null
      setCamStream(null)
      update({ camera: false })
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true })
      camRef.current = stream
      setCamStream(stream)
      setCamError('')
      update({ camera: true })
    } catch {
      setCamError('Camera blocked or not found.')
    }
  }

  async function start(typing = false) {
    if (!interview.role.trim()) return setError('Add the role you’re interviewing for.')
    if (!typing && mic !== 'granted' && !(await allowMic())) {
      return setError('Microphone is blocked. Allow it in your browser, or type your answers instead.')
    }
    update({ typing })
    navigate('/interview/live')
  }

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">quick check first.</h1>
          <p className="subtitle">Questions come from {resume.name}.</p>
        </div>
      </div>

      <div className="setup-grid">
        <motion.div variants={stagger} initial="hidden" animate="show">
          <div className="check-list">
            <motion.div className="card check" variants={popIn}>
              <div>
                <p className="label">Microphone</p>
                <p>{mic === 'denied' ? 'Blocked. Check your browser’s site settings.' : 'Required to hear your answers'}</p>
              </div>
              {mic === 'granted' ? <Ok>Allowed</Ok> : <button className="btn" onClick={allowMic}>Allow microphone</button>}
            </motion.div>

            <motion.div className="card check" variants={popIn}>
              <div>
                <p className="label">Sound</p>
                <p>Check your volume</p>
              </div>
              <div className="row">
                {soundPlayed && <Ok>Played</Ok>}
                <button className="btn" onClick={() => { playTestSound(); setSoundPlayed(true) }}>Play test sound</button>
              </div>
            </motion.div>

            <motion.div className="card check" variants={popIn}>
              <div>
                <p className="label">Camera</p>
                <p>{camError || 'Optional, only you see it'}</p>
              </div>
              <div className="row">
                {camStream && <video ref={videoRef} className="cam-preview" autoPlay muted playsInline />}
                <button className="btn" onClick={toggleCamera}>{camStream ? 'Turn off' : 'Turn on'}</button>
              </div>
            </motion.div>
          </div>

          <motion.div variants={popIn}>
            <p className="field-label">Role</p>
            <input className="input" value={interview.role} onChange={(e) => update({ role: e.target.value })} placeholder="e.g. Marketing Associate" />
          </motion.div>

          <motion.div variants={popIn} className="chips" style={{ marginTop: 14 }}>
            {DURATIONS.map((m) => (
              <button key={m} className={`btn chip${interview.minutes === m ? ' active' : ''}`} onClick={() => update({ minutes: m })}>
                {m} min
              </button>
            ))}
          </motion.div>

          <motion.div variants={popIn} className="chips" style={{ marginTop: 14 }}>
            {DIFFICULTIES.map((d) => (
              <button key={d} className={`btn chip${interview.difficulty === d ? ' active' : ''}`} onClick={() => update({ difficulty: d })}>
                {cap(d)}
              </button>
            ))}
          </motion.div>
        </motion.div>

        <motion.div className="card lavender interviewer-card" initial={{ opacity: 0, x: 30 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.2, type: 'spring' }}>
          <PixelMascot shape="fish" />
          <h3>Your interviewer</h3>
          <p>
            About {questionCount(interview.minutes)} questions. Pause anytime. You get a scorecard at the end.
          </p>
          <button className="btn dark wide" onClick={() => start(false)}>Start interview</button>
          {error && (
            <>
              <p className="error-text" style={{ textAlign: 'left', margin: 0 }}>{error}</p>
              {mic === 'denied' && <button className="btn wide" onClick={() => start(true)}>Type answers instead</button>}
            </>
          )}
        </motion.div>
      </div>
    </Page>
  )
}
