import assert from 'node:assert/strict'
import test from 'node:test'
import { createSleepTimer } from '../src/js/utils/sleep_timer.js'
import { createVideoSourceController, videoSourceType } from '../src/js/utils/video_source.js'

function media() { return {src:'',events:new Map(),paused:true,load(){},pause(){this.paused=true},canPlayType(){return ''},addEventListener(key,callback){this.events.set(key,callback)},removeEventListener(key){this.events.delete(key)},removeAttribute(){this.src=''}} }

test('video links detect streaming protocols and manual selection supports extensionless signed URLs',()=>{
  for(const [url,kind] of [['https://media.example/a.M3U8?sign=fixture','hls'],['https://media.example/a.mpd','dash'],['https://media.example/a.flv','flv'],['https://media.example/a.ts','mpegts'],['https://media.example/a.webm','native'],['https://media.example/play?format=hls','hls']]) assert.equal(videoSourceType(url),kind)
  assert.equal(videoSourceType('https://media.example/play?sign=fixture','dash'),'dash')
})

test('native HLS uses the browser and reports errors only for the active source',async()=>{
  const element=media(), errors=[]
  element.canPlayType=()=> 'maybe'
  const player=createVideoSourceController({onError:message=>errors.push(message),load:{hls(){throw new Error('Native HLS should not load a library')}}})
  await player.attach(element,'https://media.example/a.m3u8')
  assert.equal(element.src,'https://media.example/a.m3u8')
  const oldError=element.events.get('error')
  await player.attach(element,'https://media.example/new.webm')
  oldError();assert.equal(errors.length,0)
  element.events.get('error')();assert.equal(errors.length,1)
  player.destroy();assert.equal(element.events.size,0);assert.equal(element.src,'')
})

test('a delayed protocol import cannot replace a newer video source',async()=>{
  let finish, created=0
  const pending=new Promise(resolve=>finish=resolve), element=media()
  const player=createVideoSourceController({load:{hls:()=>pending}})
  const old=player.attach(element,'https://media.example/old.m3u8')
  await player.attach(element,'https://media.example/current.ogv')
  finish({default:class {constructor(){created++}static isSupported(){return true}}});await old
  assert.equal(created,0);assert.equal(element.src,'https://media.example/current.ogv')
  player.destroy()
})

test('HLS, DASH and FLV engines initialize with explicit lifecycle cleanup',async()=>{
  const calls=[], element=media()
  class Hls {
    static Events={ERROR:'error'};static ErrorTypes={MEDIA_ERROR:'media'};static isSupported(){return true}
    on(){}loadSource(url){calls.push(['hls',url])}attachMedia(value){assert.equal(value,element)}destroy(){calls.push(['hls-destroy'])}
  }
  const dash={MediaPlayer:()=>({create:()=>({on(){},initialize(value,url,autoplay){assert.equal(value,element);assert.equal(autoplay,false);calls.push(['dash',url])},reset(){calls.push(['dash-reset'])}})})};dash.MediaPlayer.events={ERROR:'error'}
  const flv={isSupported:()=>true,Events:{ERROR:'error'},createPlayer(options){calls.push(['flv',options.type]);return {on(){},attachMediaElement(){},load(){},destroy(){calls.push(['flv-destroy'])}}}}
  const player=createVideoSourceController({load:{hls:async()=>({default:Hls}),dash:async()=>dash,flv:async()=>({default:flv})}})
  await player.attach(element,'https://media.example/a.m3u8');await player.attach(element,'https://media.example/a.mpd');await player.attach(element,'https://media.example/a.flv');player.destroy()
  assert.deepEqual(calls.map(row=>row[0]),['hls','hls-destroy','dash','dash-reset','flv','flv-destroy'])
})

test('sleep timer uses a deadline, survives a throttled background tick, and expires once',()=>{
  let clock=1000, expired=0, current=0;const scheduled=new Map(), updates=[]
  const timer=createSleepTimer({now:()=>clock,onExpire:()=>expired++,onChange:state=>updates.push(state),schedule:fn=>{scheduled.set(++current,fn);return current},unschedule:key=>scheduled.delete(key)})
  assert.equal(timer.start(30),true);assert.equal(timer.snapshot().remaining,1800)
  clock+=60000;timer.check();assert.equal(timer.snapshot().remaining,1740)
  clock+=1800000;timer.check();timer.check();assert.equal(expired,1);assert.equal(timer.snapshot().mode,'off');assert.equal(scheduled.size,0)
  assert.equal(updates.at(-1).remaining,0)
})

test('rescheduling, cancelling and after-track mode cannot trigger an old sleep deadline',()=>{
  let clock=0, expired=0
  const timer=createSleepTimer({now:()=>clock,onExpire:()=>expired++,schedule:()=>1,unschedule(){}})
  assert.equal(timer.start(0),false);assert.equal(timer.start(NaN),false);assert.equal(timer.start(241),false)
  timer.start(1);clock=30000;timer.start(2);clock=61000;timer.check();assert.equal(expired,0)
  timer.cancel();clock=300000;timer.check();assert.equal(expired,0)
  timer.afterTrack();assert.equal(timer.snapshot().mode,'track');assert.equal(timer.trackEnded(),true);assert.equal(timer.trackEnded(),false);assert.equal(expired,1)
})
