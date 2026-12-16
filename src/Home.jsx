import { useNavigate } from 'react-router-dom'
import { tenants } from './tenants.js'

export default function Home() {
  const navigate = useNavigate()
  return (
    <div className="page">
      <h1 className="title"><span className="mark">CW</span>Context<span>Weave</span></h1>
      <div className="grid">
        {tenants.map((t) => (
          <button key={t.id} className="card" onClick={() => navigate(`/login/${t.slug}`)}>
            <div className="avatar">{t.name[0]}</div>
            <h2>{t.name}</h2>
            <p className="muted">{t.description}</p>
          </button>
        ))}
      </div>
    </div>
  )
}
