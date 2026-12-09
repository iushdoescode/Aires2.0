import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { useAuth } from './AuthContext'

const AppContext = createContext(null)
const DEFAULT_INTERVIEW = { role: 'Marketing Associate', minutes: 30, difficulty: 'realistic' }

function load(key, fallback) {
  try {
    const raw = localStorage.getItem(key)
    return raw ? JSON.parse(raw) : fallback
  } catch {
    return fallback
  }
}

function save(key, value) {
  try {
    if (value == null) localStorage.removeItem(key)
    else localStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* storage unavailable, keep in memory only */
  }
}

export function AppProvider({ children }) {
  const { user, status } = useAuth()
  // Who the saved browser state belongs to: a user id, or 'anon' for a visitor
  const owner = user ? user.id : 'anon'

  // { id, name, size, owner } of the resume being worked on
  const [resume, setResumeRaw] = useState(() => load('resume', null))
  const [interview, setInterview] = useState(() => load('interview', DEFAULT_INTERVIEW))
  const [lastInterview, setLastInterview] = useState(null)
  const [history, setHistory] = useState(() => load('history', []))
  const [stateOwner, setStateOwner] = useState(() => load('stateOwner', null))

  useEffect(() => save('resume', resume), [resume])
  useEffect(() => save('interview', interview), [interview])
  useEffect(() => save('history', history), [history])
  useEffect(() => save('stateOwner', stateOwner), [stateOwner])

  // When the account changes, drop the previous account's state so nothing carries over.
  // Visitor -> signed in keeps it: the server moves that browser's uploads to the account.
  useEffect(() => {
    if (status === 'loading') return
    if (stateOwner === owner) return
    const visitorSignedIn = (stateOwner === 'anon' || stateOwner === null) && owner !== 'anon'
    if (!visitorSignedIn) {
      setResumeRaw(null)
      setLastInterview(null)
      setHistory([])
      setInterview(DEFAULT_INTERVIEW)
    }
    setStateOwner(owner)
  }, [owner, status, stateOwner])

  const setResume = useCallback((r) => setResumeRaw(r ? { ...r, owner } : null), [owner])

  const addHistory = useCallback((entry) => {
    setHistory((h) => [{ id: crypto.randomUUID(), at: Date.now(), resume: resume?.name, ...entry }, ...h].slice(0, 50))
  }, [resume])

  const value = {
    resume, setResume,
    interview, setInterview,
    lastInterview, setLastInterview,
    history, addHistory, clearHistory: () => setHistory([]),
  }
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}

export const useApp = () => useContext(AppContext)
