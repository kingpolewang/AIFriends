import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useUserStore } from '@/stores/user.js'

export async function streamFriendReply(body, { signal, onEvent }) {
  const user = useUserStore()
  const request = () => fetch(`${CONFIG_API.HTTP_URL.replace(/\/+$/, '')}/api/friend/message/chat/`, {
    method: 'POST', credentials: 'include', signal,
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...(user.accessToken ? { Authorization: `Bearer ${user.accessToken}` } : {}) },
    body: JSON.stringify(body),
  })
  let response = await request()
  if (response.status === 401 && !signal?.aborted) {
    const { data } = await api.post('/api/user/account/refresh_token/', {}, { skipAuthRefresh: true })
    user.setAccessToken(data.access); response = await request()
  }
  if (!response.ok || !response.headers.get('content-type')?.includes('text/event-stream')) {
    const data = await response.json().catch(() => ({}))
    throw new Error(data.result || data.detail || `聊天请求失败（${response.status}）`)
  }
  const reader = response.body?.getReader()
  if (!reader) throw new Error('当前浏览器不支持流式读取')
  const decoder = new TextDecoder()
  let pending = '', done = false
  function frame(value) {
    const data = value.split(/\r?\n/).filter(line => line.startsWith('data:')).map(line => line.slice(5).trim()).join('\n')
    if (!data) return
    if (data === '[DONE]') { done = true; return }
    let event
    try { event = JSON.parse(data) } catch { return }
    if (event.error) throw new Error(event.error)
    onEvent(event)
  }
  try {
    while (!done) {
      const chunk = await reader.read()
      if (chunk.done) { pending += decoder.decode(); if (pending.trim()) frame(pending); break }
      pending += decoder.decode(chunk.value, { stream: true })
      const frames = pending.split(/\r?\n\r?\n/); pending = frames.pop() || ''
      for (const value of frames) { frame(value); if (done) break }
    }
    if (!done && !signal?.aborted) throw new Error('连接意外中断，已收到的内容已保留')
  } finally { try { await reader.cancel() } catch { /* disconnected */ } reader.releaseLock() }
}

export function friendHistoryMessages(records, existing = []) {
  const known = new Set(existing.map(item => item.id))
  return [...records].reverse().flatMap(item => [
    { id: `history-${item.id}-user`, role: 'user', source: item.source || 'text', content: item.user_message || '', created_at: item.created_at },
    ...(item.output?.trim() ? [{
      id: `history-${item.id}-ai`, messageId: item.id, role: 'ai', source: item.source || 'text',
      content: item.output, created_at: item.created_at,
    }] : []),
  ]).filter(item => !known.has(item.id))
}
