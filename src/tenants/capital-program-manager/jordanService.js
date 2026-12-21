const S3_BUCKET = 'contextweave-jordan-nonprod-092457723885'
const S3_PREFIX = 'assistants/jordan/history'
const AWS_PROFILE = 'VRIO_AWS_ADMINISTRATOR-092457723885'

export const S3_CONFIG = { bucket: S3_BUCKET, prefix: S3_PREFIX, profile: AWS_PROFILE }

/**
 * Fetch Jordan conversation data from local static files served by Vite.
 * Returns merged chat + gmail records, or null if both are unavailable.
 */
export async function fetchJordanData(opts = {}) {
  const get = (name) =>
    fetch(`/data/${name}${opts.bust ? `?t=${Date.now()}` : ''}`, opts.bust ? { cache: 'no-store' } : undefined)
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
  const [chatData, gmailData] = await Promise.all([get('jordan-chat.json'), get('jordan-gmail.json')])
  const records = [...(chatData?.records || []), ...(gmailData?.records || [])]
  return records.length ? { records } : null
}

/**
 * Refresh: in dev, downloads latest history from S3 via the Vite endpoint.
 * In production, re-fetches the static files (kept current by the
 * jordan-history-sync Lambda) bypassing browser/CDN caches.
 */
export async function refreshJordanData() {
  if (!import.meta.env.DEV) {
    const data = await fetchJordanData({ bust: true })
    if (!data) throw new Error('No Jordan data available')
    return data
  }
  const res = await fetch('/api/jordan-refresh')
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.error || `HTTP ${res.status}`)
  }
  return res.json()
}
