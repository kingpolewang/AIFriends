// Keep UTF-8 decoding and message reconciliation consistent across SSE events.
export function parseDiscussionEvent(frame) {
  const data = frame.split(/\r?\n/).filter(line => line.startsWith('data:'))
    .map(line => line.slice(5).trim()).join('\n')
  if (!data || data === '[DONE]') return null
  try { return JSON.parse(data) } catch { return null }
}

export function upsertDiscussionMessage(messages, item, temporaryId) {
  if (!item) return
  const index = messages.findIndex(message => message.id === item.id || (temporaryId && message.id === temporaryId))
  if (index < 0) messages.push(item)
  else messages[index] = { ...messages[index], ...item }
}

export function markDiscussionInterrupted(messages) {
  for (const item of messages) {
    if (item.streaming || item.status === 'streaming') {
      item.streaming = false
      item.status = 'interrupted'
    }
  }
}

// Keep identical history objects stable so polling does not invalidate memoized rows.
export function reconcileDiscussionMessages(previous, incoming) {
  const byId = new Map(previous.map(item => [item.id, item]))
  return incoming.map(item => {
    const old = byId.get(item.id)
    if (!old) return item
    const merged = { ...old, ...item, streaming: item.status === 'streaming' }
    return Object.keys(merged).every(key => merged[key] === old[key]) ? old : merged
  })
}

// Buffer only text deltas; lifecycle events still take effect immediately.
export function createDiscussionDeltaBuffer(onFlush, { schedule = fn => setTimeout(fn, 50), cancel = clearTimeout } = {}) {
  let timer = null, closed = false
  const pending = new Map()
  function flush() {
    if (timer !== null) cancel(timer)
    timer = null
    const batch = [...pending]
    pending.clear()
    if (batch.length) onFlush(batch)
  }
  return {
    push(id, text) {
      if (closed || id == null || !text) return
      pending.set(id, (pending.get(id) || '') + text)
      if (timer === null) timer = schedule(flush)
    },
    flush,
    close() { closed = true; flush() },
  }
}

export async function readDiscussionStream(response, onEvent) {
  const reader = response.body?.getReader()
  if (!reader) throw new Error('浏览器未提供流式读取能力')
  const decoder = new TextDecoder()
  let buffer = ''
  const emit = frame => { const event = parseDiscussionEvent(frame); if (event) onEvent(event) }
  try {
    while (true) {
      const chunk = await reader.read()
      if (chunk.done) break
      buffer += decoder.decode(chunk.value, { stream: true })
      const frames = buffer.split(/\r?\n\r?\n/)
      buffer = frames.pop() || ''
      frames.forEach(emit)
    }
    buffer += decoder.decode()
    if (buffer.trim()) emit(buffer)
  } finally { reader.releaseLock() }
}
