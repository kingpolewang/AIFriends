import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createDiscussionDeltaBuffer, markDiscussionInterrupted, parseDiscussionEvent, readDiscussionStream, reconcileDiscussionMessages, upsertDiscussionMessage } from '../src/js/http/multiAgentStream.js'

test('SSE handles split UTF-8, CRLF, heartbeat, paused/resumed states and final frame', async () => {
  const wire = ': heartbeat\r\n\r\ndata: {"type":"run_state","status":"paused"}\r\n\r\ndata: {"type":"run_state","status":"running"}\n\ndata: {"type":"delta","content":"中文🎵"}\n\ndata: {"type":"run_stopped"}'
  const bytes = new TextEncoder().encode(wire)
  const response = new Response(new ReadableStream({ start(controller) { for (const byte of bytes) controller.enqueue(Uint8Array.of(byte)); controller.close() } }))
  const events = []
  await readDiscussionStream(response, event => events.push(event))
  assert.deepEqual(events.map(item => item.type), ['run_state', 'run_state', 'delta', 'run_stopped'])
  assert.equal(events[2].content, '中文🎵')
  assert.equal(response.body.locked, false)
})

test('malformed SSE and comments do not become messages', () => {
  assert.equal(parseDiscussionEvent(': heartbeat'), null)
  assert.equal(parseDiscussionEvent('data: [DONE]'), null)
  assert.equal(parseDiscussionEvent('data: invalid json'), null)
})

test('optimistic human message is reconciled once and streamed agent keeps metadata', () => {
  const messages = [{ id: 'local-1', content: '提问', speaker_type: 'human' }]
  const human = { id: 10, content: '提问', speaker_type: 'human' }
  upsertDiscussionMessage(messages, human, 'local-1')
  upsertDiscussionMessage(messages, human)
  upsertDiscussionMessage(messages, { id: 11, content: '部分内容', streaming: true, round_index: 2 })
  upsertDiscussionMessage(messages, { id: 11, content: '完整内容', streaming: false, status: 'completed' })
  assert.equal(messages.length, 2)
  assert.equal(messages[1].round_index, 2)
  assert.equal(messages[1].content, '完整内容')
})

test('interrupt keeps received text and leaves finished history unchanged', () => {
  const messages = [{ id: 1, content: '历史', status: 'completed' }, { id: 2, content: '尚未完成', streaming: true, status: 'streaming' }]
  markDiscussionInterrupted(messages)
  assert.equal(messages[1].content, '尚未完成')
  assert.equal(messages[1].streaming, false)
  assert.equal(messages[1].status, 'interrupted')
  assert.equal(messages[0].status, 'completed')
})

test('stream read failure is surfaced and reader lock released', async () => {
  const response = new Response(new ReadableStream({ pull(controller) { controller.error(new Error('connection lost')) } }))
  await assert.rejects(readDiscussionStream(response, () => {}), /connection lost/)
  assert.equal(response.body.locked, false)
})

function fakeScheduler() {
  const jobs = new Map(); let id = 0
  return { jobs, schedule(fn) { jobs.set(++id, fn); return id }, cancel(id) { jobs.delete(id) }, tick() { const pending = [...jobs.values()]; jobs.clear(); pending.forEach(fn => fn()) } }
}

test('5000 tiny SSE deltas produce one UI batch without changing Unicode or order', () => {
  const clock = fakeScheduler(), batches = []
  const buffer = createDiscussionDeltaBuffer(batch => batches.push(batch), clock)
  const parts = Array.from({ length: 5000 }, (_, i) => i % 2 ? '中文' : '🎵')
  for (const part of parts) buffer.push(8, part)
  assert.equal(clock.jobs.size, 1)
  assert.equal(batches.length, 0)
  clock.tick()
  assert.deepEqual(batches, [[[8, parts.join('')]]])
  buffer.close()
  assert.equal(batches.length, 1)
})

test('agent completion and interruption flush the tail once and prevent late writes', () => {
  const clock = fakeScheduler(), batches = []
  const buffer = createDiscussionDeltaBuffer(batch => batches.push(batch), clock)
  buffer.push(1, '第一位'); buffer.flush()
  buffer.push(2, '第二位末尾'); buffer.close()
  buffer.push(2, '迟到数据'); clock.tick(); buffer.close()
  assert.deepEqual(batches, [[[1, '第一位']], [[2, '第二位末尾']]])
  assert.equal(clock.jobs.size, 0)
})

test('polling reuses identical history and updates only changed streamed messages', () => {
  const old = [{ id: 1, content: '历史', status: 'completed', streaming: false }, { id: 2, content: '部分', status: 'streaming', streaming: true }]
  const next = reconcileDiscussionMessages(old, [{ id: 1, content: '历史', status: 'completed' }, { id: 2, content: '完整', status: 'completed' }])
  assert.equal(next[0], old[0])
  assert.notEqual(next[1], old[1])
  assert.equal(next[1].streaming, false)
  assert.equal(old[1].content, '部分')
  assert.equal(reconcileDiscussionMessages(next, next)[1], next[1])
})
