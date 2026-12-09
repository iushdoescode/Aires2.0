import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Loading, Page, TopBar } from '../components/Layout'
import { useAuth } from '../context/AuthContext'
import {
  authConfig, forgotPassword, googleSignInUrl, refreshSession, resetPassword, signIn, signUp, verifyEmail,
} from '../api'

function AuthCard({ title, subtitle, children }) {
  return (
    <Page>
      <TopBar />
      <motion.div className="card auth-card" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}>
        <h1 className="auth-title">{title}</h1>
        {subtitle && <p className="subtitle auth-subtitle">{subtitle}</p>}
        {children}
      </motion.div>
    </Page>
  )
}

function Field({ label, ...props }) {
  return (
    <label className="auth-field">
      <span>{label}</span>
      <input className="input" {...props} />
    </label>
  )
}

function useNext() {
  const location = useLocation()
  return location.state?.next || '/'
}

function GoogleButton({ next }) {
  const [enabled, setEnabled] = useState(false)
  useEffect(() => {
    authConfig().then((c) => setEnabled(c.google)).catch(() => {})
  }, [])
  if (!enabled) return null
  return (
    <>
      <a className="btn wide google-btn" href={googleSignInUrl(next)}>
        <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
          <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
          <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
          <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2c-2 1.5-4.5 2.4-7.2 2.4-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
          <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
        </svg>
        Continue with Google
      </a>
      <div className="auth-divider"><span>or</span></div>
    </>
  )
}

export function Login() {
  const navigate = useNavigate()
  const next = useNext()
  const [params] = useSearchParams()
  const { status } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(params.get('error') || '')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (status === 'in') navigate(next, { replace: true })
  }, [status, next, navigate])

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await signIn(email, password)
      navigate(next, { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthCard title="welcome back." subtitle={next !== '/' ? 'Sign in to keep going.' : null}>
      <GoogleButton next={next} />
      <form onSubmit={submit} className="auth-form">
        <Field label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <Link to="/forgot-password" className="auth-link small">Forgot password?</Link>
        {error && <p className="error-text">{error}</p>}
        <button className="btn dark wide" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      <p className="auth-foot">New here? <Link to="/signup" state={{ next }} className="auth-link">Create an account</Link></p>
    </AuthCard>
  )
}

export function Signup() {
  const navigate = useNavigate()
  const next = useNext()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await signUp(email, password, name)
      navigate(next, { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthCard title="make an account." subtitle="Save your rewrites, export PDFs and run mock interviews.">
      <GoogleButton next={next} />
      <form onSubmit={submit} className="auth-form">
        <Field label="Name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
        <Field label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field label="Password" type="password" autoComplete="new-password" required minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
        <p className="hint">At least 8 characters. We’ll email you a link to confirm your address.</p>
        {error && <p className="error-text">{error}</p>}
        <button className="btn dark wide" disabled={busy}>{busy ? 'Creating…' : 'Create account'}</button>
      </form>
      <p className="auth-foot">Already have one? <Link to="/login" state={{ next }} className="auth-link">Sign in</Link></p>
    </AuthCard>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await forgotPassword(email)
      setSent(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthCard title="forgot it?" subtitle={sent ? null : 'Enter your email and we’ll send you a reset link.'}>
      {sent ? (
        <p className="auth-notice">If an account exists for <b>{email}</b>, a reset link is on its way. It expires in 1 hour.</p>
      ) : (
        <form onSubmit={submit} className="auth-form">
          <Field label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          {error && <p className="error-text">{error}</p>}
          <button className="btn dark wide" disabled={busy}>{busy ? 'Sending…' : 'Send reset link'}</button>
        </form>
      )}
      <p className="auth-foot"><Link to="/login" className="auth-link">Back to sign in</Link></p>
    </AuthCard>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState(token ? '' : 'This reset link is missing its token. Request a new one.')
  const [busy, setBusy] = useState(false)

  async function submit(e) {
    e.preventDefault()
    if (password !== confirm) return setError('The passwords don’t match.')
    setBusy(true)
    setError('')
    try {
      await resetPassword(token, password)
      setDone(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthCard title="new password." subtitle={done ? null : 'This signs you out on every other device.'}>
      {done ? (
        <>
          <p className="auth-notice">Password changed. Sign in with your new one.</p>
          <Link to="/login" className="btn dark wide">Sign in</Link>
        </>
      ) : (
        <form onSubmit={submit} className="auth-form">
          <Field label="New password" type="password" autoComplete="new-password" required minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
          <Field label="Confirm password" type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          {error && <p className="error-text">{error}</p>}
          <button className="btn dark wide" disabled={busy || !token}>{busy ? 'Saving…' : 'Set password'}</button>
          {!token && <Link to="/forgot-password" className="auth-link">Request a new link</Link>}
        </form>
      )}
    </AuthCard>
  )
}

export function VerifyEmail() {
  const [params] = useSearchParams()
  const [state, setState] = useState('working') // working | done | failed
  const [error, setError] = useState('')
  const started = useRef(false)

  useEffect(() => {
    // The link is single-use, so make sure React's double-run in development only sends it once
    if (started.current) return
    started.current = true
    verifyEmail(params.get('token') || '')
      .then(() => setState('done'))
      .catch((err) => { setError(err.message); setState('failed') })
  }, [params])

  return (
    <AuthCard title={state === 'done' ? 'you’re verified.' : state === 'failed' ? 'link didn’t work.' : 'checking your link…'}>
      {state === 'working' && <Loading text="Verifying your email…" />}
      {state === 'done' && (
        <>
          <p className="auth-notice">Your email is confirmed. Mock interviews are unlocked.</p>
          <Link to="/" className="btn dark wide">Continue</Link>
        </>
      )}
      {state === 'failed' && (
        <>
          <p className="error-text">{error}</p>
          <p className="auth-notice">Sign in and use “Resend email” in the banner to get a fresh link.</p>
          <Link to="/" className="btn wide">Home</Link>
        </>
      )}
    </AuthCard>
  )
}

// Google sends the browser to the API, which sets the session cookie and redirects here
export function AuthCallback() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return
    started.current = true
    const next = params.get('next') || '/'
    refreshSession().then((user) =>
      navigate(user ? (next.startsWith('/') && !next.startsWith('//') ? next : '/') : '/login?error=Google+sign-in+failed.', { replace: true }))
  }, [params, navigate])

  return (
    <Page>
      <Loading text="Signing you in…" />
    </Page>
  )
}
