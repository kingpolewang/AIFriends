<script setup>
import CollapsiblePanel from '@/components/common/CollapsiblePanel.vue'
import { shareLink } from '@/js/utils/share.js'
import ImageUrlInput from '@/components/common/ImageUrlInput.vue'
import VideoAudioImport from '@/components/music/VideoAudioImport.vue'
import { useUserStore } from '@/stores/user.js'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import SearchResults from '@/components/common/SearchResults.vue'
import { normalizeSearch } from '@/js/utils/search.js'
import { usePagedSearch } from '@/js/utils/paged_search.js'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useMusicStore } from '@/stores/music.js'
import { useUploadProgress } from '@/js/utils/upload_progress.js'
import { onBeforeRouteLeave } from 'vue-router'
import ListeningRooms from '@/components/music/ListeningRooms.vue'
import PlaybackMode from '@/components/music/PlaybackMode.vue'

const route = useRoute(), router = useRouter()
const query = computed(() => normalizeSearch(route.query.q))
const sort = computed({ get: () => ['latest','popular'].includes(route.query.sort) ? route.query.sort : query.value ? 'relevance' : 'latest', set: value => router.replace({ query: { ...route.query, sort: value } }) })
const { items: songs, loading, hasMore, error: songError, loadMore: loadMoreSongs, reload: loadSongs, remove: removeRow } = usePagedSearch({
  url: '/api/music/songs/', key: 'songs', pageSize: 30, sources: [query, sort], params: () => ({ q: query.value, sort: sort.value }),
})
const user = useUserStore(), videoImport = ref(null), coverUrlBusy = ref(false), editCoverBusy = ref(false), savingPlaylistCover = ref(null)
const playlists = ref([])
const music = useMusicStore()
const uploadOpen = ref(false)
const uploading = ref(false)
const transfer = useUploadProgress()
const uploadError = ref('')
const playlistImageBusy = ref(false)
const playlistName = ref(''), playlistPublic = ref(false), playlistScope = ref('all'), playlistEditor = ref(null), playlistBusy = ref(false), importPanel = ref(null), shareNotice = ref('')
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
const filteredPlaylists = computed(() => playlists.value.filter(row => Number(row.owner_id) === Number(user.id)))
const visiblePlaylists = computed(() => playlists.value.filter(row => playlistScope.value === 'all' || (playlistScope.value === 'mine' ? Number(row.owner_id) === Number(user.id) : row.is_public)))
const fileSize = (file) => typeof file === 'string' ? '外部链接' : file ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : ''

