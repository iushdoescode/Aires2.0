import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { useAuth } from '../context/AuthContext'
import { useApp } from '../context/AppContext'
import { resendVerification, signOut } from '../api'
import { BRAND } from '../config'
import PixelMascot from './PixelMascot'

export function Page({ children }) {
  return (
    <motion.main
      className="shell"
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -10 }}
      transition={{ duration: 0.28, ease: 'easeOut' }}
    >
      {children}
    </motion.main>
  )
}

export function TopBar({ center = false }) {
  const navigate = useNavigate()
  const location = useLocation()
  // 'default' means this page was opened directly, so there is nothing to go back to
  const back = () => (location.key === 'default' ? navigate('/') : navigate(-1))

  return (
    <>
    <header className={`topbar${center ? ' center' : ''}`}>
      {!center && (
        <div className="row">
          <button className="btn icon-btn" onClick={back} aria-label="Go back">
            ← Back
          </button>
          <Link to="/" className="brand">
            {BRAND}
          </Link>
        </div>
      )}
      <div className="row">
        {!center && (
          <Link to="/" className="btn">
            Home
          </Link>
        )}
        <Link to="/history" className="btn">
          History
        </Link>
        <AccountButton />
      </div>
    </header>
    <VerifyBanner />
    </>
  )
}

function AccountButton() {
  const { user, status } = useAuth()
  const { setResume, clearHistory } = useApp()
  const navigate = useNavigate()
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    if (!open) return
    const close = (e) => !ref.current?.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

  if (status === 'offline' || status === 'loading') return null
  if (!user) {
    const onAuthPage = ['/login', '/signup'].includes(location.pathname)
    return onAuthPage ? null : (
      <Link to="/login" state={{ next: location.pathname }} className="btn dark">Sign in</Link>
    )
  }

  async function logout() {
    setOpen(false)
    await signOut().catch(() => {})
    // The resume belongs to the account now, so this browser can't open it signed out
    setResume(null)
    clearHistory()
    navigate('/')
  }

  const initial = (user.name || user.email)[0].toUpperCase()
  return (
    <div className="account" ref={ref}>
      <button className="btn account-btn" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open} aria-label="Account">
        <span className="avatar">{initial}</span>
      </button>
      <AnimatePresence>
        {open && (
          <motion.div className="card account-menu" role="menu" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}>
            <p className="account-name">{user.name || 'Signed in'}</p>
            <p className="account-email">{user.email}</p>
            <button className="btn wide" role="menuitem" onClick={logout}>Sign out</button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

// Reminds signed-in users to confirm their email (needed for interviews)
export function VerifyBanner() {
  const { user } = useAuth()
  const [state, setState] = useState('idle') // idle | sending | sent | failed
  if (!user || user.emailVerified) return null
  const resend = () => {
    setState('sending')
    resendVerification().then(() => setState('sent')).catch(() => setState('failed'))
  }
  return (
    <div className="verify-banner">
      <span>Confirm your email to unlock mock interviews. We sent a link to <b>{user.email}</b>.</span>
      <button className="btn" onClick={resend} disabled={state === 'sending' || state === 'sent'}>
        {state === 'sent' ? 'Sent' : state === 'sending' ? 'Sending…' : state === 'failed' ? 'Try again' : 'Resend email'}
      </button>
    </div>
  )
}

// Container whose children pop in one after another.
export const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08 } },
}
export const popIn = {
  hidden: { opacity: 0, y: 18, scale: 0.98 },
  show: { opacity: 1, y: 0, scale: 1, transition: { type: 'spring', stiffness: 260, damping: 22 } },
}

export function Loading({ text = 'Reading your resume…', shape = 'fish' }) {
  return (
    <div className="loading">
      <PixelMascot shape={shape} active />
      <motion.span animate={{ opacity: [0.4, 1, 0.4] }} transition={{ duration: 1.4, repeat: Infinity }}>
        {text}
      </motion.span>
    </div>
  )
}
