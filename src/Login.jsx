import { useState } from 'react'
import { useParams, Link, Navigate, useNavigate } from 'react-router-dom'
import { tenants } from './tenants.js'

export default function Login() {
  const { tenantSlug } = useParams()
  const tenant = tenants.find((t) => t.slug === tenantSlug)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const navigate = useNavigate()

  if (!tenant) return <Navigate to="/" replace />

  const submit = (e) => {
    e.preventDefault()
    if (!email || !password) return setError('Email and password are required')
    // Dummy auth: replace with a real API call
    sessionStorage.removeItem('cw_last_view')
    const key = crypto.randomUUID().replace(/-/g, '')
    sessionStorage.setItem('user', JSON.stringify({ email, tenantId: tenant.id }))
    sessionStorage.setItem('session:' + key, JSON.stringify({ email, tenantId: tenant.id }))
    navigate(`/app/${key}`)
  }

  return (
    <div className="page center">
      <form className="login" onSubmit={submit}>
        <h1 className="title sm"><span className="mark">CW</span>Context<span>Weave</span></h1>
        <h2>Sign in to {tenant.name}</h2>
        <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} />
        <input type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <div className="error">{error}</div>}
        <button type="submit" className="primary">Login</button>
        <Link to="/" className="muted">← Back to tenants</Link>
      </form>
    </div>
  )
}
