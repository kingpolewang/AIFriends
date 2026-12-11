<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'
import { useMusicStore } from '@/stores/music.js'
import { activeLyricIndex, parseLyrics, stageVideoUrl } from '@/js/utils/music_stage.js'
import { createVideoSourceController } from '@/js/utils/video_source.js'
import { createStageEffects } from '@/js/utils/stage_effects.js'
import { createDiscDrag } from '@/js/utils/disc_drag.js'

const music = useMusicStore(), video = ref(null), lyricList = ref(null)
const optionsVisible = ref(false)
let optionsTimer
function revealOptions(event) { if(event.pointerType==='mouse')return;optionsVisible.value=true;clearTimeout(optionsTimer);optionsTimer=setTimeout(()=>{optionsVisible.value=false},2600) }
const settings = ref(false), urlInput = ref(''), source = ref(''), error = ref(''), localName = ref('')
const effectsCanvas = ref(null), enhanced = ref(true)
const lyricsVisible = ref(true)
const stageRoot = ref(null), visual = ref(null)
let discDrag
watch(lyricsVisible, async value => {
  await nextTick()
  if (stageDisposed || !stageRoot.value || !visual.value || (!discDrag && value)) return
  if (!discDrag) {
    let position
    try { position = JSON.parse(localStorage.getItem('music-disc-position') || 'null') } catch {}
    discDrag = createDiscDrag(stageRoot.value, visual.value, { position, onPosition(value) { try { localStorage.setItem('music-disc-position', JSON.stringify(value)) } catch {} } })
  }
  discDrag.setEnabled(!value)
}, { immediate: true, flush: 'post' })
try { lyricsVisible.value = localStorage.getItem('music-lyrics-visible') !== 'false' } catch {}
watch(lyricsVisible, value => { try { localStorage.setItem('music-lyrics-visible', String(value)) } catch {} })
let effects, stageDisposed = false
try { enhanced.value = localStorage.getItem('music-stage-enhanced') !== 'false' } catch {}
watch(enhanced, value => { try { localStorage.setItem('music-stage-enhanced', String(value)) } catch {} })
watch([enhanced, () => music.isPlaying], async () => { await nextTick(); if(stageDisposed)return; effects ||= createStageEffects(effectsCanvas.value); effects.setInteractive(enhanced.value); effects.setActive(enhanced.value && music.isPlaying) }, { immediate: true, flush: 'post' })
const pathId = `lyric-orbit-${useId().replace(/[^a-z0-9-]/gi, '')}`
const lines = computed(() => parseLyrics(music.current?.lyrics))
const active = computed(() => activeLyricIndex(lines.value, music.progress))
const currentLine = computed(() => lines.value[active.value]?.text || lines.value[0]?.text || '')
const orbitText = computed(() => currentLine.value ? `${Array.from(currentLine.value).slice(0, 48).join('')}  ✦  `.repeat(3) : '')
const controller = createVideoSourceController({ onError: message => { error.value = message } })
let objectUrl = '', sourceVersion = 0
function releaseLocal() { if (objectUrl) URL.revokeObjectURL(objectUrl); objectUrl = '' }
function savedUrl() { try { return localStorage.getItem(`music-stage-video-${music.current?.id}`) || '' } catch { return '' } }
function saveUrl(value) { try { const key = `music-stage-video-${music.current?.id}`; if(value) localStorage.setItem(key, value); else localStorage.removeItem(key) } catch {} }
function applyUrl() {
  const url = stageVideoUrl(urlInput.value)
  if (!url) { error.value = '请输入有效的 HTTP / HTTPS 视频直链'; return }
  releaseLocal(); localName.value = ''; source.value = url; saveUrl(url)
}
function chooseFile(event) {
  const file = event.target.files?.[0]
  if (!file) return
  if (!file.type.startsWith('video/') && !/\.(mp4|webm|mov|m4v|ogv)$/i.test(file.name)) { error.value = '请选择视频文件'; return }
  releaseLocal(); objectUrl = URL.createObjectURL(file); source.value = objectUrl; localName.value = file.name; urlInput.value = ''; error.value = ''
  event.target.value = ''
}
function removeVideo() { source.value = ''; urlInput.value = ''; localName.value = ''; error.value = ''; releaseLocal(); saveUrl('') }
async function syncVideo() {
  if (!video.value) return
  video.value.muted = true
  if (music.isPlaying) {
    try { await video.value.play() } catch { error.value = '背景视频未自动播放，可点击“播放背景”重试' }
  } else video.value.pause()
}
watch(() => music.current?.id, () => {
  releaseLocal(); localName.value = ''; source.value = stageVideoUrl(savedUrl()); urlInput.value = source.value; error.value = ''
}, { immediate: true })
watch(source, async value => {
  const version = ++sourceVersion
  controller.destroy(); error.value = ''; await nextTick()
  if (!value || version !== sourceVersion || !video.value) return
  await controller.attach(video.value, value)
  if (version === sourceVersion) await syncVideo()
}, { immediate: true })
watch(() => music.isPlaying, syncVideo)
watch([active, lyricsVisible], async () => {
  await nextTick()
  const container = lyricList.value, line = container?.querySelector('[aria-current="true"]')
  if (line) container.scrollTo({ top: Math.max(0, line.offsetTop - container.clientHeight / 2 + line.clientHeight / 2), behavior: typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
}, { immediate: true, flush: 'post' })
onBeforeUnmount(() => { clearTimeout(optionsTimer); stageDisposed = true; discDrag?.destroy(); effects?.destroy(); sourceVersion++; controller.destroy(); releaseLocal() })
</script>

<template>
  <section ref="stageRoot" class="music-stage" :class="{ 'is-playing': music.isPlaying, 'has-video': source, 'effects-enhanced': enhanced, 'settings-open': settings, 'options-visible': optionsVisible, 'lyrics-hidden': !lyricsVisible }" @pointerdown.capture="revealOptions" aria-label="沉浸音乐舞台">
    <video v-if="source" ref="video" class="music-stage-video" muted loop playsinline preload="metadata" aria-hidden="true" @loadeddata="syncVideo"></video>
    <div class="music-stage-shade" aria-hidden="true"></div>
    <div v-if="enhanced" class="stage-aurora" aria-hidden="true"><i></i><i></i></div>
    <canvas ref="effectsCanvas" class="stage-particles" aria-hidden="true"></canvas>
    <div class="music-stage-top"><div class="stage-options"><button type="button" :aria-expanded="lyricsVisible" :aria-controls="`${pathId}-panel`" @click="lyricsVisible = !lyricsVisible">{{ lyricsVisible ? '隐藏歌词' : '显示歌词' }}</button><button type="button" :aria-pressed="enhanced" @click="enhanced = !enhanced">{{ enhanced ? '✦ 光效增强 · 开' : '✦ 光效增强 · 关' }}</button><button type="button" :aria-expanded="settings" @click="settings = !settings">{{ settings ? '收起视频设置' : '＋ 视频背景' }}</button></div></div>
    <form v-if="settings" class="music-stage-settings" @submit.prevent="applyUrl">
      <button v-if="!lyricsVisible" type="button" @click="discDrag?.reset()">唱片回到中央</button>
      <label for="stage-video-url">视频直链（MP4 / WebM / M3U8 / MPD）</label>
      <div><input id="stage-video-url" v-model="urlInput" type="url" placeholder="https://…" /><button type="submit">应用视频</button></div>
      <div class="music-stage-file"><label>选择本地视频<input type="file" accept="video/*,.m4v,.ogv" @change="chooseFile" /></label><button v-if="source" type="button" @click="removeVideo">移除背景</button><button v-if="source && music.isPlaying" type="button" @click="syncVideo">播放背景</button></div>
      <small>{{ localName || '直链按歌曲保存在当前浏览器；本地视频仅在本次舞台中使用。视频静音，歌曲继续作为主音轨。' }}</small>
      <small>支持可播放的视频直链；视频网站详情页请先取得片源链接。</small>
    </form>
    <p v-if="error" class="music-stage-notice" role="status">{{ error }}</p>
    <div class="music-stage-body">
      <div ref="visual" class="music-stage-visual" :class="{ 'disc-movable': !lyricsVisible }" :tabindex="!lyricsVisible ? 0 : undefined" :aria-label="!lyricsVisible ? '可移动唱片，拖动或用方向键移动，Home 回到中央' : undefined"><div class="music-stage-art">
        <div class="music-stage-halo" aria-hidden="true"></div>
        <div v-if="enhanced" class="stage-orbital-rings" aria-hidden="true"><i></i><i></i></div>
        <svg class="music-stage-orbit" viewBox="0 0 400 400" aria-hidden="true"><defs><path :id="pathId" d="M200,200 m-173,0 a173,173 0 1,1 346,0 a173,173 0 1,1 -346,0" /></defs><text><textPath :href="`#${pathId}`" textLength="1080" lengthAdjust="spacing">{{ orbitText }}</textPath></text></svg>
        <div class="music-stage-disc"><img draggable="false" v-if="music.current?.cover" :src="music.mediaUrl(music.current.cover)" alt="" /><span v-else>♫</span><i></i></div>
      </div>
        <div class="music-stage-equalizer" aria-hidden="true"><i v-for="n in 24" :key="n" :style="{ '--bar': n % 7, '--delay': `${n * -0.13}s` }"></i></div>
      </div>
      <div v-if="lyricsVisible" :id="`${pathId}-panel`" class="music-stage-copy">
        <div v-if="music.detailsLoading" role="status">正在加载歌词…</div>
        <p v-else-if="music.detailsError" role="alert">{{ music.detailsError }} <button @click="music.reloadDetails">重试</button></p>
        <div v-else ref="lyricList" class="music-stage-lines" aria-label="歌词">
          <template v-if="lines.length"><button v-for="(line, index) in lines" :key="index" type="button" :aria-label="line.text" :aria-current="active === index ? 'true' : undefined" :disabled="line.time === null || music.roomBusy" @click="music.seek(line.time)"><span class="lyric-line-text"><span>{{ line.text }}</span></span></button></template>
          <p v-else>暂无歌词，让旋律继续。</p>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.music-stage.lyrics-hidden .music-stage-visual.disc-movable {display:grid;position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);margin:0;width:min(80vw,480px,max(80px,calc(100dvh - 100px)));z-index:2;touch-action:none;cursor:grab;outline-offset:6px}
.music-stage.lyrics-hidden .music-stage-visual.is-dragging {cursor:grabbing}
.music-stage-visual.is-dragging .music-stage-art {transition:none;transform:none}
.music-stage-visual:focus-visible {outline:2px solid var(--ui-primary);border-radius:1rem}
.has-video .music-stage-lines button {color:#f4f7ff;text-shadow:0 1px 3px #000,0 2px 8px #000,0 0 2px #000;-webkit-text-stroke:.3px #0008}
.has-video .music-stage-lines button[aria-current=true] {color:#fff;text-shadow:0 1px 3px #000,0 2px 8px #000,0 0 2px #000}

.music-stage.lyrics-hidden .music-stage-body {grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr)}
.music-stage.lyrics-hidden .music-stage-visual {align-self:center;margin:auto}
.music-stage {user-select:none;-webkit-user-select:none}
.music-stage :is(input,textarea) {user-select:text;-webkit-user-select:text}
.music-stage img {-webkit-user-drag:none;user-select:none}
.music-stage-top {position:absolute;inset:0 0 auto;z-index:6;min-height:64px;background:transparent!important;border:0!important;opacity:0;transition:opacity .2s;pointer-events:auto}
.music-stage-top .stage-options {pointer-events:none}
.music-stage-top:hover,.music-stage-top:has(:focus-visible),.settings-open .music-stage-top,.options-visible .music-stage-top {opacity:1}
.music-stage-top:hover .stage-options,.music-stage-top:has(:focus-visible) .stage-options,.settings-open .stage-options,.options-visible .stage-options {pointer-events:auto}
.music-stage-settings {position:absolute;z-index:7;top:64px;right:1rem;width:min(420px,calc(100% - 2rem));max-height:calc(100% - 88px);overflow:auto;box-shadow:var(--ui-shadow);margin:0!important}
.music-stage-notice {position:absolute;top:72px;left:1rem;z-index:5;max-width:calc(100% - 2rem)}
.has-video .music-stage-copy {padding:clamp(1rem,2vw,2rem);border-radius:1.25rem;background:transparent;box-shadow:none;backdrop-filter:none}
.has-video .music-stage-orbit {filter:drop-shadow(0 2px 3px #000)}
@media(prefers-reduced-motion:reduce){.music-stage-top {transition:none}}

.lyric-line-text {position:relative;display:inline-block;max-width:100%;white-space:pre-wrap;overflow-wrap:anywhere}
.effects-enhanced .music-stage-art {transform:perspective(800px) rotateX(var(--stage-tilt-x,0deg)) rotateY(var(--stage-tilt-y,0deg));transition:transform .25s ease-out}
.effects-enhanced::after {content:'';position:absolute;inset:0;z-index:-1;pointer-events:none;background:radial-gradient(circle 64px at var(--stage-pointer-x,50%) var(--stage-pointer-y,50%),color-mix(in srgb,var(--ui-primary) 9%,transparent),transparent)}
@media(prefers-reduced-motion:reduce){.effects-enhanced .music-stage-art {transform:none;transition:none}.effects-enhanced::after{display:none}}

.music-stage {position:relative;isolation:isolate;overflow:hidden;min-height:540px;border:1px solid var(--player-border);border-radius:24px;background:var(--player-detail-bg);color:var(--player-text);font-family:var(--site-font,sans-serif)}
.music-stage-video,.music-stage-shade {position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:-2;object-fit:cover}.music-stage-shade {z-index:-1;background:radial-gradient(ellipse at 24% 50%,color-mix(in srgb,var(--ui-primary) 20%,transparent),transparent 65%)}
.has-video {--player-text:#fff;--player-muted:#e0e6f5;--player-bg:#101626;--player-detail-bg:#192237}.has-video .music-stage-shade {background:linear-gradient(90deg,rgba(5,9,22,.08),rgba(5,9,22,.22))}
.music-stage-top {display:flex;align-items:center;justify-content:flex-end;gap:1rem;padding:.75rem 1.4rem;border-bottom:1px solid var(--player-border);font-size:.7rem;letter-spacing:.12em}.music-stage button,.music-stage input {font:inherit}.music-stage-top button,.music-stage-settings button,.music-stage-file label {padding:.45rem .75rem;border:1px solid var(--player-border);border-radius:999px;color:inherit;background:color-mix(in srgb,var(--player-detail-bg) 90%,transparent);cursor:pointer;letter-spacing:normal}
.music-stage-settings {margin:1rem;padding:1rem;background:var(--player-bg);color:var(--player-text);border:1px solid var(--player-border);border-radius:16px;display:grid;gap:.7rem;font-size:.8rem}.music-stage-settings>div {display:flex;flex-wrap:wrap;gap:.5rem}.music-stage-settings input[type=url] {flex:1;min-width:120px;padding:.6rem;border:1px solid var(--player-border);border-radius:8px;background:var(--player-detail-bg);color:var(--player-text)}.music-stage-file input {display:block;max-width:100%;margin-top:.4rem}.music-stage small {font-size:.7rem;color:var(--player-muted);line-height:1.7}.music-stage-notice {margin:1rem;padding:.75rem;background:var(--player-bg);border-radius:10px;font-size:.8rem}
.music-stage-body {display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:clamp(1rem,4vw,4rem);padding:clamp(1rem,3vw,2rem)}.music-stage-visual {width:min(100%,440px,max(300px,calc(100dvh - 340px)));min-width:0;margin:auto;padding-bottom:.5rem;display:grid;gap:1rem}.music-stage-art {position:relative;aspect-ratio:1;width:min(100%,440px);margin:auto;display:grid;place-items:center}.music-stage-halo {position:absolute;inset:10%;border-radius:50%;background:var(--ui-primary);opacity:.14;filter:blur(35px)}.music-stage-orbit {position:absolute;inset:0;width:100%;height:100%;fill:var(--player-text);font-size:13px;letter-spacing:2px;animation:stage-spin 65s linear infinite;animation-play-state:paused}.music-stage-disc {position:relative;width:74%;aspect-ratio:1;display:grid;place-items:center;overflow:hidden;border-radius:50%;border:10px solid color-mix(in srgb,var(--player-text) 10%,#141824);background:repeating-radial-gradient(#131827 0 2px,#242a39 3px 4px);box-shadow:0 20px 65px #0004;animation:stage-spin 24s linear infinite;animation-play-state:paused}.music-stage-disc img {width:76%;height:76%;object-fit:cover;border-radius:50%}.music-stage-disc span {font-size:4rem;color:#d5d9ef}.music-stage-disc i {position:absolute;inset:45%;border-radius:50%;background:#131827;border:4px solid #c1cada}
.music-stage-equalizer {position:relative;display:flex;align-items:center;justify-content:center;gap:4px;height:32px;min-height:32px;isolation:isolate}.music-stage-equalizer i {width:3px;height:calc(8px + var(--bar)*3px);border-radius:3px;background:var(--ui-primary);animation:stage-bars .8s ease-in-out infinite alternate;animation-delay:var(--delay);animation-play-state:paused}.is-playing :is(.music-stage-orbit,.music-stage-disc,.music-stage-equalizer i) {animation-play-state:running}.music-stage-copy {min-width:0}
.music-stage-lines {position:relative;display:grid;gap:1rem;max-height:clamp(280px,55dvh,520px);overflow-y:auto;overscroll-behavior:contain;margin:0;padding:1rem .5rem 1rem 0;scrollbar-width:thin;scrollbar-color:var(--player-border) transparent}.music-stage-lines button {display:block;text-align:left;line-height:1.8;font-size:clamp(.95rem,1.6vw,1.2rem);color:var(--player-muted);background:none;border:0;padding:.15rem 0;opacity:1;white-space:pre-wrap;overflow-wrap:anywhere;transition:color .3s,transform .3s}.music-stage-lines button[aria-current=true] {color:var(--player-text);font-weight:750;transform:translateX(4px);text-shadow:0 0 12px color-mix(in srgb,var(--ui-primary) 18%,transparent)}.music-stage button:focus-visible,.music-stage input:focus-visible {outline:2px solid var(--ui-primary);outline-offset:3px}
.stage-options {display:flex;gap:.5rem;flex-wrap:wrap;justify-content:flex-end}
.stage-particles {position:absolute;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none;opacity:.55}
.stage-aurora {position:absolute;inset:0;overflow:hidden;z-index:-1;pointer-events:none;opacity:.18}
.stage-aurora i {position:absolute;width:55%;height:70%;top:5%;left:-10%;background:radial-gradient(ellipse,var(--ui-primary),transparent 68%);filter:blur(36px);animation:aurora-drift 16s ease-in-out infinite alternate;animation-play-state:paused}
.stage-aurora i+ i {left:auto;right:-12%;top:28%;background:radial-gradient(ellipse,var(--ui-accent,var(--ui-primary)),transparent 65%);animation-delay:-8s}
.stage-orbital-rings {position:absolute;inset:13%;pointer-events:none;perspective:650px}
.stage-orbital-rings i {position:absolute;inset:-4%;border:1px solid var(--ui-primary);border-radius:50%;transform:rotateX(65deg) rotate(-25deg);box-shadow:0 0 16px color-mix(in srgb,var(--ui-primary) 35%,transparent);animation:orbital-tilt 12s ease-in-out infinite alternate;animation-play-state:paused}
.stage-orbital-rings i:nth-child(2) {inset:-10%;animation-delay:-4s;opacity:.5;transform:rotateY(65deg) rotate(20deg)}

.is-playing :is(.stage-aurora i,.stage-orbital-rings i) {animation-play-state:running}
.effects-enhanced .music-stage-disc {box-shadow:0 0 45px color-mix(in srgb,var(--ui-primary) 24%,transparent),0 25px 60px #0004}
@keyframes aurora-drift {to{transform:translate(25%,12%) scale(1.18)}}
@keyframes orbital-tilt {to{transform:rotateX(30deg) rotateY(35deg) rotate(40deg)}}
@media(max-width:700px){.stage-options {max-width:100%}.music-stage-top {align-items:flex-start}.stage-aurora {opacity:.12}}
@media(prefers-reduced-motion:reduce){.music-stage :is(.stage-aurora i,.stage-orbital-rings i){animation:none}.stage-particles{display:none}}
@keyframes stage-spin {to{transform:rotate(360deg)}}@keyframes stage-bars {to{transform:scaleY(.35)}}
@media(max-width:700px) {.music-stage-body {grid-template-columns:1fr}.music-stage-visual {width:min(78vw,300px)}.music-stage-art {width:100%}.music-stage-copy {text-align:center}.music-stage-lines button {text-align:center}.music-stage-lines {max-height:230px}.music-stage-top {padding:1rem;font-size:.6rem;letter-spacing:.03em}}
@media(prefers-reduced-motion:reduce) {.music-stage :is(.music-stage-orbit,.music-stage-disc,.music-stage-equalizer i) {animation:none}.music-stage-lines button {transition:none}.music-stage-video {display:none}}
</style>
