import { createContext, useContext, useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { onSessionChange, refreshSession, usingBackend } from '../api'
import { Loading } from '../components/Layout'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  // status: 'loading' until we know whether the refresh cookie still holds a session
  const [user, setUser] = useState(null)
  const [status, setStatus] = useState(usingBackend() ? 'loading' : 'offline')

  useEffect(() => {
    if (!usingBackend()) return
    const off = onSessionChange((u) => {
      setUser(u)
      setStatus(u ? 'in' : 'out')
    })
    refreshSession().then((u) => setStatus(u ? 'in' : 'out'))
    return off
  }, [])

  return <AuthContext.Provider value={{ user, status }}>{children}</AuthContext.Provider>
}

export const useAuth = () => useContext(AuthContext)

// Pages that need an account. Without a backend (mock mode) there are no accounts, so let everyone in.
export function RequireAuth({ children }) {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'offline' || status === 'in') return children
  if (status === 'loading') return <main className="shell"><Loading text="Checking your session…" /></main>
  return <Navigate to="/login" replace state={{ next: location.pathname + location.search }} />
}
