import fs from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive, ref } from 'vue'

const code = compileScript(parse(fs.readFileSync(new URL('../src/components/character/chat_field/ChatField.vue', import.meta.url), 'utf8')).descriptor, { id: 'friend-chat-test', inlineTemplate: true }).content
  .replace(/from (["'])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import \{ useRouter \} from (["'])vue-router\1/, 'const useRouter = () => ({ push() {} })')
  .replace(/import Microphone from [^\n]+/, 'const Microphone = { render: () => null }')
const { default: Chat } = await import(`data:text/javascript,${encodeURIComponent(code)}`)
const settle = async () => { await new Promise(resolve => setTimeout(resolve, 10)); await nextTick() }

function mount(embedded=false) {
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
  const app = renderer.createApp({ render: () => h(Chat, { ref: child, friend: state.friend, embedded }) }); app.mount(root)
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

test('embedded conversations use no modal, isolate drafts and retain cached history when switching friends',async()=>{
  const saved={document:globalThis.document,localStorage:globalThis.localStorage,requestAnimationFrame:globalThis.requestAnimationFrame,cancelAnimationFrame:globalThis.cancelAnimationFrame}
  globalThis.document={activeElement:null};globalThis.localStorage={getItem:()=>null,setItem(){}}
  globalThis.requestAnimationFrame=fn=>setTimeout(fn,1);globalThis.cancelAnimationFrame=clearTimeout
  globalThis.__musicUser={id:7,username:'测试用户'}
  let reads=0
  globalThis.__musicApi={async get(url,options){reads++;return {data:{result:'success',messages:[{id:options.params.friend_id,user_message:'问题',output:`好友${options.params.friend_id}的回答`}],has_more:false}}}}
  const view=mount(true)
  try {
    await settle();assert.equal(view.all().some(node=>node.tag==='dialog'),false);assert.equal(reads,1)
    view.input().props['onUpdate:modelValue']('第一位草稿');await nextTick()
    view.state.friend={id:2,character:{name:'好友二'}};await settle();assert.equal(view.input().value,'');assert.equal(reads,2)
    view.state.friend={id:1,character:{name:'好友一'}};await settle()
    assert.equal(view.input().value,'第一位草稿');assert.equal(reads,2)
    assert.ok(view.all().some(node=>node.text==='好友1的回答'))
    await view.all().find(node=>node.props?.['aria-label']==='刷新聊天记录').props.onClick();await settle();assert.equal(reads,3)
  } finally {view.app.unmount();Object.assign(globalThis,saved)}
})

test('quickly switching away from unfinished history cannot cache an empty conversation or restore a stale read',async()=>{
  const saved={document:globalThis.document,localStorage:globalThis.localStorage,requestAnimationFrame:globalThis.requestAnimationFrame,cancelAnimationFrame:globalThis.cancelAnimationFrame}
  globalThis.document={activeElement:null};globalThis.localStorage={getItem:()=>null,setItem(){}}
  globalThis.requestAnimationFrame=fn=>setTimeout(fn,1);globalThis.cancelAnimationFrame=clearTimeout
  globalThis.__musicUser={id:7,username:'测试用户'}
  let finish,reads=0
  const old=new Promise(resolve=>finish=resolve)
  globalThis.__musicApi={async get(url,options){reads++;if(reads===1)return old;return {data:{result:'success',messages:[],has_more:false}}}}
  const view=mount(true)
  try {
    await settle();view.state.friend={id:2,character:{name:'好友二'}};await settle()
    finish({data:{result:'success',messages:[{id:123,user_message:'过时问题',output:'不应覆盖新窗口'}],has_more:false}});await settle()
    assert.equal(view.all().some(node=>node.text==='不应覆盖新窗口'),false)
    view.state.friend={id:1,character:{name:'好友一'}};await settle();assert.equal(reads,3)
  } finally {view.app.unmount();Object.assign(globalThis,saved)}
})

test('streamed voice reply has a waveform control and pauses without stopping the text conversation',async()=>{
  const saved={Audio:globalThis.Audio,fetch:globalThis.fetch,document:globalThis.document,localStorage:globalThis.localStorage,requestAnimationFrame:globalThis.requestAnimationFrame,cancelAnimationFrame:globalThis.cancelAnimationFrame}
  globalThis.document={activeElement:null};globalThis.localStorage={getItem:key=>key==='friend-voice-enabled'?'true':null,setItem(){}}
  globalThis.requestAnimationFrame=fn=>setTimeout(fn,1);globalThis.cancelAnimationFrame=clearTimeout
  let media
  globalThis.Audio=class {constructor(){media=this;this.events={};this.paused=true;this.currentTime=1;this.duration=5}addEventListener(k,fn){this.events[k]=fn}play(){this.paused=false;this.events.playing?.();return Promise.resolve()}pause(){this.paused=true;this.events.pause?.()}removeAttribute(){}load(){}}
  globalThis.__musicUser={id:7,username:'测试用户',accessToken:'test'}
  globalThis.__musicApi={async get(){return {data:{result:'success',messages:[],has_more:false}}}}
  globalThis.fetch=async(url,options)=>{
    assert.equal(JSON.parse(options.body).voice_enabled,true)
    return new Response(`data: ${JSON.stringify({content:'你好，很高兴见到你',audio:btoa('synthetic-audio')})}\n\ndata: [DONE]\n\n`,{headers:{'Content-Type':'text/event-stream'}})
  }
  const view=mount(true)
  try {
    await settle();view.input().props['onUpdate:modelValue']('你好');await nextTick()
    await view.all().find(n=>n.tag==='form').props.onSubmit({preventDefault(){}});await settle()
    assert.ok(view.all().some(n=>n.text==='你好，很高兴见到你'))
    const pause=view.all().find(n=>n.props?.['aria-label']==='暂停语音回复');assert.ok(pause);pause.props.onClick();await settle()
    assert.equal(media.paused,true);assert.ok(view.all().find(n=>n.props?.['aria-label']==='播放语音回复'))
    view.state.friend={id:2,character:{name:'好友二'}};await settle();assert.equal(view.all().some(n=>n.props?.['aria-label']==='播放语音回复'),false)
  } finally {view.app.unmount();Object.assign(globalThis,saved)}
})
