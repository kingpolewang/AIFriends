<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useMusicStore } from '@/stores/music.js'
import { useUploadProgress } from '@/js/utils/upload_progress.js'
import { onBeforeRouteLeave } from 'vue-router'
import ListeningRooms from '@/components/music/ListeningRooms.vue'
import PlaybackMode from '@/components/music/PlaybackMode.vue'

const songs = ref([])
const playlists = ref([])
const music = useMusicStore()
const query = ref('')
const sort = ref('latest')
const loading = ref(false)
const uploadOpen = ref(false)
const uploading = ref(false)
const transfer = useUploadProgress()
const uploadError = ref('')
const playlistName = ref('')
const upload = ref({ title: '', artist: '', album: '', genre: '', lyrics: '', lyrics_file: null, audio: null, cover: null })
const editOpen = ref(false)
const savingEdit = ref(false)
const creatingPlaylist = ref(false)
const editSong = ref(null)
const detailSong = ref(null)
const favorites = ref(JSON.parse(localStorage.getItem('music-favorites') || '[]'))
const loadError = ref('')

const apiBase = CONFIG_API.HTTP_URL.replace(/\/+$/, '')
const mediaUrl = (url) => url && (url.startsWith('http') ? url : `${apiBase}${url.startsWith('/') ? '' : '/'}${url}`)
const isFavorite = (id) => favorites.value.includes(id)
const filteredPlaylists = computed(() => playlists.value)
const fileSize = (file) => file ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : ''

async function loadSongs() {
  loading.value = true
  try {
    const { data } = await api.get('/api/music/songs/', { params: { q: query.value, sort: sort.value } })
    if (data.result === 'success') songs.value = data.songs
  } catch (error) {
    console.error('加载歌曲失败', error)
    loadError.value = '歌曲加载失败，请稍后重试'
  } finally { loading.value = false }
}
async function loadPlaylists() {
  try {
    const { data } = await api.get('/api/music/playlists/')
    if (data.result === 'success') playlists.value = data.playlists
  } catch (error) {
    console.error('加载歌单失败', error)
    loadError.value = loadError.value || '歌单加载失败，请稍后重试'
  }
}
function play(song) {
  if (music.listeningRoom) return music.enqueueSong(song)
  if (music.current?.id === song.id) return music.toggle()
  music.play(song, songs.value)
}
function playPlaylist(playlist) {
  if (!playlist.songs?.length) return
  if (music.listeningRoom) return music.enqueuePlaylist(playlist.songs)
  if (music.current?.id === playlist.songs[0].id && music.queue.length === playlist.songs.length &&
      music.queue.every((song, index) => song.id === playlist.songs[index].id)) return music.toggle()
  music.play(playlist.songs[0], playlist.songs)
}
function toggleFavorite(song) {
  favorites.value = isFavorite(song.id) ? favorites.value.filter(id => id !== song.id) : [...favorites.value, song.id]
  localStorage.setItem('music-favorites', JSON.stringify(favorites.value))
}
async function uploadSong() {
  if (!upload.value.audio || uploading.value) return
  if (upload.value.audio.size > 100 * 1024 * 1024) { uploadError.value = '音频不能超过100MB'; return }
  if (upload.value.cover?.size > 10 * 1024 * 1024) { uploadError.value = '封面不能超过10MB'; return }
  if (upload.value.lyrics_file?.size > 2 * 1024 * 1024) { uploadError.value = '歌词不能超过2MB'; return }
  uploading.value = true
  uploadError.value = ''
  const body = new FormData()
  transfer.reset(upload.value.audio.size + (upload.value.cover?.size || 0) + (upload.value.lyrics_file?.size || 0))
  Object.entries(upload.value).forEach(([key, value]) => value && body.append(key, value))
  try {
    const { data } = await api.post('/api/music/songs/', body, {
      timeout: 10 * 60 * 1000,
      onUploadProgress: transfer.onProgress,
    })
    if (data.result !== 'success') throw new Error(data.result || '上传失败')
    songs.value.unshift(data.song)
    uploadOpen.value = false
    upload.value = { title: '', artist: '', album: '', genre: '', lyrics: '', lyrics_file: null, audio: null, cover: null }
  } catch (error) {
    uploadError.value = error?.response?.status === 413 ? '服务器拒绝了大文件，请检查服务器上传大小限制' : error?.response?.data?.result || error?.message || '上传失败，请稍后重试'
  } finally {
    uploading.value = false
  }
}
function closeUpload() { if (!uploading.value) uploadOpen.value = false }
onBeforeRouteLeave(() => {
  if (uploading.value) { uploadError.value = '音乐正在上传，请等待完成后切换页面'; return false }
})
function openEdit(song) { if (!song.can_edit) return; editSong.value = { ...song, lyrics_file: null }; editOpen.value = true }
async function saveEdit() {
  if (!editSong.value || savingEdit.value) return
  savingEdit.value = true
  const body = new FormData()
  ;['title', 'artist', 'album', 'genre', 'lyrics'].forEach(key => body.append(key, editSong.value[key] || ''))
  if (editSong.value.lyrics_file) body.append('lyrics_file', editSong.value.lyrics_file)
  try {
    const { data } = await api.patch(`/api/music/songs/${editSong.value.id}/`, body)
    if (data.result !== 'success') throw new Error(data.result)
    const index = songs.value.findIndex(item => item.id === data.song.id)
    if (index >= 0) songs.value[index] = data.song
    if (music.current?.id === data.song.id) music.current = data.song
    editOpen.value = false
  } catch (error) { loadError.value = error?.response?.data?.result || '歌曲保存失败，请重试' }
  finally { savingEdit.value = false }
}
async function createPlaylist() {
  if (!playlistName.value.trim() || creatingPlaylist.value) return
  creatingPlaylist.value = true
  try {
    const { data } = await api.post('/api/music/playlists/', { name: playlistName.value })
    if (data.result !== 'success') throw new Error(data.result)
    playlists.value.unshift(data.playlist); playlistName.value = ''
  } catch (error) { loadError.value = error?.response?.data?.result || '歌单创建失败，请重试' }
  finally { creatingPlaylist.value = false }
}
async function addToPlaylist(playlist, song) {
  const { data } = await api.post(`/api/music/playlists/${playlist.id}/songs/`, { song_id: song.id })
  if (data.result === 'success') Object.assign(playlist, data.playlist)
}
async function removeSong(song) {
  if (!confirm(`删除《${song.title}》？`)) return
  await api.delete(`/api/music/songs/${song.id}/`)
  songs.value = songs.value.filter(item => item.id !== song.id)
  if (music.current?.id === song.id && !music.listeningRoom) music.clear()
}
onMounted(() => { void Promise.allSettled([loadSongs(), loadPlaylists()]) })
</script>

