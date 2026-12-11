export function parseLyrics(value = '') {
  const lines = [], plain = []
  let offset = 0
  for (const line of String(value ?? '').split(/\r?\n/)) {
    const shift = line.match(/\[offset:([+-]?\d+)\]/i)
    if (shift) offset = Number(shift[1]) / 1000
    const stamps = [...line.matchAll(/\[(\d+):(\d{1,2}(?:\.\d+)?)\]/g)]
    const text = line.replace(/\[[^\]]*\]/g, '').trim()
    if (!text) continue
    if (stamps.length) stamps.forEach(match => lines.push({ time: Number(match[1]) * 60 + Number(match[2]), text }))
    else plain.push({ time: null, text })
  }
  return lines.length ? lines.map(line => ({ ...line, time: Math.max(0, line.time + offset) })).sort((a, b) => a.time - b.time) : plain
}

export function activeLyricIndex(lines, position) {
  if (!lines.length || lines[0].time === null) return -1
  let index = -1
  for (let i = 0; i < lines.length && lines[i].time <= position; i++) index = i
  return index
}

export function stageVideoUrl(value) {
  try {
    const url = new URL(String(value).trim())
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : ''
  } catch { return '' }
}
