<script setup>
import { useMusicStore } from '@/stores/music.js'
const music = useMusicStore()
</script>

<template>
  <div v-if="music.current" class="fixed bottom-0 inset-x-0 z-[70] pointer-events-none" role="region" aria-label="音乐播放器">
    <div class="music-player-shell pointer-events-auto border-t border-primary/20 bg-base-100/95 backdrop-blur-xl shadow-2xl" :class="{ 'music-player-shell-expanded': music.showDetails }" :aria-modal="music.showDetails ? 'true' : undefined">
      <div class="music-player-inner max-w-7xl mx-auto px-3 sm:px-4">
        <button class="music-player-track text-left" title="查看歌曲详情" @click="music.toggleDetails">
          <img v-if="music.current.cover" :src="music.mediaUrl(music.current.cover)" class="music-player-cover w-12 h-12 sm:w-14 sm:h-14 rounded-xl object-cover shrink-0" />
          <div v-else class="music-player-cover w-12 h-12 sm:w-14 sm:h-14 rounded-xl bg-primary text-primary-content grid place-items-center text-2xl shrink-0">♫</div>
          <div class="music-player-track-copy min-w-0">
            <div class="music-player-title font-semibold truncate leading-tight">{{ music.current.title }}</div>
            <div class="music-player-meta text-xs truncate mt-1">{{ music.current.artist || '未知艺术家' }}<span v-if="music.current.album"> · {{ music.current.album }}</span></div>
          </div>
        </button>

        <div class="music-player-center">
          <div class="music-player-controls">
            <button class="btn btn-circle btn-sm btn-ghost music-control" title="上一首" aria-label="上一首" @click="music.previous">⏮</button>
            <button class="btn btn-circle btn-primary music-play-button shadow-md" :title="music.isPlaying ? '暂停' : '播放'" :aria-label="music.isPlaying ? '暂停' : '播放'" @click="music.toggle">{{ music.isPlaying ? '❚❚' : '▶' }}</button>
            <button class="btn btn-circle btn-sm btn-ghost music-control" title="下一首" aria-label="下一首" @click="music.next">⏭</button>
          </div>
          <div class="music-player-progress">
            <span class="music-player-time text-[11px] tabular-nums">{{ music.formatTime(music.progress) }}</span>
            <input class="range range-primary range-xs" type="range" min="0" :max="music.duration || 1" :value="music.progress" aria-label="播放进度" @input="music.seek($event.target.value)" />
            <span class="music-player-time text-[11px] tabular-nums">{{ music.formatTime(music.duration) }}</span>
          </div>
        </div>

        <div class="music-player-actions">
          <span class="music-queue-pill" title="当前播放队列">{{ music.queuePosition }}/{{ music.queue.length }} 首</span>
          <label class="music-volume" title="音量">
            <span class="music-player-meta text-sm" aria-hidden="true">🔊</span>
            <input class="range range-xs" type="range" min="0" max="1" step="0.01" :value="music.volume" aria-label="音量" @input="music.setVolume($event.target.value)" />
          </label>
          <button class="btn btn-ghost btn-sm btn-square music-close-button" title="关闭播放器" aria-label="关闭播放器" @click="music.clear">×</button>
        </div>
      </div>
      <div v-if="music.playerError" class="music-player-error max-w-7xl mx-auto px-3 sm:px-4 pb-2 text-xs" role="status">{{ music.playerError }}</div>
      <div v-if="music.showDetails" class="music-player-details max-w-7xl mx-auto px-3 sm:px-4 pb-4"><div class="music-player-detail-card rounded-2xl border p-4"><div class="music-player-detail-toolbar"><span>正在播放</span><button type="button" class="music-player-collapse btn btn-ghost btn-sm" title="收起歌曲详情" @click="music.toggleDetails">收起⌄</button></div><div class="music-player-detail-head"><img v-if="music.current.cover" :src="music.mediaUrl(music.current.cover)" class="music-player-detail-cover w-20 h-20 rounded-xl object-cover" /><div v-else class="music-player-detail-cover w-20 h-20 rounded-xl bg-primary text-primary-content grid place-items-center text-3xl">♫</div><div class="min-w-0"><div class="font-bold text-lg truncate">{{ music.current.title }}</div><div class="music-player-detail-meta text-sm">{{ music.current.artist || '未知艺术家' }} · {{ music.current.album || '单曲' }}</div><div class="music-player-detail-meta text-xs mt-1">上传者：{{ music.current.uploader?.username || '未知用户' }}</div></div></div><div class="music-player-lyrics"><div class="music-player-lyrics-head"><span>歌词</span><span class="music-player-detail-meta">{{ music.current.lyrics ? '正在播放' : '暂无歌词' }}</span></div><pre class="music-player-lyrics-text">{{ music.current.lyrics || '暂无歌词' }}</pre></div></div></div>
    </div>
  </div>
</template>
