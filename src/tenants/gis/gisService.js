// GIS Migration Analyst: Gmail + Chat history served by the GIS instance of the jordan-assistant API
// (deploy it with S3_PREFIX=assistants/gis/ so GIS data stays separate from Capital Program Manager).
// No data is copied into public/ or dist/.
const API_BASE = (
  import.meta.env.VITE_GIS_API_URL || import.meta.env.VITE_JORDAN_API_URL || 'https://yd663bmsh3.execute-api.us-east-1.amazonaws.com'
).replace(/\/$/, '')

/**
 * Fetch merged chat + gmail records straight from the Lambda API (which reads S3).
 * Returns { records } or null if unavailable. Always bypasses browser caches.
 */
export async function fetchGisData() {
  try {
    const res = await fetch(`${API_BASE}/api/v1/public/history`, { cache: 'no-store' })
    if (!res.ok) return null
    const data = await res.json()
    return data?.records?.length ? { records: data.records } : null
  } catch {
    return null
  }
}

/**
 * Release a reply that is waiting for sign-off (the inbox "Sign off" button).
 * Returns { ok: true, status } or { ok: false, error } and never throws.
 */
export async function signOffGis({ messageId, scenarioId, approvedBy }) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/public/sign-off`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message_id: messageId, scenario_id: scenarioId, approved_by: approvedBy }),
    })
    const body = await res.json().catch(() => ({}))
    if (!res.ok) return { ok: false, error: body.detail || `Sign-off failed (${res.status})` }
    return { ok: true, status: body.status }
  } catch {
    return { ok: false, error: 'Could not reach the sign-off service' }
  }
}

/**
 * Fetch an attached Word document (text blocks + the file itself) so the inbox can open it.
 * Returns { ok: true, doc } or { ok: false, error } and never throws.
 */
export async function fetchGisDocument(name) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/public/documents/${encodeURIComponent(name)}`, { cache: 'no-store' })
    if (!res.ok) return { ok: false, error: res.status === 404 ? 'This document is not available.' : `Could not open the document (${res.status})` }
    return { ok: true, doc: await res.json() }
  } catch {
    return { ok: false, error: 'Could not reach the document service' }
  }
}

/** Re-read the latest history from S3 via the Lambda API. */
export async function refreshGisData() {
  const data = await fetchGisData()
  if (!data) throw new Error('No Gis data available')
  return data
}
