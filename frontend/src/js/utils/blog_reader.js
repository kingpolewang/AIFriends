export function blogReadingStats(markdown) {
  const text = String(markdown || '').replace(/```[\s\S]*?```|~~~[\s\S]*?~~~/g, '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/<[^>]*>/g, '').replace(/[#*_>`~|$]/g, '').replace(/\s/g, '')
  return { characters: text.length, minutes: Math.max(1, Math.ceil(text.length / 500)) }
}

export function blogReadingProgress(top, height, viewportHeight, offset = 100) {
  const distance = height - Math.max(0, viewportHeight - offset)
  if (distance <= 0) return top <= offset ? 100 : 0
  return Math.max(0, Math.min(100, Math.round((offset - top) / distance * 100)))
}

export function blogReaderPreferences(raw) {
  try {
    const value = JSON.parse(raw)
    return { size: [16, 18, 20].includes(value?.size) ? value.size : 18, wide: value?.wide === true }
  } catch { return { size: 18, wide: false } }
}
