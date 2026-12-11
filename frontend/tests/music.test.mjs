import assert from 'node:assert/strict'
import { test, beforeEach, afterEach } from 'node:test'
import { createPinia, setActivePinia } from 'pinia'
import { reactive, nextTick } from 'vue'
import { useMusicStore } from '../src/stores/music.js'
import { playbackTarget, shuffledIndices, synchronizedPosition } from '../src/js/utils/music_playback.js'

class FakeAudio extends EventTarget {
  constructor() { super(); this.paused = true; this.currentTime = 0; this.duration = 30; this.readyState = 1; this.attributes = {} }
  set src(value) { this.attributes.src = value; this.currentTime = 0 }
  get src() { return this.attributes.src }
  getAttribute(key) { return this.attributes[key] }
  removeAttribute(key) { delete this.attributes[key] }
  async play() { this.paused = false; this.dispatchEvent(new Event('play')) }
  pause() { this.paused = true; this.dispatchEvent(new Event('pause')) }
  load() {}
}
let music
let calls
const songs = [1, 2, 3].map(id => ({ id, title: `Song ${id}`, audio: `/media/${id}.mp3`, duration: 30 }))
beforeEach(() => {
  const storage = new Map()
  globalThis.localStorage = { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, String(value)), removeItem: key => storage.delete(key) }
  globalThis.window = globalThis
  globalThis.Audio = FakeAudio
  globalThis.__musicUser = reactive({ id: 1, isLogin: () => true })
  calls = []
  globalThis.__musicApi = { get: async () => ({ data: {} }), post: async (...args) => { calls.push(args); return { data: {} } }, delete: async () => ({ data: {} }) }
  setActivePinia(createPinia())
  music = useMusicStore()
})
afterEach(() => { music.clear(); music.$dispose() })

test('sequence stops at the end; repeat-one only affects automatic advances', () => {
  assert.equal(playbackTarget('sequence', 2, 3, { ended: true }), -1)
  assert.equal(playbackTarget('repeat-all', 2, 3), 0)
  assert.equal(playbackTarget('repeat-one', 1, 3, { ended: true }), 1)
  assert.equal(playbackTarget('repeat-one', 1, 3), 2)
  assert.equal(playbackTarget('sequence', 0, 3, { direction: -1 }), 0)
})
test('shuffle visits the other songs once and supports previous history', async () => {
  await music.play(songs[0], songs)
  music.setPlaybackMode('shuffle')
  const visited = [music.current.id]
  await music.next(); visited.push(music.current.id)
  await music.next(); visited.push(music.current.id)
  assert.equal(new Set(visited).size, 3)
  await music.previous(); assert.equal(music.current.id, visited[1])
  await music.next(); assert.equal(music.current.id, visited[2])
  assert.deepEqual(shuffledIndices(1, 0), [])
})
test('local sequence pauses at the last track and persists mode', async () => {
  music.setPlaybackMode('sequence')
  await music.play(songs[2], songs)
  await music.next()
  assert.equal(music.current.id, 3)
  assert.equal(music.isPlaying, false)
  assert.equal(localStorage.getItem('music-playback-mode'), 'sequence')
})
test('resume position follows the shared clock without moving paused tracks', () => {
  assert.equal(synchronizedPosition(5, true, 3, 30), 8)
  assert.equal(synchronizedPosition(5, false, 3, 30), 5)
  assert.equal(synchronizedPosition(29, true, 3, 30), 30)
})
test('playing a song outside the supplied queue keeps a valid queue position', async () => {
  await music.play(songs[2], songs.slice(0, 2))
  assert.equal(music.queuePosition, 3)
  assert.equal(music.queue.length, 3)
})
test('joining synchronizes the current song and shared controls never overwrite local queue', async () => {
  const state = { id: 8, revision: 1, name: 'Together', mode: 'repeat-all', current_entry_id: 12, is_playing: true, position: 7, queue: [{ id: 12, song: songs[0] }], members: [], online_count: 2 }
  __musicApi.post = async (url, body) => {
    calls.push([url, body])
    if (body?.action === 'pause') { state.is_playing = false; state.revision++ }
    return { data: { state: { ...state } } }
  }
  assert.equal(await music.joinRoom(8), true)
  await nextTick()
  assert.equal(music.current.id, 1)
  assert.ok(music.progress >= 7)
  await music.toggle()
  assert.equal(music.isPlaying, false)
  await music.play(songs[2], songs)
  assert.equal(calls.at(-1)[1].action, 'enqueue')
  assert.equal(music.current.id, 1)
  await music.leaveRoom()
  assert.equal(music.listeningRoom, null)
  assert.equal(music.isPlaying, false)
})
test('closing the player clears the track, queue and room session', async () => {
  await music.play(songs[0], songs)
  music.clear()
  assert.equal(music.current, null)
  assert.equal(music.queue.length, 0)
  assert.equal(music.isPlaying, false)
})

