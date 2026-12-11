import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { Link } from 'react-router-dom'
import { Loading, Page, TopBar } from '../components/Layout'
import { useApp } from '../context/AppContext'
import { downloadOriginal, downloadPdf, getDocument, improveResume, resetDocument, saveDocument, usingBackend } from '../api'

// A textarea that looks like plain text and grows with its content
function Field({ value, onChange, className = '', placeholder, highlight }) {
  const ref = useRef(null)
  const fit = () => {
    const el = ref.current
    if (!el) return
    el.style.height = '0px'
    el.style.height = `${el.scrollHeight}px`
  }
  useLayoutEffect(fit, [value])
  // Re-measure when the width changes, since text wraps differently
  useEffect(() => {
    let width = 0
    const observer = new ResizeObserver(([entry]) => {
      if (Math.abs(entry.contentRect.width - width) < 1) return
      width = entry.contentRect.width
      fit()
    })
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return (
    <textarea
      ref={ref}
      rows={1}
      spellCheck
      className={`doc-field ${className}${highlight ? ' rewritten' : ''}`}
      value={value || ''}
      placeholder={placeholder}
      title={highlight ? 'From an accepted rewrite' : undefined}
      onChange={(e) => onChange(e.target.value)}
    />
  )
}

const hasBlanks = (text) => /\[[A-Z][A-Z0-9 _%-]*\]/.test(text || '')

export default function ResumeEditor() {
  const { resume, setResume, addHistory } = useApp()
  const [improvementId, setImprovementId] = useState(null)
  const [doc, setDoc] = useState(null)
  const [unmatched, setUnmatched] = useState([])
  const [error, setError] = useState('')
  const [saveState, setSaveState] = useState('saved') // saved | saving | unsaved | failed
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState(null) // result of the original-layout download
  const dirty = useRef(false)
  const [attempt, setAttempt] = useState(0) // bump to load again after a failure
  const [slow, setSlow] = useState(false)

  useEffect(() => {
    if (!usingBackend()) {
      setError('Editing and PDF download need the backend. Start it and set VITE_API_URL.')
      return
    }
    let cancelled = false
    setError('')
    setSlow(false)
    // The first visit has the AI lay out the resume, which can take a while; never spin forever
    const slowTimer = setTimeout(() => !cancelled && setSlow(true), 8000)
    const giveUp = new Promise((_, reject) => setTimeout(() => reject(new Error('Laying out your resume is taking too long.')), 130000))
    Promise.race([
      improveResume(resume.id).then((d) => getDocument(d.improvementId).then((r) => ({ id: d.improvementId, ...r }))),
      giveUp,
    ])
      .then(({ id, document, unmatched }) => {
        if (cancelled) return
        setImprovementId(id)
        setDoc(document)
        setUnmatched(unmatched)
      })
      .catch((e) => {
        if (cancelled) return
        if (e.status === 404) setResume(null)
        else setError(e.message)
      })
      .finally(() => clearTimeout(slowTimer))
    return () => { cancelled = true; clearTimeout(slowTimer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resume.id, attempt])

  // Autosave shortly after each edit
  useEffect(() => {
    if (!doc || !dirty.current) return
    setSaveState('unsaved')
    const t = setTimeout(() => {
      setSaveState('saving')
      saveDocument(improvementId, doc)
        .then(() => { dirty.current = false; setSaveState('saved') })
        .catch(() => setSaveState('failed'))
    }, 700)
    return () => clearTimeout(t)
  }, [doc, improvementId])

  // Apply a change to a copy of the document. When a line from an accepted rewrite changes
  // (old -> value), keep tracking it so it stays highlighted and linked to that rewrite.
  function edit(fn, old, value) {
    dirty.current = true
    setDoc((d) => {
      const next = structuredClone(d)
      fn(next)
      if (old !== undefined && next.applied) {
        const hit = Object.values(next.applied).find((a) => a.text === old)
        if (hit) hit.text = value
        next.rewritten = Object.values(next.applied).map((a) => a.text)
      }
      return next
    })
  }
  // onChange handler for a text field that may hold a rewritten line
  const setLine = (old, apply) => (v) => edit((d) => apply(d, v), old, v)

  const rewritten = new Set(doc?.rewritten || [])
  const blanks = doc
    ? [doc.headline, ...doc.sections.flatMap((s) => [s.text, ...(s.entries || []).flatMap((e) => [e.title, e.subtitle, ...e.bullets])])].filter(hasBlanks).length
    : 0

  async function download() {
    setBusy(true)
    try {
      if (dirty.current) {
        await saveDocument(improvementId, doc)
        dirty.current = false
        setSaveState('saved')
      }
      await downloadPdf(improvementId, `${resume.name.replace(/\.[^.]+$/, '')} (improved).pdf`)
      addHistory({ type: 'Improve', summary: 'Downloaded the improved resume PDF' })
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const ext = resume.name.split('.').pop().toLowerCase()
  const canKeepLayout = ext === 'pdf' || ext === 'docx'

  async function downloadInLayout() {
    setBusy(true)
    setError('')
    setNotice(null)
    try {
      if (dirty.current) {
        await saveDocument(improvementId, doc)
        dirty.current = false
        setSaveState('saved')
      }
      const result = await downloadOriginal(improvementId, `${resume.name.replace(/\.[^.]+$/, '')} (improved).${ext}`)
      setNotice(result)
      addHistory({ type: 'Improve', summary: `Downloaded the improved resume in its original layout (${result.applied} rewrites)` })
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  async function reset() {
    if (!window.confirm('Undo all your edits on this page? Accepted rewrites stay in.')) return
    setBusy(true)
    try {
      const r = await resetDocument(improvementId)
      dirty.current = false
      setDoc(r.document)
      setUnmatched(r.unmatched)
      setSaveState('saved')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const saveLabel = { saved: 'All changes saved', saving: 'Saving…', unsaved: 'Unsaved changes', failed: 'Couldn’t save. Retrying on your next edit.' }[saveState]

  return (
    <Page>
      <TopBar />
      <div className="page-head">
        <div>
          <h1 className="title">polish the page.</h1>
          <p className="subtitle">Click any text to edit it. Highlighted lines came from your accepted rewrites.</p>
        </div>
      </div>

      {error && (
        <div className="row">
          <p className="error-text">{error}</p>
          {!doc && usingBackend() && <button className="btn" onClick={() => setAttempt((n) => n + 1)}>Try again</button>}
        </div>
      )}
      {!doc && !error && (
        <Loading text={slow ? 'Still laying out your resume… the first time takes up to a minute.' : 'Laying out your resume…'} shape="star" />
      )}

      {doc && (
        <>
          <div className="editor-bar card">
            <span className={`save-state ${saveState}`}>{saveLabel}</span>
            {blanks > 0 && <span className="blank-note">{blanks === 1 ? '1 line still has' : `${blanks} lines still have`} [BLANKS] to fill in</span>}
            <div className="editor-actions">
              <Link className="btn" to="/improve">Back to rewrites</Link>
              <button className="btn" onClick={reset} disabled={busy}>Undo my edits</button>
              <button className={`btn${canKeepLayout ? '' : ' purple'}`} onClick={download} disabled={busy}
                title="A clean, simple PDF of this page, with all your edits">
                {canKeepLayout ? 'Download simple PDF' : busy ? 'Working…' : 'Download PDF'}
              </button>
              {canKeepLayout && (
                <button className="btn purple" onClick={downloadInLayout} disabled={busy}
                  title="Your own file with the accepted rewrites written in. Your design stays the same.">
                  {busy ? 'Working…' : `Download in original layout (.${ext})`}
                </button>
              )}
            </div>
          </div>

          {canKeepLayout && !notice && (
            <p className="hint">
              <b>Original layout</b> keeps your own design and writes in your accepted rewrites (with your edits to those lines).
              Other changes on this page only go into the simple PDF.
            </p>
          )}
          {notice && (
            <p className={`hint${notice.skipped.length ? ' warn' : ''}`}>
              Wrote {notice.applied} {notice.applied === 1 ? 'rewrite' : 'rewrites'} into your original file.
              {notice.skipped.length > 0 && (
                <> {notice.skipped.length === 1 ? 'This line was' : 'These lines were'} left as {notice.skipped.length === 1 ? 'it was' : 'they were'}, since the rewrite didn’t fit in the space (try shortening it):{' '}
                  {notice.skipped.map((s) => `“${s}”`).join(', ')}</>
              )}
            </p>
          )}

          {unmatched.length > 0 && (
            <p className="hint">
              Couldn’t find where {unmatched.length === 1 ? 'this line goes' : 'these lines go'}, so add the rewrite by hand:{' '}
              {unmatched.map((u) => `“${u}”`).join(', ')}
            </p>
          )}

          <motion.div className="paper" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}>
            <Field className="doc-name" value={doc.name} placeholder="Your name" onChange={(v) => edit((d) => { d.name = v })} />
            <Field className="doc-headline" value={doc.headline} placeholder="Headline (optional)" highlight={rewritten.has(doc.headline)} onChange={setLine(doc.headline, (d, v) => { d.headline = v })} />
            <Field className="doc-contact" value={doc.contact} placeholder="Email | Phone | City | Links" onChange={(v) => edit((d) => { d.contact = v })} />

            {doc.sections.map((section, si) => (
              <section key={si} className="doc-section">
                <div className="doc-section-head">
                  <Field className="doc-section-title" value={section.title} onChange={(v) => edit((d) => { d.sections[si].title = v })} />
                  <button className="doc-x" title="Remove section" onClick={() => edit((d) => { d.sections.splice(si, 1) })}>×</button>
                </div>
                {section.kind === 'text' ? (
                  <Field className="doc-body" value={section.text} highlight={rewritten.has(section.text)} onChange={setLine(section.text, (d, v) => { d.sections[si].text = v })} />
                ) : (
                  <>
                    {section.entries.map((entry, ei) => (
                      <div key={ei} className="doc-entry">
                        <div className="doc-entry-head">
                          <Field className="doc-entry-title" value={entry.title} placeholder="Title" highlight={rewritten.has(entry.title)} onChange={setLine(entry.title, (d, v) => { d.sections[si].entries[ei].title = v })} />
                          <Field className="doc-dates" value={entry.dates} placeholder="Dates" onChange={(v) => edit((d) => { d.sections[si].entries[ei].dates = v })} />
                          <button className="doc-x" title="Remove entry" onClick={() => edit((d) => { d.sections[si].entries.splice(ei, 1) })}>×</button>
                        </div>
                        {(entry.subtitle || entry.title) && (
                          <Field className="doc-sub" value={entry.subtitle} highlight={rewritten.has(entry.subtitle)} placeholder="Company, school or place" onChange={setLine(entry.subtitle, (d, v) => { d.sections[si].entries[ei].subtitle = v })} />
                        )}
                        <ul className="doc-bullets">
                          {entry.bullets.map((b, bi) => (
                            <li key={bi}>
                              <Field className="doc-body" value={b} highlight={rewritten.has(b)} onChange={setLine(b, (d, v) => { d.sections[si].entries[ei].bullets[bi] = v })} />
                              <button className="doc-x" title="Remove line" onClick={() => edit((d) => { d.sections[si].entries[ei].bullets.splice(bi, 1) })}>×</button>
                            </li>
                          ))}
                        </ul>
                        <button className="doc-add" onClick={() => edit((d) => { d.sections[si].entries[ei].bullets.push('') })}>+ line</button>
                      </div>
                    ))}
                    <button className="doc-add" onClick={() => edit((d) => { d.sections[si].entries.push({ title: '', subtitle: '', dates: '', bullets: [''] }) })}>+ entry</button>
                  </>
                )}
              </section>
            ))}
            <button className="doc-add" onClick={() => edit((d) => { d.sections.push({ title: 'New section', kind: 'entries', text: '', entries: [{ title: '', subtitle: '', dates: '', bullets: [''] }] }) })}>+ section</button>
          </motion.div>
        </>
      )}
    </Page>
  )
}
