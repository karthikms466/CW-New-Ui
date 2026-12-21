import { useEffect, useState } from 'react'
import { useParams, Navigate } from 'react-router-dom'
import { tenants } from './tenants.js'

const clean = (v) => String(v).replace(/[<>&"'`\\]/g, '')
const nameFromEmail = (email) =>
  email.split('@')[0].replace(/[._-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).trim() || 'User'

// Shows the tenant's app full-screen while the address bar only shows /app/<random key>.
// The demo user (Dana Whitfield) is replaced with the logged-in user everywhere in the page.
export default function App() {
  const { key } = useParams()
  const raw = sessionStorage.getItem('session:' + key)
  const [doc, setDoc] = useState(null)

  useEffect(() => {
    if (!raw) return
    const { tenantId, email } = JSON.parse(raw)
    const folder = (tenants.find((t) => t.id === tenantId) || {}).folder || tenantId
    const mail = clean(email)
    const full = clean(nameFromEmail(email))
    const first = full.split(' ')[0]
    // tells the tenant app who is signed in (its sidebar footer shows this name + email)
    const userScript = `<script>window.CW_USER=${JSON.stringify({ name: full, email: mail })};</script>`
    fetch(`/tenants/${encodeURIComponent(folder)}/index.html`)
      .then((r) => r.text())
      .then((html) =>
        setDoc(
          html
            .replace(/<head[^>]*>/i, (m) => m + userScript)
            .replace(/dana\.whitfield@northlinewater\.com/g, mail)
            .replace(/dana\.whitfield\.home@example\.net/g, mail)
            .replace(/Dana Whitfield/g, full)
            .replace(/\bDana\b/g, first)
        )
      )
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
