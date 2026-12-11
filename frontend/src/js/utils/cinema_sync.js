export function cinemaPosition(state, elapsed = 0, duration = 0) {
  const position = Math.max(0, Number(state?.position) || 0)
  const target = position + (state?.is_playing ? Math.max(0, elapsed) * (Number(state.playback_rate) || 1) : 0)
  return duration > 0 ? Math.min(duration, target) : target
}
export function mergeCinemaMessages(current, incoming) {
  return [...new Map([...current, ...incoming].map(row => [row.id, row])).values()].sort((a,b) => a.id-b.id).slice(-250)
}

export function isPlaybackPage(url, kind = 'auto') {
  if (kind === 'page') return true
  if (kind !== 'auto') return false
  try {
    const path = new URL(url, 'https://site.invalid').pathname.toLowerCase()
    return /\.(html?|php)$/.test(path) || path.includes('/play/')
  } catch { return false }
}
