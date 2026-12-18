// Every call the UI makes to the outside world goes through here.
// When VITE_API_URL is set, requests hit the FastAPI backend; otherwise mock data is returned.
import { API_URL, USE_BACKEND } from '../config'
import * as mock from '../data/mock'

const wait = (ms) => new Promise((r) => setTimeout(r, ms))
export const usingBackend = () => USE_BACKEND

// Anonymous per-browser id, used before signing in (and to hand those uploads to the account on sign-in)
export function clientId() {
  try {
    let id = localStorage.getItem('clientId')
    if (!id) {
      id = crypto.randomUUID().replace(/-/g, '')
      localStorage.setItem('clientId', id)
    }
    return id
  } catch {
    return 'anonymous'
  }
}

// ---------- Session ----------
// The access token lives only in memory (never localStorage), so a script injected into the page
// can't read it from storage. The long-lived refresh token is an httpOnly cookie the browser sends
// to /api/auth/refresh by itself.
let accessToken = null
let refreshing = null
const listeners = new Set()

export const onSessionChange = (fn) => (listeners.add(fn), () => listeners.delete(fn))
function setSession(token, user) {
  accessToken = token
  listeners.forEach((fn) => fn(user))
}

// One refresh at a time, however many requests hit an expired token together
export function refreshSession() {
  refreshing ||= fetch(`${API_URL}/api/auth/refresh`, { method: 'POST', credentials: 'include' })
    .then(async (res) => {
      if (!res.ok) {
        setSession(null, null)
        return null
      }
      const body = await res.json()
      setSession(body.accessToken, body.user)
      return body.user
    })
    .catch(() => null) // offline: keep whatever session we have
    .finally(() => { refreshing = null })
  return refreshing
}

async function send(path, { json, headers = {}, ...options } = {}) {
  const make = () => fetch(`${API_URL}${path}`, {
    ...options,
    credentials: 'include',
    headers: {
      'X-Client-Id': clientId(),
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...(json ? { 'Content-Type': 'application/json' } : {}),
      ...headers,
    },
    body: json ? JSON.stringify(json) : options.body,
  })
  let res
  try {
    res = await make()
    // Access tokens last 15 minutes: on 401, get a fresh one and try once more
    if (res.status === 401 && accessToken && !path.startsWith('/api/auth/')) {
      if (await refreshSession()) res = await make()
    }
  } catch {
    throw new Error('Can’t reach the server. Is the backend running?')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    const detail = typeof body.detail === 'string' ? body.detail
      : Array.isArray(body.detail) ? friendlyValidation(body.detail) : `${res.status} ${res.statusText}`
    const err = new Error(detail)
    err.status = res.status
    throw err
  }
  return res
}

// FastAPI validation errors are lists; turn the first into a readable sentence
function friendlyValidation(errors) {
  const e = errors[0] || {}
  const field = e.loc?.[e.loc.length - 1]
  if (field === 'email') return 'Enter a valid email address.'
  if (field === 'password' && e.type === 'string_too_short') return 'Use at least 8 characters for your password.'
  return e.msg || 'Please check the form.'
}

async function request(path, options) {
  return (await send(path, options)).json()
}

// ---------- Auth ----------

export async function authConfig() {
  return request('/api/auth/config')
}

async function startSession(path, json) {
  const body = await request(path, { method: 'POST', json })
  setSession(body.accessToken, body.user)
  return body.user
}

export const signUp = (email, password, name) => startSession('/api/auth/signup', { email, password, name })
export const signIn = (email, password) => startSession('/api/auth/login', { email, password })

export async function signOut() {
  try {
    await request('/api/auth/logout', { method: 'POST' })
  } finally {
    setSession(null, null)
  }
}

export async function verifyEmail(token) {
  const body = await request('/api/auth/verify-email', { method: 'POST', json: { token } })
  if (accessToken) setSession(accessToken, body.user)
  return body.user
}

export const resendVerification = () => request('/api/auth/resend-verification', { method: 'POST' })
export const forgotPassword = (email) => request('/api/auth/forgot-password', { method: 'POST', json: { email } })
export const resetPassword = (token, password) => request('/api/auth/reset-password', { method: 'POST', json: { token, password } })
export const googleSignInUrl = (next) =>
  `${API_URL}/api/auth/google/start?${new URLSearchParams({ next: next || '/', client_id: clientId() })}`

export async function uploadResume(file) {
  if (USE_BACKEND) {
    const body = new FormData()
    body.append('file', file)
    return request('/api/resume', { method: 'POST', body })
  }
  await wait(500)
  return { id: `local-${Date.now()}`, name: file.name, size: file.size }
}

