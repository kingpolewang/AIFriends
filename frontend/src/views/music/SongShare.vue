<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute } from 'vue-router'
import api from '@/js/http/api.js'
import { useMusicStore } from '@/stores/music.js'
import { shareLink } from '@/js/utils/share.js'
const route = useRoute(), music = useMusicStore(), song = ref(null), error = ref(''), loading = ref(true), notice = ref('')
const controller = new AbortController()
onMounted(async () => { try { const { data } = await api.get(`/api/music/share/${route.params.song_id}/`, { signal: controller.signal, skipAuthRefresh: true }); song.value = data.song } catch (e) { if (e.code !== 'ERR_CANCELED') error.value = e.response?.status === 404 ? '这首歌曲已被删除' : '歌曲暂时无法读取，请刷新重试' } finally { loading.value = false } })
onBeforeUnmount(() => controller.abort())
async function copy() { notice.value = await shareLink(`/music/share/${song.value.id}`, song.value.title) }
async function play() { if (music.current?.id === song.value.id) await music.toggle(); else await music.play(song.value, [song.value]); void api.post(`/api/music/share/${song.value.id}/`, {}, { skipAuthRefresh: true }).catch(() => {}) }
</script>
<template><main class="page-container song-share-page"><p v-if="loading" role="status">正在读取分享歌曲…</p><p v-else-if="error" role="alert">{{ error }}</p><article v-else-if="song" class="shared-song"><img v-if="song.cover" :src="music.mediaUrl(song.cover)" :alt="song.title" /><div v-else class="share-cover">♫</div><div><small>单曲分享 · 无需登录即可收听</small><h1>{{ song.title }}</h1><p>{{ song.artist }} · {{ song.album || '单曲' }}</p><p>上传者：{{ song.uploader?.username }}</p><div class="share-actions"><button class="btn btn-primary" @click="play">{{ music.current?.id === song.id && music.isPlaying ? '暂停' : '播放歌曲' }}</button><button class="btn btn-outline" @click="copy">复制分享链接</button></div><p role="status">{{ notice }}</p><pre>{{ song.lyrics || '暂无歌词' }}</pre></div></article></main></template>
<style scoped>.song-share-page { color: var(--ui-text); }.shared-song { display: grid; grid-template-columns: minmax(180px,320px) minmax(0,1fr); gap: 2rem; padding: 2rem; background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); }.shared-song > img,.share-cover { width: 100%; aspect-ratio: 1; border-radius: var(--ui-radius); object-fit: cover; }.share-cover { display: grid; place-items: center; font-size: 5rem; background: var(--ui-control); color: var(--ui-primary); }h1 { font-size: clamp(1.6rem,4vw,2.5rem); margin-block: .6rem; font-weight: 700; }p,small { color: var(--ui-muted); line-height: 1.8; }pre { font: inherit; white-space: pre-wrap; max-height: 50vh; overflow-y: auto; line-height: 2; margin-top: 1.4rem; }.share-actions { display: flex; flex-wrap: wrap; gap: .6rem; margin-block: 1rem; }@media(max-width:650px) { .shared-song { grid-template-columns: 1fr; padding: 1rem; }.shared-song > img,.share-cover { max-width: 220px; margin-inline: auto; } }</style>
