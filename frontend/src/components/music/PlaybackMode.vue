<script setup>
import { useMusicStore } from '@/stores/music.js'
const music = useMusicStore()
</script>

<template>
  <button type="button" class="music-mode-button" :disabled="music.roomBusy"
    :title="`${music.modeInfo.label}：${music.modeInfo.hint}${music.listeningRoom ? '（房间共用）' : ''}`"
    :aria-label="`播放模式：${music.modeInfo.label}，点击切换`" @click="music.cycleMode">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <g v-if="music.playbackMode === 'shuffle'"><path d="M3 6h3c5 0 5 12 10 12h5M3 18h3c2 0 3-2 4-4M14 8c1-2 2-2 4-2h3M18 3l3 3-3 3M18 15l3 3-3 3"/></g>
      <g v-else-if="music.playbackMode === 'sequence'"><path d="M4 5h16M4 11h12M4 17h8M17 14l4 3-4 3z"/></g>
      <g v-else><path d="M5 7h14l-3-3M19 7l-3 3M19 17H5l3 3M5 17l3-3M21 11v3M3 13v-3"/><path v-if="music.playbackMode === 'repeat-one'" d="M11 10l2-1v6"/></g>
    </svg>
    <span>{{ music.modeInfo.label }}</span>
  </button>
</template>
