import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, ref } from 'vue'
import { cinemaPosition, mergeCinemaMessages, isPlaybackPage } from '../src/js/utils/cinema_sync.js'

const original = { storage:globalThis.localStorage, window:globalThis.window, document:globalThis.document }
const storage = new Map()
globalThis.localStorage = { getItem:key=>storage.get(key) || null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key) }
globalThis.window = { addEventListener(){},removeEventListener(){},location:{origin:'https://site.example'} }
globalThis.document = { hidden:false,activeElement:null }
globalThis.__musicUser = { id:1,isLogin:()=>true }
globalThis.__contentRouter = { async push(value) { globalThis.__navigated=value },async replace() {} }
globalThis.__contentRoute = { query:{} }
globalThis.__contentMusic = { pause(){},listeningRoom:null }
test.after(()=>{globalThis.localStorage=original.storage;globalThis.window=original.window;globalThis.document=original.document})

async function load(path) {
  let code=compileScript(parse(readFileSync(new URL(path,import.meta.url),'utf8')).descriptor,{id:path,inlineTemplate:true}).content
    .replace(/from (["'])vue\1/g,`from ${JSON.stringify(import.meta.resolve('vue'))}`)
    .replace(/import \{[^}]+\} from ['"]vue-router['"]/g,'const useRoute = () => globalThis.__contentRoute, useRouter = () => globalThis.__contentRouter, onBeforeRouteLeave = () => {}')
    .replace(/import \{ useMusicStore \} from [^\n]+/,'const useMusicStore = () => globalThis.__contentMusic')
    .replace(/import ImageUrlInput from [^\n]+/,'const ImageUrlInput = {render:()=>null}')
    .replace(/import CollapsiblePanel from [^\n]+/,`const CollapsiblePanel = { setup(props,{slots}) { return () => globalThis.__contentH('div',{},slots.default?.()) } }`)
    .replace(/import MarkdownComposer from [^\n]+/,`const MarkdownComposer = { props:['modelValue'], emits:['update:modelValue'], setup(props,{emit}) { return () => _h('textarea', {'aria-label':'test-body', value:props.modelValue, onInput:event=>emit('update:modelValue',event.target.value)}) } }; const _h = globalThis.__contentH`)
  return (await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
}
globalThis.__contentH=h
const BlogCreate=await load('../src/views/blog/BlogCreate.vue'), Cinema=await load('../src/views/cinema/CinemaIndex.vue')
const settle=async()=>{await new Promise(resolve=>setTimeout(resolve,10));await nextTick()}
const deferred=()=>{let resolve;const promise=new Promise(done=>resolve=done);return {promise,resolve}}

function mount(Component) {
  const root={children:[]}, instance=ref(null)
  const renderer=createRenderer({
    createElement:tag=>({tag,props:{},style:{},children:[],options:[],value:'',readyState:1,currentTime:0,duration:120,paused:true,
      addEventListener(){},removeEventListener(){},load(){},focus(){},pause(){this.paused=true},async play(){this.paused=false}}),
    createText:text=>({text}),createComment:text=>({text}),setText:(node,text)=>node.text=text,setElementText:(node,text)=>node.text=text,
    parentNode:node=>node.parent,nextSibling:node=>node.parent?.children[node.parent.children.indexOf(node)+1]||null,
    patchProp(node,key,previous,value){node.props[key]=value;if(key==='value')node.value=value},
    insert(node,parent,anchor){if(node.parent)node.parent.children.splice(node.parent.children.indexOf(node),1);node.parent=parent;const index=anchor?parent.children.indexOf(anchor):-1;if(index<0)parent.children.push(node);else parent.children.splice(index,0,node)},
    remove(node){if(node?.parent)node.parent.children.splice(node.parent.children.indexOf(node),1)},
  })
  const app=renderer.createApp({render:()=>h(Component,{ref:instance})});app.component('RouterLink',{render(){return h('a',{},this.$slots.default?.())}});app.mount(root)
  const all=(node=root)=>[node,...(node.children||[]).flatMap(item=>all(item))]
  const text=node=>`${node.text||''}${(node.children||[]).map(text).join('')}`
  return {app,all,button:label=>all().find(node=>node.tag==='button'&&text(node).trim()===label)}
}

test('blog has one publish action, validates empty fields, and sends tracked draft with article',async()=>{
  storage.clear();let body,posts=0
  globalThis.__musicApi={async post(url,data){assert.equal(url,'/api/blog/create/');body=data;posts++;return {data:{result:'success',blog_id:62}}}}
  const view=mount(BlogCreate)
  try {
    await view.button('发布文章').props.onClick();await nextTick();assert.equal(posts,0)
    assert.ok(view.all().some(node=>node.text==='请填写文章标题和正文后再发布'))
    view.all().find(node=>node.props?.['aria-label']==='文章标题').props['onUpdate:modelValue']('新文章')
    view.all().find(node=>node.props?.['aria-label']==='test-body').props.onInput({target:{value:'正文 $x^2$'}})
    await nextTick()
    assert.equal(view.all().filter(node=>node.tag==='button'&&node.text==='发布文章').length,1)
    await view.button('发布文章').props.onClick();await settle()
    assert.equal(posts,1);assert.equal(body.get('title'),'新文章');assert.equal(body.get('content'),'正文 $x^2$')
    assert.match(body.get('draft_id'),/^[a-f0-9-]{36}$/)
    assert.deepEqual(globalThis.__navigated,{name:'blog-detail',params:{blog_id:62}})
    assert.equal(storage.get('blog-compose-draft:1'),undefined)
  } finally {view.app.unmount()}
})

test('cinema clock respects speed and paused state; message polling deduplicates and stays bounded',()=>{
  assert.equal(cinemaPosition({position:10,is_playing:true,playback_rate:1.5},4,120),16)
  assert.equal(cinemaPosition({position:10,is_playing:false},4,120),10)
  assert.equal(cinemaPosition({position:119,is_playing:true},5,120),120)
  const rows=mergeCinemaMessages([{id:1,text:'a'},{id:2,text:'b'}],[{id:2,text:'updated'},{id:3,text:'c'}])
  assert.deepEqual(rows.map(row=>row.id),[1,2,3]);assert.equal(rows[1].text,'updated')
  assert.equal(mergeCinemaMessages([],Array.from({length:500},(_,id)=>({id}))).length,250)
  assert.equal(isPlaybackPage('https://zhuiying5.cc/play/episode.html'),true)
  assert.equal(isPlaybackPage('https://media.example/stream','page'),true)
  assert.equal(isPlaybackPage('https://media.example/a.m3u8'),false)
})

test('webpage sources are resolved before attachment and a late source cannot overwrite the next movie',async()=>{
  const resolving=deferred()
  const page={id:1,title:'网页电影',source:'https://zhuiying5.cc/play/fixture.html',source_type:'auto',is_public:true}
  const native={id:2,title:'原生电影',source:'https://media.example/current.webm',source_type:'native',is_public:true}
  globalThis.__musicApi={async get(url){
    if(url==='/api/cinema/movies/')return {data:{result:'success',movies:[page,native],has_more:false}}
    if(url==='/api/cinema/rooms/')return {data:{rooms:[]}}
    if(url==='/api/cinema/movies/1/playback/')return resolving.promise
    return {data:{movie:url.includes('/1/')?page:native,preference:{position:0,favorite:false}}}
  },async post(){return {data:{}}},async delete(){return {data:{}}}}
  const view=mount(Cinema)
  try {
    await settle()
    const cards=()=>view.all().filter(node=>node.tag==='button'&&node.props?.class?.includes('cinema-movie'))
    await cards()[0].props.onClick();await settle()
    assert.notEqual(view.all().find(node=>node.tag==='video').src,page.source)
    assert.ok(view.all().some(node=>node.text==='正在获取播放地址'))
    await cards()[1].props.onClick();await settle()
    resolving.resolve({data:{playback:{source:'https://media.example/stale.webm',source_type:'native'}}});await settle()
    assert.equal(view.all().find(node=>node.tag==='video').src,native.source)
  } finally {view.app.unmount()}
})

test('room chat works before selecting a movie, protects IME and keeps edits while a send is pending',async()=>{
  const delivery=deferred();let sends=0
  const state={id:7,name:'聊天房间',owner_id:1,revision:1,movie:null,movie_id:null,position:0,is_playing:false,playback_rate:1,can_control:true}
  const saved={id:1,text:'第一句',username:'我',user_id:1,created_at:'2026-10-26T12:00:00Z'}
  globalThis.__musicApi={async get(url){
    if(url==='/api/cinema/movies/')return {data:{result:'success',movies:[],has_more:false}}
    if(url==='/api/cinema/rooms/')return {data:{rooms:[{id:7,name:'聊天房间',owner_id:1}]}}
    return {data:{state,messages:sends?[saved]:[],members:[]}}
  },async post(url){if(url.endsWith('/messages/')){sends++;return delivery.promise}return {data:{state}}},async delete(){return {data:{}}}}
  const view=mount(Cinema)
  try {
    await settle();await view.button('加入').props.onClick();await settle()
    assert.ok(view.all().some(node=>node.props?.role==='log'));assert.equal(view.all().find(node=>node.tag==='video'),undefined)
    const input=view.all().find(node=>node.props?.['aria-label']==='观影聊天消息')
    input.props['onUpdate:modelValue']('第一句');await settle()
    input.props.onKeydown({key:'Enter',isComposing:true,preventDefault(){}});assert.equal(sends,0)
    const form=view.all().find(node=>node.props?.class==='cinema-chat-composer')
    const pending=form.props.onSubmit({preventDefault(){}});await settle()
    input.props['onUpdate:modelValue']('下一句正在编辑');input.props.onInput();await settle()
    delivery.resolve({data:{message:saved}});await pending;await settle()
    assert.equal(input.props['onUpdate:modelValue'] instanceof Function,true)
    assert.equal(input.value,'下一句正在编辑')
    assert.equal(view.all().filter(node=>node.props?.class?.includes('cinema-message ') || node.props?.class==='cinema-message').length,1)
    await view.button('收起').props.onClick();await settle();assert.ok(view.button('展开聊天'))
  } finally {view.app.unmount()}
})

test('incoming chat preserves history scroll and exposes unread messages until requested',async()=>{
  const previousInterval=globalThis.setInterval;let tick,polls=0
  globalThis.setInterval=callback=>{tick=callback;return 0}
  const state={id:7,name:'聊天室',owner_id:1,revision:1,movie:null,position:0,is_playing:false,playback_rate:1,can_control:true}
  globalThis.__musicApi={async get(url){
    if(url==='/api/cinema/movies/')return {data:{result:'success',movies:[],has_more:false}}
    if(url==='/api/cinema/rooms/')return {data:{rooms:[{id:7,name:'聊天室',owner_id:1}]}}
    polls++;return {data:{state,messages:polls>1?[{id:5,text:'新的观点',user_id:2,username:'同伴'}]:[],members:[]}}
  },async post(){return {data:{state}}},async delete(){return {data:{}}}}
  const view=mount(Cinema);globalThis.setInterval=previousInterval
  try {
    await settle();await view.button('加入').props.onClick();await settle()
    const log=view.all().find(node=>node.props?.role==='log');log.scrollHeight=500;log.clientHeight=100;log.scrollTop=10;log.props.onScrollPassive()
    tick();await settle()
    assert.equal(log.scrollTop,10);assert.ok(view.button('1 条新消息 ↓'))
    await view.button('1 条新消息 ↓').props.onClick();await settle();assert.equal(log.scrollTop,500)
  } finally {view.app.unmount();globalThis.setInterval=previousInterval}
})

test('cinema late solo-video read cannot overwrite a joined room and late polling cannot restore a left room',async()=>{
  const detail=deferred(), stale=deferred()
  const movie={id:1,title:'旧电影',source:'https://media.example/old.mp4',category:'电影',is_public:true,can_edit:true}
  const shared={...movie,id:2,title:'共同电影',source:'https://media.example/shared.mp4'}
  const state={id:7,name:'观影房',owner_id:1,revision:1,movie:shared,position:20,is_playing:false,playback_rate:1,can_control:true}
  let polls=0
  globalThis.__musicApi={
    async get(url){
      if(url==='/api/cinema/movies/')return {data:{result:'success',movies:[movie],has_more:false}}
      if(url==='/api/cinema/movies/1/')return detail.promise
      if(url==='/api/cinema/rooms/')return {data:{rooms:[{id:7,name:'观影房',owner_id:1,online_count:1}]}}
      if(url==='/api/cinema/rooms/7/'){polls++;if(polls>1)return stale.promise;return {data:{state,messages:[],members:[]}}}
      throw new Error(`Unexpected read ${url}`)
    },
    async post(url){assert.equal(url,'/api/cinema/rooms/7/join/');return {data:{state}}},async delete(){return {data:{result:'success'}}},
  }
  const view=mount(Cinema)
  try {
    await settle()
    const card=view.all().find(node=>node.tag==='button'&&node.props?.class?.includes('cinema-movie'))
    const selecting=card.props.onClick()
    await view.button('加入').props.onClick();await settle()
    detail.resolve({data:{movie,preference:{position:0,favorite:false}}});await selecting;await settle()
    assert.equal(view.all().find(node=>node.tag==='video').src,shared.source)
    await new Promise(resolve=>setTimeout(resolve,1010)); assert.equal(polls,2)
    await view.button('离开房间').props.onClick();await settle()
    stale.resolve({data:{state,messages:[],members:[]}})
    assert.equal(view.button('离开房间'),undefined)
  } finally {view.app.unmount()}
})

test('cinema ignores an older poll after a control response and keeps video on partial state polls',async()=>{
  const savedInterval=globalThis.setInterval, oldPoll=deferred()
  let tick, polls=0
  globalThis.setInterval=callback=>{tick=callback;return 0}
  const movie={id:2,title:'共同电影',source:'https://media.example/shared.mp4',duration:120,is_public:true}
  const initial={id:7,name:'观影房',owner_id:1,revision:1,movie,movie_id:2,position:20,is_playing:false,playback_rate:1,can_control:true}
  const updated={...initial,revision:2,position:40,is_playing:true}
  const partial={...updated};delete partial.movie
  globalThis.__musicApi={
    async get(url){
      if(url==='/api/cinema/movies/')return {data:{result:'success',movies:[],has_more:false}}
      if(url==='/api/cinema/rooms/')return {data:{rooms:[{id:7,name:'观影房',owner_id:1}]}}
      polls++;if(polls===2)return oldPoll.promise
      return {data:{state:polls===1?initial:partial,messages:[],members:[]}}
    },
    async post(url){return {data:{state:url.endsWith('/control/')?updated:initial}}},async delete(){return {data:{result:'success'}}},
  }
  const view=mount(Cinema);globalThis.setInterval=savedInterval
  try {
    await settle();await view.button('加入').props.onClick();await settle()
    tick();await settle();assert.equal(polls,2)
    await view.button('播放').props.onClick();await settle()
    oldPoll.resolve({data:{state:initial,messages:[],members:[]}});await settle()
    assert.equal(view.all().find(node=>node.tag==='video').paused,false)
    tick();await settle()
    assert.equal(view.all().find(node=>node.tag==='video').src,movie.source)
  } finally {view.app.unmount();globalThis.setInterval=savedInterval}
})