export async function roastResume(resumeId, heat) {
  if (USE_BACKEND) return request(`/api/resume/${resumeId}/roast?heat=${heat}`)
  await wait(900)
  return mock.roasts[heat]
}

// -> { improvementId, baseScore, items, decisions }
export async function improveResume(resumeId) {
  if (USE_BACKEND) return request(`/api/resume/${resumeId}/improve`)
  await wait(900)
  return { improvementId: null, ...mock.rewrites, decisions: {} }
}

export async function saveDecisions(improvementId, decisions, finalScore) {
  if (!USE_BACKEND || !improvementId) return
  return request(`/api/improvements/${improvementId}/decisions`, { method: 'PUT', json: { decisions, finalScore } })
}

// -> { interviewId, questions: [{ q, from }], livekit: boolean }
export async function createInterview(resumeId, { role, minutes, difficulty }) {
  if (USE_BACKEND) return request(`/api/resume/${resumeId}/interview`, { method: 'POST', json: { role, minutes, difficulty } })
  await wait(600)
  const count = minutes <= 15 ? 5 : minutes <= 30 ? 8 : 12
  return { interviewId: null, questions: mock.questionBank.slice(0, count), livekit: false }
}

// -> { url, token, room }
export async function getLivekitToken(interviewId) {
  return request(`/api/interviews/${interviewId}/token`, { method: 'POST' })
}

export async function scoreInterview(interviewId, transcript, elapsed) {
  if (USE_BACKEND && interviewId) return request(`/api/interviews/${interviewId}/score`, { method: 'POST', json: { transcript, elapsed } })
  await wait(1100)
  return mock.scoreLocally(transcript)
}

export async function getHistory() {
  return request('/api/history')
}

export async function clearHistory() {
  return request('/api/history', { method: 'DELETE' })
}

// ---------- Editable improved resume ----------

export async function getDocument(improvementId) {
  return request(`/api/improvements/${improvementId}/document`)
}

export async function saveDocument(improvementId, document) {
  return request(`/api/improvements/${improvementId}/document`, { method: 'PUT', json: { document } })
}

export async function resetDocument(improvementId) {
  return request(`/api/improvements/${improvementId}/document/reset`, { method: 'POST' })
}

async function saveResponse(res, fallbackName) {
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '')?.[1] || fallbackName
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export async function downloadPdf(improvementId, fallbackName) {
  await saveResponse(await send(`/api/improvements/${improvementId}/pdf`), fallbackName)
}

// The uploaded PDF/DOCX itself with the accepted rewrites written in. Returns the original
// lines that couldn't be replaced in place (usually rewrites too long to fit).
export async function downloadOriginal(improvementId, fallbackName) {
  const res = await send(`/api/improvements/${improvementId}/original`)
  let skipped = []
  try { skipped = JSON.parse(decodeURIComponent(res.headers.get('X-Skipped-Lines') || '[]')) } catch { /* header missing */ }
  const applied = Number(res.headers.get('X-Applied-Count') || 0)
  await saveResponse(res, fallbackName)
  return { applied, skipped }
}

export async function listResumes() {
  return request('/api/resumes')
}

// ---------- Interview prep ----------

function needBackend() {
  if (!USE_BACKEND) throw new Error('Interview prep needs the backend. Start it and set VITE_API_URL.')
}

// -> { id, status, step, progress, estimateMinutes }
export async function createPrep({ resumeId, role, jobTexts, jobUrls, days, hoursPerDay, reviewSkills }) {
  needBackend()
  return request('/api/prep', { method: 'POST', json: { resumeId, role, jobTexts, jobUrls, days, hoursPerDay, reviewSkills } })
}

export async function listPreps() {
  needBackend()
  return request('/api/prep')
}

// -> { id, role, status, step, progress, error, result }
export async function getPrep(id) {
  needBackend()
  return request(`/api/prep/${id}`)
}

export const retryPrep = (id) => request(`/api/prep/${id}/retry`, { method: 'POST' })
// Resume a prep paused for review: skills to drop and corrected levels (0-3)
export const reviewPrep = (id, { remove, levels }) => request(`/api/prep/${id}/review`, { method: 'POST', json: { remove, levels } })
export const deletePrep = (id) => request(`/api/prep/${id}`, { method: 'DELETE' })

// kind: 'study-plan' | 'questions'
export async function downloadPrepPdf(id, kind, fallbackName) {
  await saveResponse(await send(`/api/prep/${id}/${kind}.pdf`), fallbackName)
}
