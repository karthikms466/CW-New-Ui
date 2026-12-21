// Jordan emails + chats live in S3; the jordan-api Lambda reads them from there.
// No data is copied into public/ or dist/.
const API_BASE = (
  import.meta.env.VITE_JORDAN_API_URL || 'https://yd663bmsh3.execute-api.us-east-1.amazonaws.com'
).replace(/\/$/, '')

/**
 * Fetch merged chat + gmail records straight from the Lambda API (which reads S3).
 * Returns { records } or null if unavailable. Always bypasses browser caches.
 */
export async function fetchJordanData() {
  try {
    const res = await fetch(`${API_BASE}/api/v1/public/history`, { cache: 'no-store' })
    if (!res.ok) return null
    const data = await res.json()
    return data?.records?.length ? { records: data.records } : null
  } catch {
    return null
  }
}

/** Re-read the latest history from S3 via the Lambda API. */
export async function refreshJordanData() {
  const data = await fetchJordanData()
  if (!data) throw new Error('No Jordan data available')
  return data
}
