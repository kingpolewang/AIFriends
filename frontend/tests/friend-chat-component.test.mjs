import fs from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive, ref } from 'vue'

const code = compileScript(parse(fs.readFileSync(new URL('../src/components/character/chat_field/ChatField.vue', import.meta.url), 'utf8')).descriptor, { id: 'friend-chat-test', inlineTemplate: true }).content
  .replace(/from (["'])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import Microphone from [^\n]+/, 'const Microphone = { render: () => null }')
const { default: Chat } = await import(`data:text/javascript,${encodeURIComponent(code)}`)
const settle = async () => { await new Promise(resolve => setTimeout(resolve, 10)); await nextTick() }

function mount() {
  const root = { children: [] }, child = ref(null), state = reactive({ friend: { id: 1, character: { name: '好友一' } } })
  const all = (node = root) => [node, ...(node.children || []).flatMap(item => all(item))]
  const renderer = createRenderer({
    createElement(tag) { const node = { tag, props: {}, style: {}, children: [], value: '', scrollHeight: 500, scrollTop: 0, clientHeight: 500, open: false,
      addEventListener() {}, removeEventListener() {}, setAttribute() {}, removeAttribute() {}, focus() {}, setSelectionRange() {},
      showModal() { this.open = true }, close() { this.open = false; this.props.onClose?.() } }; return node },
    createText: text => ({ text }), createComment: text => ({ text }), setText: (node, text) => { node.text = text }, setElementText: (node, text) => { node.text = text },
    parentNode: node => node.parent, nextSibling: () => null, patchProp: (node, key, previous, value) => { node.props[key] = value; if (key === 'value') node.value = value },
    insert(node, parent, anchor) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; if (index < 0) parent.children.push(node); else parent.children.splice(index, 0, node) },
    remove(node) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1) },
  })
  const app = renderer.createApp({ render: () => h(Chat, { ref: child, friend: state.friend }) }); app.mount(root)
  return { app, state, all, child, input: () => all().find(node => node.tag === 'textarea') }
}

test('friend dialog protects IME, prevents overlapping sends, stops streaming and isolates drafts by friend', async () => {
  const saved = { fetch: globalThis.fetch, localStorage: globalThis.localStorage, document: globalThis.document, requestAnimationFrame: globalThis.requestAnimationFrame, cancelAnimationFrame: globalThis.cancelAnimationFrame }
  globalThis.document = { activeElement: null }
  globalThis.localStorage = { getItem: () => null, setItem() {} }
  globalThis.requestAnimationFrame = fn => setTimeout(fn, 1); globalThis.cancelAnimationFrame = clearTimeout
  globalThis.__musicUser = { id: 7, username: '测试用户', accessToken: 'test' }
  globalThis.__musicApi = { async get() { return { data: { result: 'success', messages: [], has_more: false } } } }
  let calls = 0, wire, signal
  globalThis.fetch = async (url, options) => {
    calls++; signal = options.signal
    assert.equal(JSON.parse(options.body).voice_enabled, false)
    const stream = new ReadableStream({ start(c) { wire = c; signal.addEventListener('abort', () => c.error(new DOMException('aborted', 'AbortError')), { once: true }) } })
    return new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } })
  }
  const view = mount()
  try {
    await view.child.value.showModal(); await settle()
    view.input().props['onUpdate:modelValue']('你好'); await nextTick()
    view.input().props.onKeydown({ key: 'Enter', isComposing: true })
    assert.equal(calls, 0)
    const form = view.all().find(node => node.tag === 'form')
    const pending = form.props.onSubmit({ preventDefault() {} }); await settle()
    await form.props.onSubmit({ preventDefault() {} }); assert.equal(calls, 1)
    wire.enqueue(new TextEncoder().encode('data: {"content":"保留末尾"}\n\n')); await settle()
    view.all().find(node => node.tag === 'button' && node.text === '■ 停止生成').props.onClick()
    await pending; await settle()
    assert.equal(signal.aborted, true)
    assert.ok(view.all().some(node => node.text === '保留末尾'))
    view.input().props['onUpdate:modelValue']('好友一草稿'); await nextTick()
    view.all().find(node => node.tag === 'dialog').close()
    view.state.friend = { id: 2, character: { name: '好友二' } }; await nextTick(); await view.child.value.showModal(); await settle()
    assert.equal(view.input().value, '')
    view.all().find(node => node.tag === 'dialog').close()
    view.state.friend = { id: 1, character: { name: '好友一' } }; await nextTick(); await view.child.value.showModal(); await settle()
    assert.equal(view.input().value, '好友一草稿')
  } finally { view.app.unmount(); Object.assign(globalThis, saved) }
})