<template>
  <div class="page-container music-page pb-32">
    <div class="flex flex-wrap gap-3 items-center mb-8">
      <div><h1 class="text-4xl font-bold">音乐空间</h1><p class="opacity-60 mt-1">听喜欢的歌，也把它分享给此刻在线的人</p></div>
      <div class="ml-auto flex gap-2">
        <input v-model="query" @keyup.enter="loadSongs" class="input input-bordered rounded-full" placeholder="搜索歌曲、歌手、专辑、歌词或上传者" />
        <select v-model="sort" @change="loadSongs" class="select select-bordered rounded-full"><option value="latest">最新上传</option><option value="popular">最多播放</option></select>
        <button class="btn btn-primary rounded-full" @click="uploadOpen = true">＋ 上传音乐</button>
      </div>
    </div>
    <div v-if="loadError" class="alert alert-warning mb-5"><span>{{ loadError }}</span><button class="btn btn-sm" @click="loadError = ''; loadSongs(); loadPlaylists()">重试</button></div>

    <ListeningRooms />
    <div class="music-library-toolbar"><div><h2>音乐库</h2><span>{{ music.listeningRoom ? '点一首歌，加入共同队列' : '选择歌曲，按你喜欢的方式播放' }}</span></div><PlaybackMode /></div>
    <div class="grid grid-cols-1 lg:grid-cols-[1fr_300px] gap-6">
      <section class="glass-card p-5">
        <div v-if="loading" class="flex justify-center p-12"><span class="loading loading-spinner text-primary"></span></div>
        <div v-else-if="!songs.length" class="text-center opacity-60 py-16">还没有歌曲，上传第一首吧</div>
        <div v-for="song in songs" :key="song.id" class="music-song-row flex items-center gap-4 p-3 rounded-2xl group">
          <button class="btn btn-primary btn-sm" :class="!music.listeningRoom && 'btn-circle'" :disabled="music.roomBusy" :title="music.listeningRoom ? '为房间点歌' : '播放歌曲'" @click="play(song)">{{ music.listeningRoom ? '点歌' : music.current?.id === song.id && music.isPlaying ? '❚❚' : '▶' }}</button>
          <img v-if="song.cover" :src="mediaUrl(song.cover)" class="w-12 h-12 rounded-xl object-cover" /><div v-else class="w-12 h-12 rounded-xl bg-gradient-to-br from-primary to-secondary flex items-center justify-center text-xl">♫</div>
          <div class="min-w-0 flex-1 cursor-pointer" @click="detailSong = song"><div class="music-song-title font-bold truncate">{{ song.title }}</div><div class="music-song-meta text-sm truncate">{{ song.artist }} · {{ song.album || '单曲' }} · {{ song.uploader?.username || '未知上传者' }}</div></div>
          <span class="music-song-stats text-xs hidden sm:block">{{ song.genre || '未分类' }} · {{ song.play_count }} 次播放</span>
          <button class="btn btn-ghost btn-sm" :class="isFavorite(song.id) && 'text-error'" @click="toggleFavorite(song)">{{ isFavorite(song.id) ? '♥' : '♡' }}</button>
          <div class="dropdown dropdown-end"><button type="button" tabindex="0" class="btn btn-ghost btn-sm" :aria-label="`${song.title}的更多操作`">•••</button><ul tabindex="0" class="music-song-menu dropdown-content menu rounded-box shadow w-52 z-10"><li><button type="button" @click="detailSong = song">查看详情/歌词</button></li><li v-for="playlist in filteredPlaylists" :key="playlist.id"><button type="button" @click="addToPlaylist(playlist, song)">加入「{{ playlist.name }}」</button></li><li v-if="song.can_edit"><button type="button" @click="openEdit(song)">编辑歌曲信息</button></li><li v-if="song.can_edit" class="music-danger"><button type="button" @click="removeSong(song)">删除歌曲</button></li><li v-else class="disabled"><span>仅上传者可编辑或删除</span></li></ul></div>
        </div>
      </section>

      <aside class="space-y-5">
        <div class="glass-card p-5"><div class="flex items-center justify-between mb-3"><h2 class="font-bold text-xl">我的歌单</h2><span class="text-xs opacity-50">{{ playlists.length }} 个</span></div><form @submit.prevent="createPlaylist" class="join w-full mb-4"><input v-model="playlistName" class="input input-bordered join-item w-full" placeholder="新建歌单" /><button class="btn btn-primary join-item" :disabled="creatingPlaylist">{{ creatingPlaylist ? '创建中…' : '创建' }}</button></form><div v-for="playlist in playlists" :key="playlist.id" class="p-3 rounded-xl bg-base-200/60 mb-2"><div class="flex items-start justify-between gap-2"><div class="min-w-0"><div class="font-bold truncate">{{ playlist.name }}</div><div class="text-xs opacity-60 mt-0.5">{{ playlist.song_count }} 首 · {{ playlist.is_public ? '公开' : '私密' }}</div></div><button class="btn btn-primary btn-xs shrink-0" :disabled="!playlist.songs?.length || music.roomBusy" @click="playPlaylist(playlist)">{{ music.listeningRoom ? '点播歌单' : music.current?.id === playlist.songs?.[0]?.id && music.isPlaying ? '暂停' : '播放歌单' }}</button></div><div v-if="playlist.songs?.length" class="mt-2 space-y-1"><div v-for="item in playlist.songs.slice(0, 3)" :key="item.id" class="text-xs truncate">♪ {{ item.title }}</div><div v-if="playlist.songs.length > 3" class="text-[11px] opacity-50">还有 {{ playlist.songs.length - 3 }} 首歌曲</div></div><div v-else class="text-xs opacity-50 mt-2">歌单还是空的，去歌曲列表添加吧</div></div></div>
      </aside>
    </div>
  </div>

  <dialog :open="uploadOpen" class="modal music-modal"><div class="modal-box"><h3 class="font-bold text-xl mb-1">上传音乐</h3><p class="text-sm opacity-60 mb-4">请分别选择音频、图片封面和歌词文本，音频为必填项。</p><fieldset :disabled="uploading" class="grid gap-3"><input v-model="upload.title" class="input input-bordered" placeholder="歌曲名称（必填）" /><input v-model="upload.artist" class="input input-bordered" placeholder="艺术家/歌手" /><div class="grid grid-cols-2 gap-3"><input v-model="upload.album" class="input input-bordered" placeholder="专辑" /><input v-model="upload.genre" class="input input-bordered" placeholder="流派" /></div><div class="rounded-xl border-2 border-primary/30 bg-primary/5 p-3"><div class="font-semibold text-primary mb-1">🎵 上传音频文件 <span class="text-error">*</span></div><input type="file" accept="audio/*,.mp3,.wav,.ogg,.m4a,.aac,.flac" class="file-input file-input-bordered w-full" @change="upload.audio = $event.target.files[0]" /><div v-if="upload.audio" class="text-xs mt-2 text-success">已选择音频：{{ upload.audio.name }}（{{ fileSize(upload.audio) }}）</div></div><div class="rounded-xl border border-base-300 p-3"><div class="font-semibold mb-1">🖼️ 上传图片封面 <span class="text-xs opacity-50">（可选）</span></div><input type="file" accept="image/*" class="file-input file-input-bordered w-full" @change="upload.cover = $event.target.files[0]" /><div v-if="upload.cover" class="text-xs mt-2 text-success">已选择图片：{{ upload.cover.name }}（{{ fileSize(upload.cover) }}）</div></div><div class="rounded-xl border border-base-300 p-3"><div class="font-semibold mb-1">📝 上传歌词文本 <span class="text-xs opacity-50">（可选）</span></div><textarea v-model="upload.lyrics" class="textarea textarea-bordered w-full mb-2" rows="3" placeholder="也可以直接粘贴歌词"></textarea><input type="file" accept=".txt,.lrc,text/plain" class="file-input file-input-bordered w-full" @change="upload.lyrics_file = $event.target.files[0]" /><div v-if="upload.lyrics_file" class="text-xs mt-2 text-success">已选择歌词：{{ upload.lyrics_file.name }}</div></div></fieldset><div v-if="uploadError" class="alert alert-error mt-4" role="alert">{{ uploadError }}</div><div v-if="uploading" class="transfer-status mt-4" role="status" aria-live="polite"><div class="flex justify-between gap-2"><strong>{{ transfer.processing.value ? '服务器保存中' : '正在传输文件' }}</strong><span>{{ transfer.percent.value }}%</span></div><progress class="progress progress-primary w-full my-2" :value="transfer.percent.value" max="100" aria-label="音乐上传进度"></progress><p>{{ transfer.summary.value }}</p><small>{{ transfer.remaining.value }}</small></div><div class="modal-action"><button class="btn"  :disabled="uploading" @click="closeUpload">取消</button><button class="btn btn-primary" :disabled="!upload.audio || uploading" @click="uploadSong">{{ uploading ? (transfer.processing.value ? '保存中…' : '上传中…') : '上传音乐' }}</button></div></div><div class="modal-backdrop"><button type="button" :disabled="uploading" @click="closeUpload" aria-label="关闭上传窗口">关闭</button></div></dialog>
  <dialog :open="editOpen" class="modal music-modal"><div class="modal-box"><h3 class="font-bold text-xl">编辑歌曲信息</h3><div v-if="editSong" class="grid gap-3 mt-4"><input v-model="editSong.title" class="input input-bordered" placeholder="歌曲名称" /><input v-model="editSong.artist" class="input input-bordered" placeholder="歌手" /><div class="grid grid-cols-2 gap-3"><input v-model="editSong.album" class="input input-bordered" placeholder="专辑" /><input v-model="editSong.genre" class="input input-bordered" placeholder="流派" /></div><textarea v-model="editSong.lyrics" class="textarea textarea-bordered" rows="5" placeholder="歌词"></textarea><input type="file" accept=".txt,.lrc,text/plain" class="file-input file-input-bordered w-full" @change="editSong.lyrics_file = $event.target.files[0]" /></div><div class="modal-action"><button class="btn"  :disabled="savingEdit" @click="editOpen = false">取消</button><button class="btn btn-primary"  :disabled="savingEdit" @click="saveEdit">{{ savingEdit ? '保存中…' : '保存' }}</button></div></div></dialog>
  <dialog :open="Boolean(detailSong)" class="modal music-modal"><div v-if="detailSong" class="modal-box"><div class="flex gap-4 items-center"><img v-if="detailSong.cover" :src="mediaUrl(detailSong.cover)" class="w-20 h-20 rounded-2xl object-cover" /><div><h3 class="font-bold text-2xl">{{ detailSong.title }}</h3><p class="opacity-60">{{ detailSong.artist }} · {{ detailSong.album || '单曲' }}</p><p class="text-sm opacity-60 mt-1">上传者：{{ detailSong.uploader?.username || '未知' }}</p></div></div><div class="divider">歌词</div><pre class="whitespace-pre-wrap max-h-72 overflow-y-auto text-sm leading-7">{{ detailSong.lyrics || '暂无歌词' }}</pre><div class="modal-action"><button class="btn" @click="detailSong = null">关闭</button></div></div></dialog>
</template>
