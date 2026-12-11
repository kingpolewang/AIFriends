import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, reactive, nextTick } from 'vue'
import { parseLyrics, activeLyricIndex, stageVideoUrl } from '../src/js/utils/music_stage.js'

test('LRC handles multiple timestamps, offset, metadata and seeks; plain text stays untimed', () => {
  const lines = parseLyrics('[ar:测试]\n[00:02.50][01:03]第二句\n[offset:-500]\n[00:01]第一句')
  assert.deepEqual(lines, [{time:.5,text:'第一句'}, {time:2,text:'第二句'}, {time:62.5,text:'第二句'}])
  assert.equal(activeLyricIndex(lines, .2), -1)
  assert.equal(activeLyricIndex(lines, 2), 1)
  assert.equal(activeLyricIndex(lines, 1), 0)
  assert.deepEqual(parseLyrics('一句歌词\n另一句'), [{time:null,text:'一句歌词'}, {time:null,text:'另一句'}])
  assert.equal(activeLyricIndex(parseLyrics('歌词'), 100), -1)
  for (const value of ['javascript:alert(1)', 'data:text/html,test', 'https://user:key@example.com/v.mp4', 'bad']) assert.equal(stageVideoUrl(value), '')
  assert.equal(stageVideoUrl(' https://example.com/video.m3u8 '), 'https://example.com/video.m3u8')
})

