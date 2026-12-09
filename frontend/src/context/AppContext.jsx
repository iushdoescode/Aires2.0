import { createContext, useCallback, useContext, useEffect, useState } from 'react'

const AppContext = createContext(null)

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
  // { id, name, size } of the uploaded resume
  const [resume, setResume] = useState(() => load('resume', null))
  const [interview, setInterview] = useState(() => load('interview', { role: 'Marketing Associate', minutes: 30, difficulty: 'realistic' }))
  const [lastInterview, setLastInterview] = useState(null)
  const [history, setHistory] = useState(() => load('history', []))

  useEffect(() => save('resume', resume), [resume])
  useEffect(() => save('interview', interview), [interview])
  useEffect(() => save('history', history), [history])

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
