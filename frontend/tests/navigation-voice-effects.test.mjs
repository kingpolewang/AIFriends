import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {compileScript,parse} from '@vue/compiler-sfc'
import {createRenderer,h,nextTick,reactive} from 'vue'
import {createFriendAudio} from '../src/js/utils/friend_audio.js'
import {createStageEffects} from '../src/js/utils/stage_effects.js'

test('voice waveform follows playback and real analyser levels; pause, resume and cleanup release resources',()=>{
  const old={Audio:globalThis.Audio,AudioContext:globalThis.AudioContext,create:URL.createObjectURL,revoke:URL.revokeObjectURL}
  let media,closed=0,revoked=0
  globalThis.Audio=class {constructor(){media=this;this.events={};this.paused=true;this.currentTime=2;this.duration=8}addEventListener(name,fn){this.events[name]=fn}play(){this.paused=false;this.events.playing?.();return Promise.resolve()}pause(){this.paused=true;this.events.pause?.()}removeAttribute(){}load(){}}
  globalThis.AudioContext=class {constructor(){this.destination={}}createAnalyser(){return {frequencyBinCount:64,connect(){},disconnect(){},getByteFrequencyData(data){data.fill(128)}}}createMediaElementSource(){return {connect(){},disconnect(){}}}resume(){return Promise.resolve()}close(){closed++;return Promise.resolve()}}
  URL.createObjectURL=()=> 'blob:voice';URL.revokeObjectURL=()=>revoked++
  const states=[],errors=[],audio=createFriendAudio(v=>errors.push(v),v=>states.push(v))
  try {
    audio.start();assert.equal(states.at(-1).status,'buffering');assert.equal(states.at(-1).available,false)
    audio.push(btoa('audio'));audio.finish();assert.equal(states.at(-1).status,'playing');assert.equal(states.at(-1).levels.length,24);assert.ok(states.at(-1).levels[0]>.5)
    audio.toggle();assert.equal(media.paused,true);assert.equal(states.at(-1).status,'paused')
    audio.toggle();assert.equal(media.paused,false);assert.equal(states.at(-1).position,2)
    audio.stop();assert.equal(states.at(-1).status,'idle');assert.equal(closed,1);assert.equal(revoked,1);assert.deepEqual(errors,[])
    media.events.playing();assert.equal(states.at(-1).status,'idle')
  } finally {audio.stop();Object.assign(globalThis,{Audio:old.Audio,AudioContext:old.AudioContext});URL.createObjectURL=old.create;URL.revokeObjectURL=old.revoke}
})

test('stage renderer stops on pause, hidden tabs and reduced motion, and cleans listeners',()=>{
  const events=new Map(),raf=new Map(),reduced={matches:false,addEventListener(k,fn){events.set('reduce',fn)},removeEventListener(){events.delete('reduce')}}
  const old={window:globalThis.window,document:globalThis.document,requestAnimationFrame:globalThis.requestAnimationFrame,cancelAnimationFrame:globalThis.cancelAnimationFrame,getComputedStyle:globalThis.getComputedStyle}
  let next=0,draws=0
  globalThis.window={matchMedia:()=>reduced};globalThis.document={hidden:false,addEventListener:(k,v)=>events.set(k,v),removeEventListener:k=>events.delete(k)}
  globalThis.requestAnimationFrame=fn=>{raf.set(++next,fn);return next};globalThis.cancelAnimationFrame=id=>raf.delete(id);globalThis.getComputedStyle=()=>({getPropertyValue:()=> '#abcdef'})
  const host={getBoundingClientRect:()=>({width:800,height:600}),addEventListener:(k,v)=>events.set(k,v),removeEventListener:k=>events.delete(k)}
  const context={setTransform(){},clearRect(){draws++},beginPath(){},arc(){},fill(){},moveTo(){},lineTo(){},stroke(){}}
  const fx=createStageEffects({parentElement:host,getContext:()=>context})
  try {
    fx.setActive(true);assert.equal(raf.size,1)
    const [id,fn]=[...raf][0];raf.delete(id);fn(100);assert.ok(draws>0)
    fx.setActive(false);assert.equal(raf.size,0)
    // Controls retain their own actions; blank-stage clicks also work while music is paused.
    events.get('click')({clientX:120,clientY:140,target:{closest:()=>true}});assert.equal(raf.size,0)
    events.get('pointermove')({clientX:300,clientY:200})
    events.get('click')({clientX:120,clientY:140,target:{closest:()=>false}});assert.equal(raf.size,1)
    const [burstId,burstFrame]=[...raf][0];raf.delete(burstId);burstFrame(performance.now()+1300);assert.equal(raf.size,0)
    fx.setInteractive(false);events.get('click')({clientX:120,clientY:140});assert.equal(raf.size,0)
    fx.setInteractive(true)
    fx.setActive(true);globalThis.document.hidden=true;events.get('visibilitychange')();assert.equal(raf.size,0)
    globalThis.document.hidden=false;events.get('visibilitychange')();assert.equal(raf.size,1)
    reduced.matches=true;events.get('reduce')();assert.equal(raf.size,0)
    fx.destroy();assert.equal(events.size,0)
  } finally {fx.destroy();Object.assign(globalThis,old)}
})