const storage = new Map(), properties = new Map(), listeners = new Map(), attached = [], revoked = []
globalThis.localStorage = {getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)}
globalThis.document = {activeElement:null}
globalThis.window = {addEventListener:(key,fn)=>listeners.set(key,fn),removeEventListener:key=>listeners.delete(key)}
globalThis.__stageController = {destroy(){},async attach(media,url){attached.push(url);media.src=url}}
const site = {style:{setProperty:(key,value)=>properties.set(key,value),removeProperty:key=>properties.delete(key)}}
let observer
globalThis.ResizeObserver = class { constructor(fn){observer=this;this.callback=fn} observe(){} disconnect(){} }
function mount(Component) {
  const root = {children:[]}
  const renderer = createRenderer({createElement:tag=>({tag,style:{},classList:{add(){},remove(){}},addEventListener(){},removeEventListener(){},props:{},children:[],offsetTop:0,clientHeight:80,paused:true,play(){this.paused=false;return Promise.resolve()},pause(){this.paused=true},closest:()=>site,getBoundingClientRect:()=>({height:164}),scrollTo(options){this.scrollTop=options.top},querySelector(){const find=node=>node.props?.['aria-current']==='true'?node:(node.children||[]).map(find).find(Boolean);return find(this)}}),createText:text=>({text}),createComment:text=>({text}),setText:(node,text)=>node.text=text,setElementText:(node,text)=>node.text=text,parentNode:node=>node.parent,nextSibling:node=>node?.parent?.children[node.parent.children.indexOf(node)+1] || null,
    patchProp(node,key,old,value){node.props[key]=value},insert(node,parent,anchor){if(node.parent)node.parent.children.splice(node.parent.children.indexOf(node),1);node.parent=parent;const i=anchor?parent.children.indexOf(anchor):-1;if(i<0)parent.children.push(node);else parent.children.splice(i,0,node)},remove(node){if(node?.parent)node.parent.children.splice(node.parent.children.indexOf(node),1)},
  })
  const app=renderer.createApp(Component);app.component('RouterLink',{render(){return h('a',{},this.$slots.default?.())}});app.mount(root)
  const all=(node=root)=>[node,...(node.children||[]).flatMap(all)]
  return {app,all,button:label=>all().find(node=>node.tag==='button'&&(node.props?.['aria-label']===label || node.text===label || node.children?.some(child=>child.text===label)))}
}
async function load(name) {
  const code=compileScript(parse(readFileSync(new URL(`../src/components/music/${name}.vue`,import.meta.url),'utf8')).descriptor,{id:name,inlineTemplate:true}).content
    .replace(/from (['"])vue\1/g,`from ${JSON.stringify(import.meta.resolve('vue'))}`)
    .replace(/import \{ useMusicStore \} from [^\n]+/,'const useMusicStore=()=>globalThis.__stageMusic')
    .replace(/import (SleepTimer|PlaybackMode|MusicStage) from [^\n]+/g,'const $1={render:()=>null}')
    .replace(/import \{ createVideoSourceController \} from [^\n]+/,'const createVideoSourceController=()=>globalThis.__stageController')
  return (await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
}
const settle=async()=>{await nextTick();await new Promise(resolve=>setTimeout(resolve,5));await nextTick()}
const Stage=await load('MusicStage'),Player=await load('MusicPlayer')
function music(){return reactive({current:{id:1,title:'星河',lyrics:'[00:00]第一句\n[00:05]第二句'},progress:6,isPlaying:false,mediaUrl:v=>v,seek(value){this.progress=value},toggleDetails(){this.showDetails=!this.showDetails},queue:[],formatTime:()=>'',showDetails:false})}

test('stage applies and remembers safe video URLs per song, supports lyric seek and cleans local URLs',async()=>{
  globalThis.__stageMusic=music();storage.clear();attached.length=0
  const oldCreate=URL.createObjectURL,oldRevoke=URL.revokeObjectURL
  URL.createObjectURL=()=> 'blob:local-video';URL.revokeObjectURL=value=>revoked.push(value)
  const view=mount(Stage)
  try {
    await settle();view.button('第二句').props.onClick();assert.equal(globalThis.__stageMusic.progress,5)
    view.button('＋ 视频背景').props.onClick();await settle()
    const input=view.all().find(node=>node.props?.id==='stage-video-url')
    input.props['onUpdate:modelValue']('https://example.com/bg.webm')
    view.all().find(node=>node.tag==='form').props.onSubmit({preventDefault(){}});await settle()
    assert.deepEqual(attached,['https://example.com/bg.webm']);assert.equal(storage.get('music-stage-video-1'),'https://example.com/bg.webm')
    globalThis.__stageMusic.isPlaying=true;await settle();assert.equal(view.all().find(node=>node.tag==='video').paused,false)
    globalThis.__stageMusic.isPlaying=false;await settle();assert.equal(view.all().find(node=>node.tag==='video').paused,true)
    view.all().find(node=>node.props?.type==='file').props.onChange({target:{files:[{name:'local.webm',type:'video/webm'}],value:'x'}});await settle()
    assert.equal(attached.at(-1),'blob:local-video')
    globalThis.__stageMusic.current={id:2,title:'下一首'};await settle();assert.ok(revoked.includes('blob:local-video'));assert.equal(view.all().some(node=>node.tag==='video'),false)
  } finally {view.app.unmount();URL.createObjectURL=oldCreate;URL.revokeObjectURL=oldRevoke}
})

test('dock follows measured height, resets when closed and stage toggle leaves playback state untouched',async()=>{
  globalThis.__stageMusic=music();properties.clear();storage.clear()
  const view=mount(Player)
  try {
    await settle();observer.callback();assert.equal(properties.get('--music-dock-height'),'164px')
    globalThis.__stageMusic.showDetails=true;await settle();assert.equal(view.all().some(node=>String(node.props?.class || '').split(' ').includes('music-player-track')),false)
    const expanded=()=>view.all().find(node=>String(node.props?.class || '').split(' ').includes('music-player-shell-expanded'))
    assert.equal(String(expanded().props.class).includes('chrome-visible'),false)
    expanded().props.onPointerdownCapture({pointerType:'touch'});await settle()
    assert.equal(String(expanded().props.class).includes('chrome-visible'),true)
    assert.ok(view.button('✧ 沉浸舞台 · 已开启'));view.button('✧ 沉浸舞台 · 已开启').props.onClick();await settle();assert.equal(storage.get('music-immersive'),'false');assert.equal(globalThis.__stageMusic.progress,6)
    listeners.get('keydown')({key:'Escape'});await settle();assert.equal(globalThis.__stageMusic.showDetails,false)
    globalThis.__stageMusic.current=null;await settle();assert.equal(properties.get('--music-dock-height'),'0px')
  } finally {view.app.unmount()}
  assert.equal(properties.has('--music-dock-height'),false)
})


test('plain lyric list follows playback and omits decorative copy, metadata and dynamic mode',async()=>{
  globalThis.__stageMusic=music();globalThis.__stageMusic.duration=10;Object.assign(globalThis.__stageMusic.current,{artist:'隐藏歌手',uploader:{username:'隐藏上传者'}})
  const view=mount(Stage)
  const current=()=>view.all().find(node=>node.tag==='button'&&node.props?.['aria-current']==='true')
  try {
    await settle();assert.equal(view.all().some(node=>node.props?.['aria-label']==='动态歌词'),false);assert.equal(view.button('切换歌词展示方式'),undefined);assert.equal(current().props['aria-label'],'第二句');const text=view.all().map(node=>node.text || '').join(' ');for(const value of ['星河','隐藏歌手','隐藏上传者','IMMERSIVE','随音乐自在环绕','移动鼠标'])assert.equal(text.includes(value),false)
    globalThis.__stageMusic.progress=2;await settle();assert.equal(current().props['aria-label'],'第一句');const list=view.all().find(node=>node.props?.['aria-label']==='歌词');list.clientHeight=200;list.offsetTop=120;view.button('第二句').offsetTop=500;globalThis.__stageMusic.progress=6;await settle();assert.equal(list.scrollTop,440)
    globalThis.__stageMusic.current.lyrics='纯文本歌词';await settle();assert.equal(current(),undefined)
  } finally {view.app.unmount()}
})

test('lyrics panel can hide and restore without changing playback and keeps its preference on reopen',async()=>{
  storage.clear();globalThis.__stageMusic=music()
  let view=mount(Stage)
  try {
    await settle();assert.ok(view.button('第二句'))
    view.button('隐藏歌词').props.onClick();await settle()
    assert.equal(view.button('第二句'),undefined)
    assert.equal(storage.get('music-lyrics-visible'),'false')
    assert.equal(globalThis.__stageMusic.progress,6)
    assert.ok(view.all().some(node=>String(node.props?.class).split(' ').includes('lyrics-hidden')))
    view.app.unmount();view=mount(Stage);await settle();assert.equal(view.button('第二句'),undefined)
    view.button('显示歌词').props.onClick();await settle();assert.ok(view.button('第二句'))
    assert.equal(storage.get('music-lyrics-visible'),'true')
  } finally {view.app.unmount();storage.clear()}
})
