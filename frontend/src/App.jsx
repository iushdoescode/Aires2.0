import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import ErrorBoundary from './components/ErrorBoundary'
import { useApp } from './context/AppContext'
import Home from './pages/Home'
import Roast from './pages/Roast'
import Improve from './pages/Improve'
import InterviewSetup from './pages/InterviewSetup'
import InterviewLive from './pages/InterviewLive'
import Scorecard from './pages/Scorecard'
import History from './pages/History'
import ResumeEditor from './pages/ResumeEditor'
import Prep from './pages/Prep'
import PrepView from './pages/PrepView'
import { AuthCallback, ForgotPassword, Login, ResetPassword, Signup, VerifyEmail } from './pages/Auth'
import { RequireAuth } from './context/AuthContext'

function RequireResume({ children }) {
  const { resume } = useApp()
  return resume ? children : <Navigate to="/" replace state={{ needFile: true }} />
}

export default function App() {
  const location = useLocation()
  return (
    // Each page fades in on its own (see Page). No exit wait: with AnimatePresence mode="wait" a
    // fade-out that never reported finishing left the old page invisible and the new one unmounted.
    <ErrorBoundary resetKey={location.pathname}>
      <Routes location={location} key={location.pathname}>
        <Route path="/" element={<Home />} />
        <Route path="/roast" element={<RequireResume><Roast /></RequireResume>} />
        <Route path="/improve" element={<RequireAuth><RequireResume><Improve /></RequireResume></RequireAuth>} />
        <Route path="/improve/edit" element={<RequireAuth><RequireResume><ResumeEditor /></RequireResume></RequireAuth>} />
        <Route path="/interview" element={<RequireAuth><RequireResume><InterviewSetup /></RequireResume></RequireAuth>} />
        <Route path="/interview/live" element={<RequireAuth><RequireResume><InterviewLive /></RequireResume></RequireAuth>} />
        <Route path="/interview/scorecard" element={<RequireAuth><RequireResume><Scorecard /></RequireResume></RequireAuth>} />
        <Route path="/prep" element={<RequireAuth><RequireResume><Prep /></RequireResume></RequireAuth>} />
        <Route path="/prep/:id" element={<RequireAuth><PrepView /></RequireAuth>} />
        <Route path="/history" element={<RequireAuth><History /></RequireAuth>} />
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/verify-email" element={<VerifyEmail />} />
        <Route path="/auth/callback" element={<AuthCallback />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </ErrorBoundary>
  )
}
