import { useEffect, useState } from 'react'
import { useParams, Navigate } from 'react-router-dom'
import { tenants } from './tenants.js'
import { serviceFor } from './tenants/services.js'

const clean = (v) => String(v).replace(/[<>&"'`\\]/g, '')
const nameFromEmail = (email) =>
  email.split('@')[0].replace(/[._-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).trim() || 'User'

export default function App() {
  const { key } = useParams()
  const raw = sessionStorage.getItem('session:' + key)
  const svc = serviceFor(raw ? JSON.parse(raw).tenantId : null)
  const [doc, setDoc] = useState(null)
  const iframeRef = useState(null)

  // Proxy JORDAN_REFRESH from the iframe to the Lambda API (reads S3 directly),
  // then post the result back as JORDAN_DATA so the iframe can update.
  useEffect(() => {
    const handler = async (e) => {
      if (!e.data || !e.source || e.data.type !== 'JORDAN_REFRESH' || !svc) return
      try {
        const data = await svc.refresh()
        e.source.postMessage({ type: 'JORDAN_DATA', data }, '*')
      } catch (err) {
        e.source.postMessage({ type: 'JORDAN_DATA', error: err.message }, '*')
      }
    }
    window.addEventListener('message', handler)
    return () => window.removeEventListener('message', handler)
  }, [svc])

  // Proxy JORDAN_SIGNOFF (the inbox "Sign off" button) to the API and report the result.
  useEffect(() => {
    const handler = async (e) => {
      if (!e.data || !e.source || e.data.type !== 'JORDAN_SIGNOFF' || !svc) return
      const { messageId, scenarioId, approvedBy } = e.data
      const result = await svc.signOff({ messageId, scenarioId, approvedBy })
      e.source.postMessage({ type: 'JORDAN_SIGNOFF_RESULT', messageId, ...result }, '*')
    }
    window.addEventListener('message', handler)
    return () => window.removeEventListener('message', handler)
  }, [svc])

  // Proxy JORDAN_DOC (open an attached Word document in the app).
  useEffect(() => {
    const handler = async (e) => {
      if (!e.data || !e.source || e.data.type !== 'JORDAN_DOC' || !svc) return
      const name = String(e.data.name || '')
      const result = await svc.fetchDoc(name)
      e.source.postMessage({ type: 'JORDAN_DOC_RESULT', name, ...result }, '*')
    }
    window.addEventListener('message', handler)
    return () => window.removeEventListener('message', handler)
  }, [svc])

  useEffect(() => {
    if (!raw) return
    const { tenantId, email } = JSON.parse(raw)
    const folder = (tenants.find((t) => t.id === tenantId) || {}).folder || tenantId
    const mail = clean(email)
    const full = clean(nameFromEmail(email))
    const first = full.split(' ')[0]
    const userScript = `<script>window.CW_USER=${JSON.stringify({ name: full, email: mail })};<\/script>`

    // Load the tenant HTML and Jordan conversation data in parallel, then inject both inline.
    // Injecting data avoids any cross-origin fetch from inside the srcdoc iframe.
    Promise.all([
      // no-cache = always revalidate with the server (cheap 304 when unchanged), so a new deploy shows up at once
      fetch(`/tenants/${encodeURIComponent(folder)}/index.html`, { cache: 'no-cache' }).then((r) => r.text()),
      svc ? svc.fetchData() : null,
    ]).then(([html, jordanData]) => {
      const safeJson = (v) => JSON.stringify(v).replace(/</g, '\\u003c')
      const jordanScript = jordanData
        ? `<script>window.CW_JORDAN_DATA=${safeJson(jordanData)};<\/script>`
        : ''
      setDoc(
        html
          .replace(/<head[^>]*>/i, (m) => m + userScript + jordanScript)
          .replace(/dana\.whitfield@northlinewater\.com/g, mail)
          .replace(/dana\.whitfield\.home@example\.net/g, mail)
          .replace(/Dana Whitfield/g, full)
          .replace(/\bDana\b/g, first)
      )
    })
  }, [raw])

  if (!raw) return <Navigate to="/" replace />
  if (!doc) return null
  return (
    <iframe
      title="app"
      srcDoc={doc}
      style={{ position: 'fixed', inset: 0, width: '100%', height: '100%', border: 0 }}
    />
  )
}
