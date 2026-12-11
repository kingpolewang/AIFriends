<script setup>
import SleepTimer from '@/components/music/SleepTimer.vue'
import { useMusicStore } from '@/stores/music.js'
import PlaybackMode from '@/components/music/PlaybackMode.vue'
import MusicStage from '@/components/music/MusicStage.vue'
import { ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
const music = useMusicStore()
const shell = ref(null), controlsVisible = ref(false)
let controlsTimer
function revealControls() { controlsVisible.value=true;clearTimeout(controlsTimer);controlsTimer=setTimeout(()=>{controlsVisible.value=false},2600) }
function trackPointer(event) {
  if(!music.showDetails || event.pointerType==='touch') return
  const rect=shell.value?.getBoundingClientRect()
  if(rect && (event.clientY-rect.top<88 || rect.bottom-event.clientY<130)) revealControls()
}
function touchControls(event) { if(music.showDetails && event.pointerType!=='mouse') revealControls() }
watch(()=>music.showDetails,()=>{clearTimeout(controlsTimer);controlsVisible.value=false})
const immersive = ref(true)
try {
  if(localStorage.getItem('music-stage-default-version') !== '2') {
    localStorage.setItem('music-immersive', 'true')
    localStorage.setItem('music-stage-default-version', '2')
  }
  immersive.value = localStorage.getItem('music-immersive') !== 'false'
} catch {}
watch(immersive, value => { try { localStorage.setItem('music-immersive', String(value)) } catch {} })
let observer, site
function measureDock() {
  if (!site) site = shell.value?.closest('.site-shell')
  if (!music.current) { site?.style.setProperty('--music-dock-height', '0px'); return }
  if (!music.showDetails && shell.value) site?.style.setProperty('--music-dock-height', `${Math.ceil(shell.value.getBoundingClientRect().height)}px`)
}
watch(() => [music.current?.id, music.showDetails], async () => {
  await nextTick(); observer?.disconnect()
  if (shell.value) observer?.observe(shell.value)
  measureDock()
}, { flush: 'post' })
function escapeDetails(event) { if (event.key === 'Escape' && music.showDetails) music.toggleDetails() }
onMounted(() => {
  if (typeof ResizeObserver !== 'undefined') { observer = new ResizeObserver(measureDock); if(shell.value) observer.observe(shell.value) }
  measureDock(); window.addEventListener('resize', measureDock); window.addEventListener('keydown', escapeDetails)
})
onBeforeUnmount(() => { clearTimeout(controlsTimer); observer?.disconnect(); site?.style.removeProperty('--music-dock-height'); window.removeEventListener('resize', measureDock); window.removeEventListener('keydown', escapeDetails) })
</script>

<template>
  <div v-if="music.current" class="music-player-dock fixed bottom-0 inset-x-0 z-[70] pointer-events-none" role="region" aria-label="音乐播放器">
    <div ref="shell" class="music-player-shell pointer-events-auto border-t border-primary/20 bg-base-100/95 backdrop-blur-xl shadow-2xl" :class="{ 'music-player-shell-expanded': music.showDetails, 'chrome-visible': controlsVisible || music.showQueue }" :role="music.showDetails ? 'dialog' : undefined" :aria-modal="music.showDetails ? 'true' : undefined" :tabindex="music.showDetails ? -1 : undefined" @pointermove="trackPointer" @pointerdown.capture="touchControls">
      <div v-if="music.showDetails" class="music-view-toolbar"><div><button type="button" :aria-pressed="immersive" @click="immersive = !immersive">{{ immersive ? '✧ 沉浸舞台 · 已开启' : '✧ 开启沉浸舞台' }}</button><button type="button" @click="music.toggleDetails" aria-label="收起播放页面">收起 ⌄</button></div></div>
      <div v-if="music.listeningRoom" class="music-player-room-strip"><RouterLink to="/music">♫ {{ music.listeningRoom.name }} · {{ music.listeningRoom.online_count }} 人一起听</RouterLink><span>{{ music.syncStatus }}</span><button @click="music.leaveRoom" title="退出同步听歌">退出</button></div>
      <div class="music-player-inner max-w-7xl mx-auto px-3 sm:px-4">
        <button v-if="!music.showDetails" class="music-player-track text-left" title="查看歌曲详情" @click="music.toggleDetails">
          <img draggable="false" v-if="music.current.cover" :src="music.mediaUrl(music.current.cover)" class="music-player-cover w-12 h-12 sm:w-14 sm:h-14 rounded-xl object-cover shrink-0" />
          <div v-else class="music-player-cover w-12 h-12 sm:w-14 sm:h-14 rounded-xl bg-primary text-primary-content grid place-items-center text-2xl shrink-0">♫</div>
          <div class="music-player-track-copy min-w-0">
            <div class="music-player-title font-semibold truncate leading-tight">{{ music.current.title }}</div>
            <div class="music-player-meta text-xs truncate mt-1">{{ music.current.artist || '未知艺术家' }}<span v-if="music.current.album"> · {{ music.current.album }}</span></div>
          </div>
        </button>

        <div class="music-player-center">
          <div class="music-player-controls">
            <PlaybackMode />
            <button class="btn btn-circle btn-sm btn-ghost music-control" :disabled="music.roomBusy" title="上一首" aria-label="上一首" @click="music.previous">⏮</button>
            <button class="btn btn-circle btn-primary music-play-button shadow-md" :disabled="music.roomBusy" :title="music.isPlaying ? '暂停' : '播放'" :aria-label="music.isPlaying ? '暂停' : '播放'" @click="music.toggle">{{ music.isPlaying ? '❚❚' : '▶' }}</button>
            <button class="btn btn-circle btn-sm btn-ghost music-control" :disabled="music.roomBusy" title="下一首" aria-label="下一首" @click="music.next">⏭</button>
            <button class="music-queue-toggle" :aria-expanded="music.showQueue" title="播放队列" aria-label="显示播放队列" @click="music.showQueue = !music.showQueue"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 5h16M4 11h16M4 17h10M18 15v6m-3-3h6"/></svg></button>
          </div>
          <div class="music-player-progress">
            <span class="music-player-time text-[11px] tabular-nums">{{ music.formatTime(music.progress) }}</span>
            <input class="range range-primary range-xs" type="range" min="0" :max="music.duration || 1" :value="music.progress" :disabled="music.roomBusy" aria-label="播放进度" @change="music.seek($event.target.value)" />
            <span class="music-player-time text-[11px] tabular-nums">{{ music.formatTime(music.duration) }}</span>
          </div>
        </div>

        <div class="music-player-actions">
          <SleepTimer />
          <span class="music-queue-pill" title="当前播放队列">{{ music.queuePosition }}/{{ music.queue.length }} 首</span>
          <label class="music-volume" title="音量">
            <span class="music-player-meta text-sm" aria-hidden="true">🔊</span>
            <input class="range range-xs" type="range" min="0" max="1" step="0.01" :value="music.volume" aria-label="音量" @input="music.setVolume($event.target.value)" />
          </label>
          <button class="btn btn-ghost btn-sm btn-square music-close-button" title="关闭播放器" aria-label="关闭播放器" @click="music.clear">×</button>
        </div>
      </div>
      <div v-if="music.playerError" class="music-player-error max-w-7xl mx-auto px-3 sm:px-4 pb-2 text-xs" role="status">{{ music.playerError }}</div>
      <div v-if="music.roomError" class="music-player-error max-w-7xl mx-auto px-3 sm:px-4 pb-2 text-xs" role="status">{{ music.roomError }}</div>
      <div v-if="music.showQueue" class="music-player-queue"><div class="music-player-queue-head"><strong>{{ music.listeningRoom ? '共同点歌队列' : '播放队列' }} · {{ music.queue.length }} 首</strong><button class="btn btn-ghost btn-sm" @click="music.showQueue = false" aria-label="收起播放队列">×</button></div><div v-for="(song, position) in music.queue" :key="position" class="music-player-queue-row" :class="{ 'is-current': position + 1 === music.queuePosition }"><span>{{ position + 1 === music.queuePosition ? '♫' : position + 1 }}</span><button :disabled="music.roomBusy" @click="music.playQueueItem(position)"><strong>{{ song.title }}</strong><small>{{ song.artist }}<template v-if="music.listeningRoom"> · {{ music.listeningRoom.queue[position].requested_by_name }} 点播</template></small></button><span>{{ music.formatTime(song.duration) }}</span></div></div>
      <MusicStage v-if="music.showDetails && immersive" />
      <div v-else-if="music.showDetails" class="music-player-details max-w-7xl mx-auto px-3 sm:px-4 pb-4"><div class="music-player-detail-card rounded-2xl border p-4"><div class="music-player-lyrics"><div class="music-player-lyrics-head"><span>歌词</span><span class="music-player-detail-meta">{{ music.detailsLoading ? '歌词加载中…' : music.current.lyrics ? '正在播放' : '暂无歌词' }}</span></div><p v-if="music.detailsError" class="music-player-detail-meta" role="alert">{{ music.detailsError }} <button type="button" class="btn btn-ghost btn-xs" @click="music.reloadDetails">重试</button></p><pre v-else class="music-player-lyrics-text">{{ music.detailsLoading ? '正在加载歌词…' : music.current.lyrics || '暂无歌词' }}</pre></div></div></div>
    </div>
  </div>
</template>
