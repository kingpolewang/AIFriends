import fs from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick } from 'vue'

const file = new URL('../src/views/music/MultiAgentChat3.vue', import.meta.url)
const source = compileScript(parse(fs.readFileSync(file, 'utf8')).descriptor, { id: 'discussion-performance', inlineTemplate: true }).content
  .replace(/from (["'])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import ModelPicker from [^\n]+/, 'const ModelPicker = { render: () => null }')
const { default: Discussion } = await import(`data:text/javascript,${encodeURIComponent(source)}`)
const settle = async () => { await new Promise(resolve => setTimeout(resolve, 10)); await nextTick() }

function mount() {
  const root = { children: [] }, writes = []
  const all = (node = root) => [node, ...(node.children || []).flatMap(child => all(child))]
  const renderer = createRenderer({
    createElement(tag) {
      const node = { tag, props: {}, style: {}, children: [], value: '', scrollTop: 0, scrollHeight: 100, clientHeight: 100,
        addEventListener() {}, removeEventListener() {}, setAttribute() {}, removeAttribute() {}, focus() {}, showModal() {}, close() {} }
      Object.defineProperty(node, 'options', { get: () => all(node).filter(child => child.tag === 'option') })
      return node
    },
    createText: text => ({ text }), createComment: text => ({ text }),
    setText(node, text) { writes.push(node); node.text = text },
    setElementText(node, text) { writes.push(node); node.text = text },
    parentNode: node => node.parent, nextSibling: () => null,
    patchProp(node, key, previous, value) { writes.push(node); node.props[key] = value; if (key === 'value') { node.value = value; node._value = value } },
    insert(node, parent, anchor) {
      if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
      node.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      if (index < 0) parent.children.push(node); else parent.children.splice(index, 0, node)
    },
    remove(node) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1) },
  })
  const app = renderer.createApp({ render: () => h(Discussion) })
  app.mount(root)
  return { app, all, writes }
}

test('real discussion component batches deltas, skips history updates and preserves the final tail on stop', async () => {
  const user = { id: 7, username: '测试用户', accessToken: 'test', canConfigureMultiAgent: false }
  const room = { id: 3, name: '性能测试', agent_count: 1, model_name: 'deepseek-chat', can_configure: false, participants: [{ id: 1, name: '助手' }] }
  const history = Array.from({ length: 100 }, (_, index) => ({ id: index + 1, speaker_type: 'agent', speaker_name: '助手', participant_id: 1, content: `历史消息 ${index}`, status: 'completed', created_at: '2026-10-19T08:00:00Z' }))
  let stopped = false, wire, releaseRefresh, releaseStale, holdHistory = false, timeFormats = 0
  const finalRefresh = new Promise(resolve => { releaseRefresh = resolve })
  const staleRefresh = new Promise(resolve => { releaseStale = resolve })
  const originalTimeFormat = Date.prototype.toLocaleTimeString
  Date.prototype.toLocaleTimeString = function (...args) { timeFormats++; return originalTimeFormat.apply(this, args) }
  const originals = { fetch: globalThis.fetch, document: globalThis.document, window: globalThis.window, requestAnimationFrame: globalThis.requestAnimationFrame, cancelAnimationFrame: globalThis.cancelAnimationFrame }
  globalThis.__musicUser = user
  globalThis.document = { hidden: false }
  globalThis.window = { matchMedia: () => ({ matches: false }) }
  globalThis.requestAnimationFrame = fn => setTimeout(fn, 1)
  globalThis.cancelAnimationFrame = clearTimeout
  globalThis.__musicApi = {
    async get(url) {
      if (url === '/api/multi-agent/rooms/') return { data: { result: 'success', can_use_multi_agent: true, can_configure: false, rooms: [room], models: [] } }
      if (url.includes('/messages/')) {
        if (holdHistory) { holdHistory = false; await staleRefresh; return { data: { messages: history, active_run: null } } }
        if (stopped) await finalRefresh
        return { data: { messages: stopped ? [...history, { id: 102, content: '文'.repeat(5000) + '完整末尾', speaker_type: 'agent', speaker_name: '助手', status: 'interrupted' }] : history, active_run: null } }
      }
      return { data: { characters: [] } }
    },
    async post() { throw new Error('No unexpected POST') },
  }
  const encoder = new TextEncoder()
  const emit = payload => wire.enqueue(encoder.encode(`data: ${JSON.stringify(payload)}\n\n`))
  globalThis.fetch = async () => new Response(new ReadableStream({ start(controller) { wire = controller } }), { headers: { 'Content-Type': 'text/event-stream' } })
  const view = mount()
  try {
    await settle()
    const historyRows = view.all().filter(node => node.props?.class?.includes('multi-agent-message') && node.tag === 'article')
    assert.equal(historyRows.length, 100)
    const historicNodes = new Set(historyRows.flatMap(node => view.all(node)))
    holdHistory = true
    const oldRequest = view.all().find(node => node.props?.['aria-label'] === '刷新消息').props.onClick()
    await settle()
    const input = view.all().find(node => node.tag === 'textarea' && node.props['aria-label'] === '发送给 Agent 的消息')
    input.props['onUpdate:modelValue']('提问')
    await nextTick()
    const form = view.all().find(node => node.tag === 'form')
    const sending = form.props.onSubmit({ preventDefault() {} })
    await settle()
    emit({ type: 'run_started', run: { id: 'test-run', status: 'running' }, human_message: { id: 101, content: '提问', speaker_type: 'human' } })
    emit({ type: 'agent_start', message: { id: 102, content: '', speaker_type: 'agent', speaker_name: '助手', participant_id: 1 }, round_index: 1, total_rounds: 1 })
    await settle()
    view.writes.length = 0
    timeFormats = 0
    for (let index = 0; index < 5000; index++) emit({ type: 'delta', content: '文' })
    await new Promise(resolve => setTimeout(resolve, 100)); await nextTick()
    assert.equal(view.writes.filter(node => historicNodes.has(node)).length, 0)
    assert.equal(timeFormats, 0, 'historical rows must skip date formatting during streaming')
    assert.ok(view.all().some(node => node.text === '文'.repeat(5000)))
    // Complete before the buffer's next 50ms deadline: the last delta must survive.
    emit({ type: 'delta', content: '完整末尾' }); stopped = true
    emit({ type: 'run_stopped' }); wire.close()
    await settle()
    assert.ok(view.all().some(node => node.text === '文'.repeat(5000) + '完整末尾'), 'tail is visible before the server refresh finishes')
    releaseRefresh()
    await sending; await settle()
    assert.ok(view.all().some(node => node.text === '文'.repeat(5000) + '完整末尾'))
    releaseStale(); await oldRequest; await settle()
    assert.ok(view.all().some(node => node.text === '文'.repeat(5000) + '完整末尾'), 'late pre-discussion GET must not erase the new messages')
  } finally { releaseStale(); releaseRefresh(); view.app.unmount(); Date.prototype.toLocaleTimeString = originalTimeFormat; Object.assign(globalThis, originals) }
})
