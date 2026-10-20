import assert from 'node:assert/strict'
import { test } from 'node:test'
import { friendHistoryMessages, streamFriendReply } from '../src/js/http/friendChatStream.js'

const headers = { 'Content-Type': 'text/event-stream' }
const user = { accessToken: 'old-token', setAccessToken(value) { this.accessToken = value } }
globalThis.__musicUser = user

test('friend SSE decodes split Chinese, audio, and closes at DONE without waiting for memory work', async () => {
  const original = globalThis.fetch, events = []; let cancelled = false
  const bytes = new TextEncoder().encode(': heartbeat\r\n\r\ndata: {"content":"中文🎵"}\r\n\r\ndata: {"audio":"YQ=="}\n\ndata: [DONE]\n\n')
  globalThis.fetch = async () => new Response(new ReadableStream({ start(c) { for (const byte of bytes) c.enqueue(Uint8Array.of(byte)) }, cancel() { cancelled = true } }), { headers })
  try {
    await streamFriendReply({ friend_id: 1, message: '你好', voice_enabled: false }, { onEvent: item => events.push(item) })
    assert.deepEqual(events, [{ content: '中文🎵' }, { audio: 'YQ==' }]); assert.equal(cancelled, true)
  } finally { globalThis.fetch = original }
})

test('friend SSE refreshes expired authentication once and preserves the same request', async () => {
  const original = globalThis.fetch, bodies = [], auth = []; let calls = 0, refresh = 0
  globalThis.__musicApi = { async post(url, data, options) { refresh++; assert.equal(options.skipAuthRefresh, true); return { data: { access: 'new-token' } } } }
  globalThis.fetch = async (url, options) => {
    bodies.push(options.body); auth.push(options.headers.Authorization)
    return calls++ === 0 ? new Response('{}', { status: 401 }) : new Response('data: [DONE]\n\n', { headers })
  }
  try {
    user.accessToken = 'old-token'
    await streamFriendReply({ friend_id: 1, message: '只发一次', voice_enabled: true }, { onEvent() {} })
    assert.equal(refresh, 1); assert.equal(bodies[0], bodies[1]); assert.deepEqual(auth, ['Bearer old-token', 'Bearer new-token'])
  } finally { globalThis.fetch = original }
})

test('friend SSE exposes provider errors and unexpected EOF without silently retrying', async () => {
  const original = globalThis.fetch, events = []
  try {
    globalThis.fetch = async () => new Response('data: {"content":"保留"}\n\ndata: {"error":"模型暂不可用"}\n\n', { headers })
    await assert.rejects(streamFriendReply({}, { onEvent: item => events.push(item) }), /模型暂不可用/)
    assert.equal(events[0].content, '保留')
    globalThis.fetch = async () => new Response('data: {"content":"部分回复"}\n\n', { headers })
    await assert.rejects(streamFriendReply({}, { onEvent() {} }), /连接意外中断/)
    globalThis.fetch = async () => new Response('{"result":"好友不存在"}', { status: 404 })
    await assert.rejects(streamFriendReply({}, { onEvent() {} }), /好友不存在/)
  } finally { globalThis.fetch = original }
})

test('friend history keeps chronological pairs and deduplicates overlapping pages', () => {
  const records = [{ id: 2, user_message: '问题二', output: '回答二' }, { id: 1, user_message: '问题一', output: '回答一' }]
  const rows = friendHistoryMessages(records)
  assert.deepEqual(rows.map(item => item.content), ['问题一', '回答一', '问题二', '回答二'])
  assert.deepEqual(friendHistoryMessages(records, rows), [])
  assert.equal(rows[0].id, 'history-1-user')
})
