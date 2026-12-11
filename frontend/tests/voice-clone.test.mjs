import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import {parse,compileScript} from '@vue/compiler-sfc'
import {createRenderer,h,nextTick} from 'vue'

const navigatorDescriptor=Object.getOwnPropertyDescriptor(globalThis,'navigator')
globalThis.document={activeElement:null}
globalThis.window={setInterval,clearInterval,MediaRecorder:class {static isTypeSupported(){return true}}}
globalThis.__musicUser={id:1,username:'小明'}
const source=readFileSync(new URL('../src/views/create/character/components/voicerecorder/VoiceRecorder.vue',import.meta.url),'utf8')
const code=compileScript(parse(source).descriptor,{id:'voice-test',inlineTemplate:true}).content.replace(/from (["'])vue\1/g,`from ${JSON.stringify(import.meta.resolve('vue'))}`)
const VoiceRecorder=(await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
const tick=async()=>{await new Promise(resolve=>setTimeout(resolve,5));await nextTick()}
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no});return {promise,resolve,reject}}
test.after(()=>{if(navigatorDescriptor)Object.defineProperty(globalThis,'navigator',navigatorDescriptor)})

function mount(){
  const root={children:[]},events=[]
  const renderer=createRenderer({createElement:tag=>({tag,props:{},children:[],value:'',addEventListener(){},removeEventListener(){}}),createText:text=>({text}),createComment:text=>({text}),
    setText:(node,text)=>node.text=text,setElementText:(node,text)=>node.text=text,
    parentNode:node=>node.parent,nextSibling:node=>node.parent?.children[node.parent.children.indexOf(node)+1]||null,
    patchProp(node,key,previous,value){node.props[key]=value;if(key==='value')node.value=value},
    insert(node,parent,anchor){if(node.parent)node.parent.children.splice(node.parent.children.indexOf(node),1);node.parent=parent;const index=anchor?parent.children.indexOf(anchor):-1;if(index<0)parent.children.push(node);else parent.children.splice(index,0,node)},
    remove(node){if(node.parent)node.parent.children.splice(node.parent.children.indexOf(node),1)},
  })
  const app=renderer.createApp({render:()=>h(VoiceRecorder,{onSuccess:voice=>events.push(voice)})});app.mount(root)
  const all=(node=root)=>[node,...(node.children||[]).flatMap(all)]
  const text=node=>(node.text||'')+(node.children||[]).map(text).join('')
  return {app,events,all,button:name=>all().find(node=>node.tag==='button'&&text(node).trim()===name),
    async select(file=new File(['small valid compressed fixture'],'声音.webm',{type:'audio/webm'})) {all().find(node=>node.tag==='input'&&node.props.type==='file').props.onChange({target:{files:[file]}});await tick()},
    metadata(seconds){const audio=all().find(node=>node.tag==='audio');audio.props.onLoadedmetadata({target:{src:audio.props.src,duration:seconds}})},
  }
}

test('voice cloning accepts small compressed files, preserves Chinese names and prevents duplicate uploads',async()=>{
  const pending=deferred();let posts=0,body
  globalThis.__musicApi={post(url,data){assert.equal(url,'/api/create/character/voice/clone_voice/');posts++;body=data;return pending.promise}}
  const view=mount()
  try {
    await view.select();view.metadata(12)
    const button=view.button('上传并生成音色'),request=button.props.onClick();button.props.onClick();await tick()
    assert.equal(posts,1);assert.equal(body.get('name'),'小明音色');assert.equal(body.get('audio').name,'声音.webm')
    pending.resolve({data:{result:'success',voice:{id:8,name:'小明音色'}}});await request;await tick()
    assert.equal(view.events.length,1);assert.equal(view.events[0].id,8)
  } finally {view.app.unmount()}
})

test('provider diagnostics remain visible and a rejected clone keeps the sample for an explicit retry',async()=>{
  let posts=0
  globalThis.__musicApi={async post(){posts++;throw {response:{status:502,data:{result:'语音服务未授权（AccessDenied）',request_id:'req-fixture'}}}}}
  const view=mount()
  try {
    await view.select();view.metadata(15);await view.button('上传并生成音色').props.onClick();await tick()
    assert.equal(posts,1);assert.ok(view.all().some(node=>node.props?.role==='alert'&&node.text.includes('未授权')))
    assert.ok(view.all().some(node=>node.text?.includes('req-fixture')));assert.ok(view.all().some(node=>node.tag==='audio'))
    assert.equal(view.events.length,0)
  } finally {view.app.unmount()}
})

test('known short recordings are rejected before upload and leaving aborts a pending upload',async()=>{
  let posts=0,signal;const pending=deferred()
  globalThis.__musicApi={post(url,body,options){posts++;signal=options.signal;return pending.promise}}
  const view=mount()
  await view.select();view.metadata(3);await view.button('上传并生成音色').props.onClick();await tick()
  assert.equal(posts,0)
  view.metadata(12);const request=view.button('上传并生成音色').props.onClick();await tick()
  view.app.unmount();assert.equal(signal.aborted,true)
  pending.resolve({data:{result:'success',voice:{id:9,name:'迟到结果'}}});await request
  assert.equal(view.events.length,0)
})

test('microphone permission completing after leaving releases its stream',async()=>{
  const permission=deferred();let stopped=0
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{mediaDevices:{getUserMedia:()=>permission.promise}}})
  const view=mount(),request=view.button('开始录音').props.onClick()
  await tick();view.app.unmount()
  permission.resolve({getTracks:()=>[{stop(){stopped++}}]});await request
  assert.equal(stopped,1)
})

test('a five minute recording can upload a selected sample offset, while overlong audio is blocked',async()=>{
  let posts=0,body
  globalThis.__musicApi={async post(url,data){posts++;body=data;return {data:{result:'success',voice:{id:10,name:'长录音音色'},audio_duration:300,sample_start:90,sample_duration:30}}}}
  const view=mount()
  try {
    await view.select();view.metadata(300);await tick()
    const start=view.all().find(node=>node.props?.['aria-label']==='克隆片段起点')
    start.props['onUpdate:modelValue'](90);await tick()
    await view.button('上传并生成音色').props.onClick();await tick()
    assert.equal(posts,1);assert.equal(body.get('sample_start'),'90');assert.equal(view.events.length,1)
    await view.button('再创建一个').props.onClick();await view.select();view.metadata(301)
    await view.button('上传并生成音色').props.onClick();assert.equal(posts,1)
  } finally {view.app.unmount()}
})
