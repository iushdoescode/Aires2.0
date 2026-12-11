import { Component } from 'react'

// If a page crashes while rendering, show a way out instead of a blank screen.
export default class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('Page crashed:', error, info.componentStack)
  }

  componentDidUpdate(prev) {
    // Navigating to another page clears the error
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <main className="shell">
        <div className="card crash-card">
          <h2>Something broke on this page.</h2>
          <p className="subtitle">Your resume and account are fine.</p>
          <div className="row">
            <button className="btn dark" onClick={() => { window.location.href = '/' }}>Go home</button>
            <button className="btn" onClick={() => window.location.reload()}>Reload</button>
          </div>
        </div>
      </main>
    )
  }
}