test('sleep after track closes instead of advancing the queue',async()=>{
  let audio
  globalThis.Audio=class extends FakeAudio {constructor(){super();audio=this}}
  await music.play(songs[0],songs);music.setSleepAfterTrack()
  audio.dispatchEvent(new Event('ended'))
  assert.equal(music.current,null);assert.equal(music.queue.length,0);assert.equal(music.sleepMode,'off');assert.equal(audio.paused,true)
})

test('sleep expiry leaves only this listener and ignores an outstanding room join',async()=>{
  const original=Date.now;let clock=1000, done;const deletes=[]
  Date.now=()=>clock
  try {
    await music.play(songs[0],songs);assert.equal(music.setSleepTimer(1),true)
    __musicApi.post=()=>new Promise(resolve=>done=resolve)
    __musicApi.delete=async url=>{deletes.push(url);return {data:{result:'success'}}}
    const joining=music.joinRoom(8)
    clock+=61000;music.checkSleepTimer()
    done({data:{state:{id:8,revision:1,current_entry_id:12,is_playing:true,position:0,queue:[{id:12,song:songs[0]}]}}})
    assert.equal(await joining,false);assert.equal(music.current,null);assert.equal(music.listeningRoom,null)
    assert.equal(calls.some(call=>call[1]?.action==='pause'),false)
  } finally {Date.now=original}
})

test('sleep expiry in an active room never sends pause or ended commands to other listeners',async()=>{
  const original=Date.now;let clock=1000;const deletes=[]
  Date.now=()=>clock
  try {
    const state={id:8,revision:1,current_entry_id:12,is_playing:true,position:3,queue:[{id:12,song:songs[0]}]}
    __musicApi.post=async(url,body)=>{calls.push([url,body]);return {data:{state}}}
    __musicApi.delete=async url=>{deletes.push(url);return {data:{result:'success'}}}
    await music.joinRoom(8);music.setSleepTimer(1);clock+=61000;music.checkSleepTimer()
    assert.equal(music.current,null);assert.equal(music.listeningRoom,null)
    assert.deepEqual(deletes,['/api/music/rooms/8/join/'])
    assert.equal(calls.some(call=>['pause','ended'].includes(call[1]?.action)),false)
  } finally {Date.now=original}
})

test('summary songs play immediately, coalesce lyric reads and ignore the previous song response', async () => {
  let firstDone, reads = 0
  __musicApi.get = url => {
    reads++
    if (url.endsWith('/1/')) return new Promise(resolve => { firstDone = resolve })
    return Promise.resolve({ data: { result: 'success', song: { ...songs[1], lyrics: '第二首歌词' } } })
  }
  await music.play(songs[0], songs)
  assert.equal(music.isPlaying, true); assert.equal(music.detailsLoading, true)
  const duplicate = music.getSongDetails(songs[0]); assert.equal(reads, 1)
  await music.play(songs[1], songs); await nextTick()
  firstDone({ data: { result: 'success', song: { ...songs[0], lyrics: '第一首歌词' } } }); await duplicate; await nextTick()
  assert.equal(music.current.id, 2); assert.equal(music.current.lyrics, '第二首歌词')
  await music.getSongDetails(songs[0]); assert.equal(reads, 2)
})

test('failed lyrics can be retried and never stop playback; closed players ignore late data', async () => {
  __musicApi.get = async () => { throw new Error('network') }
  await music.play(songs[0], songs); await nextTick()
  assert.equal(music.isPlaying, true); assert.match(music.detailsError, /加载失败/)
  let complete
  __musicApi.get = () => new Promise(resolve => { complete = resolve })
  const retry = music.reloadDetails(); music.clear()
  complete({ data: { result: 'success', song: { ...songs[0], lyrics: '迟到的歌词' } } }); await retry
  assert.equal(music.current, null); assert.equal(music.detailsLoading, false)
})

test('switching accounts invalidates pending song permissions and cached details', async () => {
  let complete
  __musicApi.get = () => new Promise(resolve => { complete = resolve })
  const old = music.getSongDetails(songs[0])
  __musicUser.id = 9; await nextTick()
  complete({ data: { result: 'success', song: { ...songs[0], lyrics: '', can_edit: true } } })
  await assert.rejects(old, /登录状态/)
  __musicApi.get = async () => ({ data: { result: 'success', song: { ...songs[0], lyrics: '', can_edit: false } } })
  assert.equal((await music.getSongDetails(songs[0])).can_edit, false)
})
