import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { Loading, Page, TopBar } from '../components/Layout'
import PixelMascot from '../components/PixelMascot'
import { useApp } from '../context/AppContext'
import { createInterview } from '../api'
import useLiveKitInterview from '../hooks/useLiveKitInterview'

const SpeechRecognition = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)
const BAR_HEIGHTS = [10, 18, 28, 36, 22, 14, 30, 44, 26, 16, 24, 34, 18, 10]
const clock = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`

function Waveform({ active }) {
  return (
    <div className="wave" aria-hidden>
      {BAR_HEIGHTS.map((h, i) => (
        <motion.span
          key={i}
          animate={{ height: active ? [h * 0.3, h, h * 0.5, h * 0.9, h * 0.3] : 6 }}
          transition={active ? { duration: 0.9 + (i % 4) * 0.15, repeat: Infinity, ease: 'easeInOut' } : { duration: 0.3 }}
        />
      ))}
    </div>
  )
}

export default function InterviewLive() {
  const { resume, setResume, interview, setLastInterview } = useApp()
  const navigate = useNavigate()

  const [session, setSession] = useState(null) // { interviewId, questions }
  // 'livekit': the LiveKit agent runs the interview; 'browser': the browser's own speech APIs do
  const [mode, setMode] = useState(null)
  const [notice, setNotice] = useState('')
  const [idx, setIdx] = useState(0)
  const [transcript, setTranscript] = useState([])
  const [elapsed, setElapsed] = useState(0)
  const [paused, setPaused] = useState(false)
  const [muted, setMuted] = useState(false)
  const [captions, setCaptions] = useState(true)
  const [speaking, setSpeaking] = useState(false)
  const [listening, setListening] = useState(false)
  const [draft, setDraft] = useState('')
  const [interim, setInterim] = useState('')
  const [error, setError] = useState('')

  const askedRef = useRef(-1)
  const recRef = useRef(null)
  const sideRef = useRef(null)
  const camRef = useRef(null)
  const finishedRef = useRef(false)
  const stateRef = useRef({})
  stateRef.current = { transcript, elapsed }

  const questions = session?.questions
  const lk = mode === 'livekit'

  const finish = useCallback((finalTranscript) => {
    if (finishedRef.current) return
    finishedRef.current = true
    window.speechSynthesis?.cancel()
    recRef.current?.stop()
    const { transcript: t, elapsed: e } = stateRef.current
    setLastInterview({
      interviewId: session?.interviewId,
      transcript: finalTranscript || t,
      elapsed: e,
      role: interview.role,
      difficulty: interview.difficulty,
      total: questions?.length ?? 0,
    })
    navigate('/interview/scorecard')
  }, [session, questions, interview, navigate, setLastInterview])

  const room = useLiveKitInterview({
    interviewId: session?.interviewId,
    enabled: lk,
    onEvent: (e) => {
      if (e.type === 'question') setIdx(e.index)
      else if (e.type === 'line') setTranscript((t) => [...t, { who: e.who, text: e.text }])
      else if (e.type === 'done') setTimeout(() => finish(), 2500) // let the goodbye finish playing
    },
  })

  // If the room can't be joined, carry on with the browser's own speech instead
  useEffect(() => {
    if (lk && room.status === 'error') {
      setNotice(`Live voice unavailable (${room.error}). Using your browser’s voice instead.`)
      setMode('browser')
    }
  }, [lk, room.status, room.error])

  // Kept in a ref so React's dev double-mount doesn't create two interviews
  const createRef = useRef(null)
  useEffect(() => {
    let cancelled = false
    createRef.current ||= createInterview(resume.id, interview)
    createRef.current
      .then((s) => {
        if (cancelled) return
        setSession(s)
        setMode(s.livekit && !interview.typing ? 'livekit' : 'browser')
      })
      .catch((e) => {
        if (cancelled) return
        if (e.status === 404) setResume(null)
        else setError(e.message)
      })
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resume.id])

  // Timer
  useEffect(() => {
    if (!questions || paused) return
    const id = setInterval(() => setElapsed((e) => e + 1), 1000)
    return () => clearInterval(id)
  }, [questions, paused])

  // Optional self-view
  useEffect(() => {
    if (!interview.camera) return
    let stream
    navigator.mediaDevices?.getUserMedia({ video: true }).then((s) => {
      stream = s
      if (camRef.current) camRef.current.srcObject = s
    }).catch(() => {})
    return () => stream?.getTracks().forEach((t) => t.stop())
  }, [interview.camera])

  const speak = useCallback((text) => {
    const synth = window.speechSynthesis
    if (!synth || muted) return
    synth.cancel()
    const u = new SpeechSynthesisUtterance(text)
    u.voice = synth.getVoices().find((v) => v.lang.startsWith('en')) || null
    u.onstart = () => setSpeaking(true)
    u.onend = u.onerror = () => setSpeaking(false)
    synth.speak(u)
  }, [muted])

  const stopListening = useCallback(() => {
    recRef.current?.stop()
    recRef.current = null
    setListening(false)
    setInterim('')
  }, [])

  // Browser mode: add each question to the transcript once, and read it out
  useEffect(() => {
    if (!questions || mode !== 'browser') return
    if (askedRef.current !== idx) {
      askedRef.current = idx
      setTranscript((t) => [...t, { who: 'Interviewer', text: questions[idx].q }])
    }
    speak(questions[idx].q)
    return () => window.speechSynthesis?.cancel()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [questions, idx, mode])

  useEffect(() => {
    sideRef.current?.scrollTo({ top: sideRef.current.scrollHeight, behavior: 'smooth' })
  }, [transcript, interim])

  // Stop the browser mic when leaving the page
  useEffect(() => () => recRef.current?.stop(), [])

  function startListening() {
    window.speechSynthesis?.cancel()
    const rec = new SpeechRecognition()
    rec.continuous = true
    rec.interimResults = true
    rec.lang = 'en-US'
    rec.onresult = (e) => {
      let live = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r.isFinal) setDraft((d) => `${d} ${r[0].transcript}`.trim())
        else live += r[0].transcript
      }
      setInterim(live)
    }
    rec.onerror = (e) => e.error !== 'no-speech' && e.error !== 'aborted' && setError(`Mic error: ${e.error}`)
    rec.onend = () => { setListening(false); setInterim('') }
    rec.start()
    recRef.current = rec
    setListening(true)
  }

  function sendAnswer() {
    const text = `${draft} ${interim}`.trim()
    if (!text) return
    setDraft('')
    if (lk) {
      room.sendText(text) // the agent echoes it back as a transcript line
      return
    }
    stopListening()
    const next = [...transcript, { who: 'You', text }]
    setTranscript(next)
    if (idx >= questions.length - 1) setTimeout(() => finish(next), 500)
    else setTimeout(() => setIdx((i) => i + 1), 600)
  }

  function togglePause() {
    const pausing = !paused
    if (lk) {
      room.sendControl(pausing ? 'pause' : 'resume')
      room.setMic(!pausing)
    } else if (pausing) {
      window.speechSynthesis?.cancel()
      stopListening()
    }
    setPaused(pausing)
  }

  function toggleMute() {
    const next = !muted
    if (lk) room.setSpeakerMuted(next)
    else if (next) window.speechSynthesis?.cancel()
    setMuted(next)
  }

  function repeatQuestion() {
    setCaptions(true)
    if (lk) room.sendControl('repeat')
    else speak(questions[idx].q)
  }

  if (error && !questions) return <Page><TopBar /><p className="error-text">Couldn’t start the interview: {error}</p></Page>
  if (!questions) return <Page><TopBar /><Loading text="Your interviewer is reading your resume…" /></Page>
  if (lk && room.status !== 'connected') return <Page><TopBar /><Loading text="Connecting you to your interviewer…" /></Page>

  const current = questions[Math.min(idx, questions.length - 1)]
  // In live mode the interviewer rephrases and asks follow-ups, so caption what it actually said
  const lastSaid = lk ? [...transcript].reverse().find((l) => l.who === 'Interviewer')?.text : null
  const caption = lastSaid || current.q
  const isSpeaking = lk ? room.agentState === 'speaking' : speaking
  const isListening = lk ? room.agentState === 'listening' && room.micOn : listening

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">question {Math.min(idx, questions.length - 1) + 1} of {questions.length}</h1>
          <p className="subtitle">
            {interview.role}, {interview.difficulty}, {clock(elapsed)} elapsed {paused && <span className="paused-tag">· paused</span>}
          </p>
        </div>
        <button className="btn salmon" onClick={() => finish()}>End interview</button>
      </div>
      {notice && <p className="hint" style={{ marginTop: -12, marginBottom: 16 }}>{notice}</p>}

      <div className="live-grid">
        <motion.div className="card stage" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} style={{ position: 'relative' }}>
          {interview.camera && (
            <video ref={camRef} className="cam-preview" autoPlay muted playsInline style={{ position: 'absolute', top: 16, right: 16 }} />
          )}
          <PixelMascot shape="fish" active={isSpeaking} />
          <Waveform active={!paused && (isSpeaking || isListening)} />
          {lk && <p className="hint" style={{ margin: -10 }}>{paused ? 'Paused' : isSpeaking ? 'Interviewer is speaking' : room.agentState === 'thinking' ? 'Thinking…' : room.micOn ? 'Listening, answer out loud' : 'Mic is off'}</p>}

          <AnimatePresence mode="wait">
            <motion.p
              key={`${caption}-${captions}`}
              className="question-text"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
            >
              {captions ? caption : <span className="muted">Captions are off</span>}
            </motion.p>
          </AnimatePresence>

          <div className="row" style={{ justifyContent: 'center' }}>
            <button className={`btn${muted ? ' dark' : ''}`} onClick={toggleMute}>{muted ? 'Unmute' : 'Mute'}</button>
            <button className={`btn${captions ? ' dark' : ''}`} onClick={() => setCaptions((c) => !c)}>Captions</button>
            <button className={`btn${paused ? ' dark' : ''}`} onClick={togglePause}>{paused ? 'Resume' : 'Pause'}</button>
            <button className="btn" onClick={repeatQuestion} disabled={paused}>Repeat question</button>
          </div>

          <div className="answer-box">
            {lk ? (
              <button className={`btn mic-btn${room.micOn ? ' on' : ''}`} onClick={() => room.setMic(!room.micOn)} disabled={paused}>
                {room.micOn ? 'Mic on' : 'Mic off'}
              </button>
            ) : SpeechRecognition && !interview.typing && (
              <button className={`btn mic-btn${listening ? ' on' : ''}`} onClick={listening ? stopListening : startListening} disabled={paused}>
                {listening ? 'Stop' : 'Speak'}
              </button>
            )}
            <textarea
              className="input"
              placeholder={paused ? 'Paused' : lk ? 'Answer out loud, or type here' : SpeechRecognition ? 'Press Speak and answer out loud, or type here' : 'Type your answer'}
              value={listening && interim ? `${draft} ${interim}`.trim() : draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && (e.preventDefault(), sendAnswer())}
              disabled={paused}
            />
            <button className="btn dark" onClick={sendAnswer} disabled={paused || !(draft || interim).trim()}>
              {lk ? 'Send' : idx === questions.length - 1 ? 'Finish' : 'Next'}
            </button>
          </div>
          {error && <p className="error-text" style={{ margin: 0 }}>{error}</p>}
        </motion.div>

        <motion.div className="card side" ref={sideRef} initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.1 }}>
          <AnimatePresence mode="wait">
            <motion.div key={idx} className="resume-quote" initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }}>
              From your resume: “{current.from}”
            </motion.div>
          </AnimatePresence>
          <h3>Transcript</h3>
          <AnimatePresence initial={false}>
            {transcript.map((l, i) => (
              <motion.div key={i} className="line" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
                <b>{l.who}</b>
                {l.text}
              </motion.div>
            ))}
          </AnimatePresence>
          {listening && interim && (
            <div className="line interim"><b>You</b>{interim}</div>
          )}
        </motion.div>
      </div>
    </Page>
  )
}
