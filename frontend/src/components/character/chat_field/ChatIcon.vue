<script setup>
defineProps({ name: { type: String, required: true } })

const paths = {
  back: 'm15 18-6-6 6-6',
  call: 'M7 3H5a2 2 0 0 0-2 2 16 16 0 0 0 16 16 2 2 0 0 0 2-2v-2l-5-2-2 2a12 12 0 0 1-7-7l2-2-2-5Z',
  hangup: 'M3 15v-3c4.5-5.3 13.5-5.3 18 0v3h-5v-3a11 11 0 0 0-8 0v3Z',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  close: 'm6 6 12 12M6 18 18 6',
  smile: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM8 14a5 5 0 0 0 8 0M8 9h.01M16 9h.01',
  mic: 'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0V5ZM5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-3 0h6',
  micOff: 'm3 3 18 18M9 9v3a3 3 0 0 0 4.5 2.6M15 10V5a3 3 0 0 0-5-2.2M5 11v1a7 7 0 0 0 12 4.9M19 12v-1M12 19v3m-3 0h6',
  volume: 'M11 4 5 9H2v6h3l6 5V4Zm4 5a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12',
  volumeOff: 'M11 4 5 9H2v6h3l6 5V4Zm5 5 6 6m0-6-6 6',
  copy: 'M9 9h11v12H9zM16 6V3H4v13h2',
  refresh: 'M20 11a8 8 0 1 0-2 6m2-12v6h-6',
  send: 'M12 19V5m-6 6 6-6 6 6',
  stop: 'M7 7h10v10H7z',
  pause: 'M9 5v14m6-14v14',
  play: 'm8 5 12 7-12 7V5Z',
}
</script>

<template>
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
    :stroke-width="name === 'more' ? 2.8 : 1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]" />
  </svg>
</template>