async function loadPlaylists() {
  try {
    const { data } = await api.get('/api/music/playlists/', { params: { summary: 1 } })
    if (data.result === 'success') playlists.value = data.playlists
  } catch (error) {
    console.error('加载歌单失败', error)
    loadError.value = loadError.value || '歌单加载失败，请稍后重试'
  }
}
function retryLists() {
  if (songError.value) void loadMoreSongs()
  if (loadError.value) { loadError.value = ''; void loadPlaylists() }
}
function play(song) {
  if (music.listeningRoom) return music.enqueueSong(song)
  if (music.current?.id === song.id) return music.toggle()
  music.play(song, songs.value)
}
async function playPlaylist(playlist) {
  if (!playlist.songs_loaded) { try { const { data } = await api.get(`/api/music/playlists/${playlist.id}/`); Object.assign(playlist, data.playlist) } catch { loadError.value = '歌单读取失败'; return } }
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
  if (!upload.value.audio || uploading.value || coverUrlBusy.value) return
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
    await loadSongs()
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
const editLoading = ref(false), detailLoading = ref(false), detailError = ref('')
let detailVersion = 0, disposed = false
onBeforeUnmount(() => { disposed = true; detailVersion++ })
async function showSongDetails(song, force = false) {
  const version = ++detailVersion
  detailSong.value = song; detailLoading.value = true; detailError.value = ''
  try { const full = await music.getSongDetails(song, force); if (!disposed && version === detailVersion && detailSong.value?.id === song.id) detailSong.value = full }
  catch { if (!disposed && version === detailVersion) detailError.value = '歌曲详情加载失败，请重试' }
  finally { if (!disposed && version === detailVersion) detailLoading.value = false }
}
async function openEdit(song) {
  if (!song.can_edit || editLoading.value) return
  editLoading.value = true
  try { const full = await music.getSongDetails(song); if (!disposed) { editSong.value = { ...full, lyrics_file: null, coverFile: null }; editOpen.value = true } }
  catch { if (!disposed) loadError.value = '无法读取完整歌曲信息，请重试后编辑' }
  finally { editLoading.value = false }
}
async function saveEdit() {
  if (!editSong.value || savingEdit.value || editCoverBusy.value) return
  if (editSong.value.coverFile?.size > 10 * 1024 * 1024) { loadError.value = '封面不能超过10MB'; return }
  savingEdit.value = true
  const body = new FormData()
  ;['title', 'artist', 'album', 'genre', 'lyrics'].forEach(key => body.append(key, editSong.value[key] || ''))
  if (editSong.value.lyrics_file) body.append('lyrics_file', editSong.value.lyrics_file)
  if (editSong.value.coverFile) body.append('cover', editSong.value.coverFile)
  try {
    const { data } = await api.patch(`/api/music/songs/${editSong.value.id}/`, body)
    if (data.result !== 'success') throw new Error(data.result)
    const index = songs.value.findIndex(item => item.id === data.song.id)
    if (index >= 0) songs.value[index] = data.song
    music.rememberSongDetails(data.song)
    if (music.current?.id === data.song.id) music.current = data.song
    editOpen.value = false
    await loadSongs()
  } catch (error) { loadError.value = error?.response?.data?.result || '歌曲保存失败，请重试' }
  finally { savingEdit.value = false }
}
async function savePlaylistCover(playlist) {
  if (!playlist.coverFile || savingPlaylistCover.value || playlist.coverUrlBusy) return
  if (playlist.coverFile.size > 10 * 1024 * 1024) { loadError.value = '封面不能超过10MB'; return }
  savingPlaylistCover.value = playlist.id
  const data = new FormData(); data.append('cover', playlist.coverFile)
  try { const response = await api.patch(`/api/music/playlists/${playlist.id}/`, data); if (response.data.result !== 'success') throw new Error(response.data.result); Object.assign(playlist, response.data.playlist); playlist.coverFile = null }
  catch (problem) { loadError.value = problem?.response?.data?.result || problem.message || '歌单封面保存失败' }
  finally { savingPlaylistCover.value = null }
}
async function createPlaylist() {
  if (!playlistName.value.trim() || creatingPlaylist.value) return
  creatingPlaylist.value = true
  try {
    const { data } = await api.post('/api/music/playlists/', { name: playlistName.value, is_public: playlistPublic.value })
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
  removeRow(song.id)
  if (music.current?.id === song.id && !music.listeningRoom) music.clear()
}

async function copySong(song) { shareNotice.value = await shareLink(`/music/share/${song.id}`, song.title) }
async function openPlaylist(playlist) {
  try { const { data } = await api.get(`/api/music/playlists/${playlist.id}/`); playlistEditor.value = { ...data.playlist, coverFile: null } }
  catch (e) { loadError.value = e.response?.data?.result || '歌单加载失败' }
}
async function changePlaylist(action, songId, direction) {
  if (playlistBusy.value || playlistImageBusy.value || !playlistEditor.value) return
  const list = playlistEditor.value
  playlistBusy.value = true
  try {
    if (action === 'save') {
      const body = new FormData(); body.append('name', list.name); body.append('description', list.description); body.append('is_public', String(list.is_public)); if (list.coverFile) body.append('cover', list.coverFile)
      const { data } = await api.patch(`/api/music/playlists/${list.id}/`, body); playlistEditor.value = data.playlist
    } else if (action === 'remove') {
      await api.delete(`/api/music/playlists/${list.id}/songs/${songId}/`); await openPlaylist(list)
    } else if (action === 'move') {
      const ids = list.songs.map(row => row.id), index = ids.indexOf(songId), target = index + direction
      if (target < 0 || target >= ids.length) return
      ;[ids[index], ids[target]] = [ids[target], ids[index]]
      const { data } = await api.post(`/api/music/playlists/${list.id}/order/`, { song_ids: ids }); playlistEditor.value = data.playlist
    } else if (action === 'copy') {
      const { data } = await api.post(`/api/music/playlists/${list.id}/copy/`); playlistEditor.value = data.playlist
    } else if (action === 'delete') {
      if (!confirm('删除歌单？歌曲文件仍会保留。')) return
      await api.delete(`/api/music/playlists/${list.id}/`); playlistEditor.value = null
    }
    await loadPlaylists()
  } catch (e) { loadError.value = e.response?.data?.result || '歌单操作失败，请刷新后重试' }
  finally { playlistBusy.value = false }
}

onMounted(loadPlaylists)
</script>

<template>
  <div class="page-container music-page pb-32">
    <div class="flex flex-wrap gap-3 items-center mb-8">
      <div><h1 class="text-4xl font-bold">音乐空间</h1><p class="opacity-60 mt-1">听喜欢的歌，也把它分享给此刻在线的人</p></div>
      <div class="ml-auto flex gap-2">
        <select v-model="sort" aria-label="歌曲排序" class="select select-bordered rounded-full"><option v-if="query" value="relevance">最相关</option><option value="latest">最新上传</option><option value="popular">最多播放</option></select>
        <button class="btn btn-outline rounded-full" @click="importPanel.open(); videoImport.open()">视频转音乐</button><button class="btn btn-primary rounded-full" @click="uploadOpen = true">＋ 上传音乐</button>
      </div>
    </div>
    <p v-if="shareNotice" class="mb-3 text-sm" role="status">{{ shareNotice }}</p><SearchResults :query="query" :count="songs.length" /><div v-if="loadError || songError" class="alert alert-warning mb-5"><span>{{ loadError || songError }}</span><button class="btn btn-sm" @click="retryLists">重试</button></div>

    <CollapsiblePanel id="listening-rooms" title="一起听歌 · 房间"><ListeningRooms /></CollapsiblePanel>
    <CollapsiblePanel ref="importPanel" id="video-audio-import" title="视频链接转音乐"><VideoAudioImport ref="videoImport" @imported="loadSongs" /></CollapsiblePanel><div class="music-library-toolbar"><div><h2>音乐库</h2><span>{{ music.listeningRoom ? '点一首歌，加入共同队列' : '选择歌曲，按你喜欢的方式播放' }}</span></div><PlaybackMode /></div>
    <div class="grid grid-cols-1 lg:grid-cols-[1fr_300px] gap-6">
      <section class="glass-card p-5">
        <div v-if="loading && !songs.length" class="flex justify-center p-12"><span class="loading loading-spinner text-primary"></span></div>
        <div v-else-if="!songs.length && !songError" class="text-center opacity-60 py-16">{{ query ? '没有匹配歌曲，可尝试歌名、歌手或歌词片段。' : '还没有歌曲，上传第一首吧' }}</div>
        <div v-for="song in songs" :key="song.id" class="music-song-row flex items-center gap-4 p-3 rounded-2xl group">
          <button class="btn btn-primary btn-sm" :class="!music.listeningRoom && 'btn-circle'" :disabled="music.roomBusy" :title="music.listeningRoom ? '为房间点歌' : '播放歌曲'" @click="play(song)">{{ music.listeningRoom ? '点歌' : music.current?.id === song.id && music.isPlaying ? '❚❚' : '▶' }}</button>
          <img v-if="song.cover" :src="mediaUrl(song.cover)" class="w-12 h-12 rounded-xl object-cover" /><div v-else class="w-12 h-12 rounded-xl bg-gradient-to-br from-primary to-secondary flex items-center justify-center text-xl">♫</div>
          <div class="min-w-0 flex-1 cursor-pointer" @click="showSongDetails(song)"><div class="music-song-title font-bold truncate">{{ song.title }}</div><div class="music-song-meta text-sm truncate">{{ song.artist }} · {{ song.album || '单曲' }} · {{ song.uploader?.username || '未知上传者' }}</div></div>
          <span class="music-song-stats text-xs hidden sm:block">{{ song.genre || '未分类' }} · {{ song.play_count }} 次播放</span>
          <button class="btn btn-ghost btn-sm" :class="isFavorite(song.id) && 'text-error'" @click="toggleFavorite(song)">{{ isFavorite(song.id) ? '♥' : '♡' }}</button>
          <div class="dropdown dropdown-end"><button type="button" tabindex="0" class="btn btn-ghost btn-sm" :aria-label="`${song.title}的更多操作`">•••</button><ul tabindex="0" class="music-song-menu dropdown-content menu rounded-box shadow w-52 z-10"><li><button type="button" @click="showSongDetails(song)">查看详情/歌词</button></li><li><button type="button" @click="copySong(song)">分享单曲 · 免登录收听</button></li><li v-for="playlist in filteredPlaylists" :key="playlist.id"><button type="button" @click="addToPlaylist(playlist, song)">加入「{{ playlist.name }}」</button></li><li v-if="song.can_edit"><button type="button" :disabled="editLoading" @click="openEdit(song)">{{ editLoading ? '读取中…' : '编辑歌曲信息' }}</button></li><li v-if="song.can_edit" class="music-danger"><button type="button" @click="removeSong(song)">删除歌曲</button></li><li v-else class="disabled"><span>仅上传者可编辑或删除</span></li></ul></div>
        </div>
        <div v-if="hasMore && !songError" class="flex justify-center mt-4"><button class="btn btn-outline btn-sm" :disabled="loading" @click="loadMoreSongs">{{ loading ? '加载中…' : '加载更多歌曲' }}</button></div>
      </section>

      <aside class="space-y-5">
        <div class="glass-card p-4 playlist-library"><div class="flex items-center justify-between mb-3"><h2 class="font-bold text-lg">歌单</h2><select v-model="playlistScope" class="select select-sm" aria-label="歌单范围"><option value="all">全部</option><option value="mine">我的歌单</option><option value="public">公开歌单</option></select></div><form @submit.prevent="createPlaylist" class="grid gap-2 mb-4"><input v-model="playlistName" maxlength="80" class="input input-bordered w-full" placeholder="新建歌单" /><label class="text-sm"><input v-model="playlistPublic" type="checkbox" /> 公开展示歌单</label><button class="btn btn-primary btn-sm" :disabled="creatingPlaylist">{{ creatingPlaylist ? '创建中…' : '创建歌单' }}</button></form><div v-for="playlist in visiblePlaylists" :key="playlist.id" class="playlist-card"><img v-if="playlist.cover" :src="mediaUrl(playlist.cover)" alt="" /><div><strong>{{ playlist.name }}</strong><p>{{ playlist.song_count }} 首 · {{ playlist.is_public ? '公开' : '私密' }} · {{ playlist.owner_name }}</p><div class="flex gap-2 mt-2"><button class="btn btn-primary btn-xs" :disabled="!playlist.song_count || music.roomBusy" @click="playPlaylist(playlist)">播放</button><button class="btn btn-outline btn-xs" @click="openPlaylist(playlist)">查看 / 管理</button></div></div></div></div>
      </aside>
    </div>
  </div>


  <dialog :open="Boolean(playlistEditor)" class="modal music-modal"><div v-if="playlistEditor" class="modal-box"><h3 class="font-bold text-xl mb-4">{{ playlistEditor.name }}</h3><fieldset :disabled="playlistBusy" class="grid gap-3"><template v-if="Number(playlistEditor.owner_id) === Number(user.id)"><input v-model="playlistEditor.name" maxlength="80" class="input input-bordered" aria-label="歌单名称" /><textarea v-model="playlistEditor.description" maxlength="240" class="textarea textarea-bordered" placeholder="歌单简介"></textarea><label><input v-model="playlistEditor.is_public" type="checkbox" /> 在公开歌单中展示</label><label>封面图片<input type="file" accept="image/*" @change="playlistEditor.coverFile = $event.target.files[0]" /></label><ImageUrlInput :disabled="playlistBusy" @busy="playlistImageBusy = $event" @select="playlistEditor.coverFile = $event" /><button class="btn btn-primary btn-sm" :disabled="playlistImageBusy" @click="changePlaylist('save')">保存歌单设置</button></template><div class="playlist-track-list"><div v-for="(item,index) in playlistEditor.songs" :key="item.id" class="playlist-track"><button @click="music.play(item, playlistEditor.songs)" :title="item.artist">{{ index + 1 }}. {{ item.title }}</button><span v-if="Number(playlistEditor.owner_id) === Number(user.id)"><button :disabled="index === 0" @click="changePlaylist('move', item.id, -1)" aria-label="上移">↑</button><button :disabled="index === playlistEditor.songs.length-1" @click="changePlaylist('move', item.id, 1)" aria-label="下移">↓</button><button @click="changePlaylist('remove', item.id)">移除</button></span></div></div><div class="flex flex-wrap gap-2"><button class="btn btn-outline btn-sm" @click="changePlaylist('copy')">复制为我的私密歌单</button><button v-if="Number(playlistEditor.owner_id) === Number(user.id)" class="btn btn-outline btn-sm" @click="changePlaylist('delete')">删除歌单</button></div></fieldset><div class="modal-action"><button class="btn" :disabled="playlistBusy" @click="playlistEditor = null">关闭</button></div></div></dialog>
  <dialog :open="uploadOpen" class="modal music-modal"><div class="modal-box"><h3 class="font-bold text-xl mb-1">上传音乐</h3><p class="text-sm opacity-60 mb-4">请分别选择音频、图片封面和歌词文本，音频为必填项。</p><fieldset :disabled="uploading" class="grid gap-3"><input v-model="upload.title" class="input input-bordered" placeholder="歌曲名称（必填）" /><input v-model="upload.artist" class="input input-bordered" placeholder="艺术家/歌手" /><div class="grid grid-cols-2 gap-3"><input v-model="upload.album" class="input input-bordered" placeholder="专辑" /><input v-model="upload.genre" class="input input-bordered" placeholder="流派" /></div><div class="rounded-xl border-2 border-primary/30 bg-primary/5 p-3"><div class="font-semibold text-primary mb-1">🎵 上传音频文件 <span class="text-error">*</span></div><input type="file" accept="audio/*,.mp3,.wav,.ogg,.m4a,.aac,.flac" class="file-input file-input-bordered w-full" @change="upload.audio = $event.target.files[0]" /><div v-if="upload.audio" class="text-xs mt-2 text-success">已选择音频：{{ upload.audio.name }}（{{ fileSize(upload.audio) }}）</div></div><div class="rounded-xl border border-base-300 p-3"><div class="font-semibold mb-1">🖼️ 上传图片封面 <span class="text-xs opacity-50">（可选）</span></div><input type="file" accept="image/*" class="file-input file-input-bordered w-full" @change="upload.cover = $event.target.files[0]" /><ImageUrlInput :disabled="uploading" label="从链接导入歌曲封面" @busy="coverUrlBusy = $event" @select="upload.cover = $event" /><div v-if="upload.cover" class="text-xs mt-2 text-success">已选择图片：{{ upload.cover.name }}（{{ fileSize(upload.cover) }}）</div></div><div class="rounded-xl border border-base-300 p-3"><div class="font-semibold mb-1">📝 上传歌词文本 <span class="text-xs opacity-50">（可选）</span></div><textarea v-model="upload.lyrics" class="textarea textarea-bordered w-full mb-2" rows="3" placeholder="也可以直接粘贴歌词"></textarea><input type="file" accept=".txt,.lrc,text/plain" class="file-input file-input-bordered w-full" @change="upload.lyrics_file = $event.target.files[0]" /><div v-if="upload.lyrics_file" class="text-xs mt-2 text-success">已选择歌词：{{ upload.lyrics_file.name }}</div></div></fieldset><div v-if="uploadError" class="alert alert-error mt-4" role="alert">{{ uploadError }}</div><div v-if="uploading" class="transfer-status mt-4" role="status" aria-live="polite"><div class="flex justify-between gap-2"><strong>{{ transfer.processing.value ? '服务器保存中' : '正在传输文件' }}</strong><span>{{ transfer.percent.value }}%</span></div><progress class="progress progress-primary w-full my-2" :value="transfer.percent.value" max="100" aria-label="音乐上传进度"></progress><p>{{ transfer.summary.value }}</p><small>{{ transfer.remaining.value }}</small></div><div class="modal-action"><button class="btn"  :disabled="uploading" @click="closeUpload">取消</button><button class="btn btn-primary" :disabled="!upload.audio || uploading || coverUrlBusy" @click="uploadSong">{{ uploading ? (transfer.processing.value ? '保存中…' : '上传中…') : '上传音乐' }}</button></div></div><div class="modal-backdrop"><button type="button" :disabled="uploading" @click="closeUpload" aria-label="关闭上传窗口">关闭</button></div></dialog>
  <dialog :open="editOpen" class="modal music-modal"><div class="modal-box"><h3 class="font-bold text-xl">编辑歌曲信息</h3><div v-if="editSong" class="grid gap-3 mt-4"><input v-model="editSong.title" class="input input-bordered" placeholder="歌曲名称" /><input v-model="editSong.artist" class="input input-bordered" placeholder="歌手" /><div class="grid grid-cols-2 gap-3"><input v-model="editSong.album" class="input input-bordered" placeholder="专辑" /><input v-model="editSong.genre" class="input input-bordered" placeholder="流派" /></div><label>图片封面<input type="file" accept="image/*" class="file-input file-input-bordered w-full" @change="editSong.coverFile = $event.target.files[0]" /></label><ImageUrlInput :disabled="savingEdit" label="从链接更换歌曲封面" @busy="editCoverBusy = $event" @select="editSong.coverFile = $event" /><span v-if="editSong.coverFile" class="text-xs opacity-70">已选择：{{ editSong.coverFile.name }}</span><textarea v-model="editSong.lyrics" class="textarea textarea-bordered" rows="5" placeholder="歌词"></textarea><input type="file" accept=".txt,.lrc,text/plain" class="file-input file-input-bordered w-full" @change="editSong.lyrics_file = $event.target.files[0]" /></div><div class="modal-action"><button class="btn"  :disabled="savingEdit" @click="editOpen = false">取消</button><button class="btn btn-primary"  :disabled="savingEdit || editCoverBusy" @click="saveEdit">{{ savingEdit ? '保存中…' : '保存' }}</button></div></div></dialog>
  <dialog :open="Boolean(detailSong)" class="modal music-modal"><div v-if="detailSong" class="modal-box"><div class="flex gap-4 items-center"><img v-if="detailSong.cover" :src="mediaUrl(detailSong.cover)" class="w-20 h-20 rounded-2xl object-cover" /><div><h3 class="font-bold text-2xl">{{ detailSong.title }}</h3><p class="opacity-60">{{ detailSong.artist }} · {{ detailSong.album || '单曲' }}</p><p class="text-sm opacity-60 mt-1">上传者：{{ detailSong.uploader?.username || '未知' }}</p></div></div><div class="divider">歌词</div><p v-if="detailLoading" role="status">正在读取歌词…</p><p v-else-if="detailError" role="alert">{{ detailError }} <button class="btn btn-sm" @click="showSongDetails(detailSong, true)">重试</button></p><pre v-else class="whitespace-pre-wrap max-h-72 overflow-y-auto text-sm leading-7">{{ detailSong.lyrics || '暂无歌词' }}</pre><div class="modal-action"><button class="btn" @click="detailSong = null">关闭</button></div></div></dialog>
</template>