const code=compileScript(parse(readFileSync(new URL('../src/components/navbar/NavBar.vue',import.meta.url),'utf8')).descriptor,{id:'nav-test',inlineTemplate:true}).content
  .replace(/from (["'])vue\1/g,`from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import (\w+) from [^\n]+/g,'const $1={render:()=>null}')
  .replace(/import \{ useUserStore \} from [^\n]+/,'const useUserStore=()=>({isLogin:()=>false,hasPulledUserInfo:true})')
  .replace(/import \{ useRoute \} from [^\n]+/,'const useRoute=()=>globalThis.__navRoute')
const Nav=(await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
test('navigation hides completely, persists desktop preference and closes mobile navigation on route change',async()=>{
  const saved=new Map(),handlers=new Map(),media={matches:true,addEventListener:(k,v)=>handlers.set(k,v),removeEventListener:k=>handlers.delete(k)}
  globalThis.localStorage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};globalThis.window={matchMedia:()=>media,addEventListener:(k,v)=>handlers.set(k,v),removeEventListener:k=>handlers.delete(k)}
  globalThis.__navRoute=reactive({fullPath:'/'})
  const root={children:[]},renderer=createRenderer({createElement:tag=>({tag,props:{},children:[]}),createText:text=>({text}),createComment:text=>({text}),setText:(n,t)=>n.text=t,setElementText:(n,t)=>n.text=t,parentNode:n=>n.parent,nextSibling:()=>null,patchProp:(n,k,o,v)=>n.props[k]=v,insert(n,p){n.parent=p;p.children.push(n)},remove(n){n.parent?.children.splice(n.parent.children.indexOf(n),1)}})
  const app=renderer.createApp(Nav);app.component('RouterLink',{render(){return h('a',{},this.$slots.default?.())}});app.mount(root)
  const all=(n=root)=>[n,...(n.children||[]).flatMap(all)],button=label=>all().find(n=>n.props?.['aria-label']===label),aside=()=>all().find(n=>n.tag==='aside')
  try {
    await nextTick();assert.equal(aside().props.inert,false)
    assert.equal(button('收起左侧导航'),undefined)
    button('隐藏左侧导航').props.onClick();await nextTick();assert.equal(aside().props.inert,true);assert.equal(saved.get('site-sidebar-open'),'false')
    media.matches=false;handlers.get('change')();await nextTick();button('展开左侧导航').props.onClick();await nextTick();assert.equal(aside().props.inert,false)
    button('隐藏左侧导航').props.onClick();await nextTick();assert.equal(aside().props.inert,true)
    button('展开左侧导航').props.onClick();await nextTick()
    globalThis.__navRoute.fullPath='/friend/';await nextTick();assert.equal(aside().props.inert,true)
    button('展开左侧导航').props.onClick();await nextTick();handlers.get('keydown')({key:'Escape'});await nextTick();assert.equal(aside().props.inert,true)
    globalThis.__navRoute.name='vocabulary-index';globalThis.__navRoute.fullPath='/vocabulary?room=ABCD2345';await nextTick()
    button('展开左侧导航').props.onClick();await nextTick()
    const currentLink=all().find(node=>node.props?.to==='/vocabulary?room=ABCD2345')
    assert.ok(currentLink);currentLink.props.onClick({button:0});await nextTick()
    assert.equal(aside().props.inert,true)
  } finally {app.unmount()}
  assert.equal(handlers.size,0)
})
