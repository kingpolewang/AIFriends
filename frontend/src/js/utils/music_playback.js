export const PLAYBACK_MODES = [
  { value: 'sequence', label: '顺序播放', hint: '按队列播放，最后一首结束后停止' },
  { value: 'shuffle', label: '随机播放', hint: '随机切歌，同一轮不重复，上一首回到播放历史' },
  { value: 'repeat-all', label: '列表循环', hint: '播放到队列末尾后回到第一首' },
  { value: 'repeat-one', label: '单曲循环', hint: '当前歌曲结束后重播，仍可手动切歌' },
]
export function normalizeMode(value) {
  return PLAYBACK_MODES.some(mode => mode.value === value) ? value : 'repeat-all'
}
export function playbackTarget(mode, index, length, { ended = false, direction = 1 } = {}) {
  if (!length) return -1
  if (ended && mode === 'repeat-one') return Math.max(0, index)
  if (mode === 'sequence') return index + direction >= length ? -1 : Math.max(0, index + direction)
  return (index + direction + length) % length
}
export function shuffledIndices(length, current, random = Math.random) {
  const values = Array.from({ length }, (_, i) => i).filter(i => i !== current)
  for (let i = values.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1))
    ;[values[i], values[j]] = [values[j], values[i]]
  }
  return values
}
export function synchronizedPosition(position, playing, elapsedSeconds, duration = 0) {
  const value = Math.max(0, Number(position) || 0) + (playing ? Math.max(0, elapsedSeconds) : 0)
  return duration > 0 ? Math.min(value, duration) : value
}
