import { createSleepTimer } from '@/js/utils/sleep_timer.js'
import { computed, ref, watch, onScopeDispose } from 'vue'
import { defineStore } from 'pinia'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useUserStore } from '@/stores/user.js'
import { PLAYBACK_MODES, normalizeMode, playbackTarget, shuffledIndices, synchronizedPosition } from '@/js/utils/music_playback.js'

export const useMusicStore = defineStore('music', () => {
  const user = useUserStore()
  const sleepMode = ref('off'), sleepRemaining = ref(0)
  const sleepTimer = createSleepTimer({ onExpire: () => clear(), onChange: state => { sleepMode.value = state.mode; sleepRemaining.value = state.remaining } })
  const setSleepTimer = minutes => Boolean(current.value) && sleepTimer.start(minutes)
  const setSleepAfterTrack = () => { if(current.value) sleepTimer.afterTrack() }
  const cancelSleepTimer = () => sleepTimer.cancel()
  const checkSleepTimer = () => sleepTimer.check()
  if(typeof window !== 'undefined') window.addEventListener?.('focus',checkSleepTimer)
  if(typeof document !== 'undefined') document.addEventListener?.('visibilitychange',checkSleepTimer)
  onScopeDispose(() => { sleepTimer.cancel(); if(typeof window !== 'undefined') window.removeEventListener?.('focus',checkSleepTimer); if(typeof document !== 'undefined') document.removeEventListener?.('visibilitychange',checkSleepTimer) })
  const current = ref(null)
  const queue = ref([])
  const index = ref(-1)
  const isPlaying = ref(false)
  const progress = ref(0)
  const duration = ref(0)
  const playerError = ref('')
  const showDetails = ref(false)
  const showQueue = ref(false)
  const volume = ref(Math.min(1, Math.max(0, Number(localStorage.getItem('music-volume') ?? 0.8) || 0)))
  const personalMode = ref(normalizeMode(localStorage.getItem('music-playback-mode')))
  const listeningRoom = ref(null)
  const roomBusy = ref(false)
  const roomError = ref('')
  const syncStatus = ref('')
  const playbackMode = computed(() => listeningRoom.value?.mode || personalMode.value)
  const modeInfo = computed(() => PLAYBACK_MODES.find(mode => mode.value === playbackMode.value))
  const queuePosition = computed(() => queue.value.length ? index.value + 1 : 0)
  let player = null
  let playRequestId = 0
  let shuffleBag = []
  let shuffleHistory = []
  let shuffleCursor = -1
  let pollTimer = null
  let roomSession = 0
  let pollFailures = 0
  let activeEntry = null
  let pendingSeek = null
  let syncAnchor = null
  const detailsCache = new Map()
  const detailsRequests = new Map()
  const detailsLoading = ref(false), detailsError = ref('')
  let detailsSession = 0

  const apiBase = CONFIG_API.HTTP_URL.replace(/\/+$/, '')
  const mediaUrl = (url) => url && (/^https?:\/\//i.test(url) ? url : `${apiBase}${url.startsWith('/') ? '' : '/'}${url}`)
  const formatTime = (value) => {
    const seconds = Math.max(0, Math.floor(Number(value) || 0))
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
  }
  const tryPlay = async () => {
    const requestId = playRequestId
    try {
      await ensurePlayer().play()
      if (requestId === playRequestId) playerError.value = ''
    } catch (error) {
      if (requestId === playRequestId && error?.name !== 'AbortError') {
        playerError.value = error?.name === 'NotAllowedError'
          ? '浏览器需要你点击播放，点击后即可加入同步播放'
          : '音频暂时无法播放，请重试或切换歌曲'
        isPlaying.value = false
      }
    }
  }
  const targetPosition = () => syncAnchor
    ? synchronizedPosition(syncAnchor.position, syncAnchor.playing, (performance.now() - syncAnchor.receivedAt) / 1000, duration.value)
    : 0
  const applySeek = (value) => {
    if (!player || !Number.isFinite(value)) return
    pendingSeek = Math.max(0, value)
    if (player.readyState >= 1) {
      player.currentTime = duration.value > 0 ? Math.min(pendingSeek, duration.value) : pendingSeek
      progress.value = player.currentTime
      pendingSeek = null
    }
  }
  const reportDuration = () => {
    if (!listeningRoom.value || roomBusy.value || current.value?.duration || !Number.isFinite(duration.value) || duration.value <= 0) return
    void roomControl('metadata', { entry_id: activeEntry, duration: duration.value })
  }
  const ensurePlayer = () => {
    if (player) return player
    player = new Audio()
    player.preload = 'metadata'
    player.volume = volume.value
    player.addEventListener('timeupdate', () => { progress.value = player.currentTime; sleepTimer.check() })
    player.addEventListener('loadedmetadata', () => {
      duration.value = Number.isFinite(player.duration) ? player.duration : Number(current.value?.duration) || 0
      if (listeningRoom.value) applySeek(targetPosition())
      else if (pendingSeek !== null) applySeek(pendingSeek)
      reportDuration()
    })
    player.addEventListener('play', () => { isPlaying.value = true })
    player.addEventListener('pause', () => { isPlaying.value = false })
    player.addEventListener('error', () => {
      if (current.value) { playerError.value = '音频暂时无法播放，请检查文件或稍后重试'; isPlaying.value = false }
    })
    player.addEventListener('ended', () => {
      if(sleepTimer.trackEnded()) return
      if (listeningRoom.value) void roomControl('ended', { entry_id: activeEntry })
      else void step(1, true)
    })
    return player
  }
  const resetShuffle = () => { shuffleBag = []; shuffleHistory = index.value >= 0 ? [index.value] : []; shuffleCursor = shuffleHistory.length - 1 }
  const playLocal = async (song, songs, keepHistory = false) => {
    if (!song?.audio) return
    const requestId = ++playRequestId
    const audio = ensurePlayer()
    queue.value = songs?.length ? [...songs] : [song]
    if (!queue.value.some(item => item.id === song.id)) queue.value.push(song)
    index.value = queue.value.findIndex(item => item.id === song.id)
    current.value = song
    void loadDetails(song, roomSession, requestId)
    if (!keepHistory) resetShuffle()
    playerError.value = ''
    progress.value = 0
    pendingSeek = null
    duration.value = Number(song.duration) || 0
    audio.src = mediaUrl(song.audio)
    await tryPlay()
    if (requestId === playRequestId && isPlaying.value) {
      api.post(`/api/music/songs/${song.id}/play/`, {}, { skipAuthRefresh: true }).catch(() => {})
    }
  }
  const play = (song, songs = queue.value) => listeningRoom.value ? enqueueSong(song) : playLocal(song, songs)
  const toggle = () => {
    if (!current.value) return
    if (listeningRoom.value) {
      if (playerError.value && listeningRoom.value.is_playing) return tryPlay()
      return roomControl(listeningRoom.value.is_playing ? 'pause' : 'play')
    }
    if (ensurePlayer().paused) return tryPlay()
    player.pause()
  }
  const pause = () => listeningRoom.value ? roomControl('pause') : player?.pause()
  const step = async (direction, ended = false) => {
    if (listeningRoom.value) return roomControl(direction < 0 ? 'previous' : 'next')
    if (!queue.value.length) return
    let target
    if (playbackMode.value === 'shuffle') {
      if (direction < 0) { shuffleCursor = Math.max(0, shuffleCursor - 1); target = shuffleHistory[shuffleCursor] ?? index.value }
      else if (shuffleCursor + 1 < shuffleHistory.length) target = shuffleHistory[++shuffleCursor]
      else {
        if (!shuffleBag.length) shuffleBag = shuffledIndices(queue.value.length, index.value)
        if (shuffleBag.at(-1) === index.value && shuffleBag.length > 1) shuffleBag.unshift(shuffleBag.pop())
        target = shuffleBag.pop() ?? index.value
        shuffleHistory.push(target)
        if (shuffleHistory.length > 500) shuffleHistory.shift()
        shuffleCursor = shuffleHistory.length - 1
      }
    } else target = playbackTarget(playbackMode.value, index.value, queue.value.length, { direction, ended })
    if (target < 0) { player?.pause(); isPlaying.value = false; return }
    return playLocal(queue.value[target], queue.value, true)
  }
  const next = () => step(1)
  const previous = () => step(-1)
  const seek = (value) => listeningRoom.value ? roomControl('seek', { position: Number(value) }) : applySeek(Number(value))
  const setVolume = (value) => {
    volume.value = Math.min(1, Math.max(0, Number(value) || 0))
    if (player) player.volume = volume.value
    localStorage.setItem('music-volume', volume.value)
  }
  const setPlaybackMode = (value) => {
    const mode = normalizeMode(value)
    if (listeningRoom.value) return roomControl('mode', { mode })
    personalMode.value = mode
    localStorage.setItem('music-playback-mode', mode)
    resetShuffle()
  }
  const cycleMode = () => setPlaybackMode(PLAYBACK_MODES[(PLAYBACK_MODES.findIndex(m => m.value === playbackMode.value) + 1) % PLAYBACK_MODES.length].value)

  function rememberSongDetails(song) {
    detailsCache.set(song.id, song)
    if (detailsCache.size > 30) detailsCache.delete(detailsCache.keys().next().value)
    return song
  }
  async function getSongDetails(value, force = false) {
    const summary = typeof value === 'object' ? value : { id: value }
    if (!force && typeof summary.lyrics === 'string') return rememberSongDetails(summary)
    const cached = detailsCache.get(summary.id)
    if (!force && cached && (!summary.updated_at || summary.updated_at === cached.updated_at)) return cached
    if (detailsRequests.has(summary.id)) return detailsRequests.get(summary.id)
    const session = detailsSession
    const pending = api.get(`/api/music/songs/${summary.id}/`, { timeout: 10000 }).then(({ data }) => {
      if (session !== detailsSession) throw new Error('登录状态已变更')
      if (data.result !== 'success' || !data.song) throw new Error(data.result || '歌曲详情加载失败')
      return rememberSongDetails(data.song)
    }).finally(() => { if (detailsRequests.get(summary.id) === pending) detailsRequests.delete(summary.id) })
    detailsRequests.set(summary.id, pending)
    return pending
  }
  async function loadDetails(value, session, requestId = playRequestId, force = false) {
    const songId = typeof value === 'object' ? value.id : value
    detailsLoading.value = true; detailsError.value = ''
    try {
      const song = await getSongDetails(value, force)
      if (session === roomSession && requestId === playRequestId && current.value?.id === songId) current.value = { ...song, ...current.value, lyrics: song.lyrics, can_edit: song.can_edit }
    } catch { if (session === roomSession && requestId === playRequestId) detailsError.value = '歌词加载失败，可重试' }
    finally { if (session === roomSession && requestId === playRequestId) detailsLoading.value = false }
  }
  const reloadDetails = () => current.value && loadDetails(current.value.id, roomSession, playRequestId, true)
  function syncRoomState(state, latency = 0) {
    if (!listeningRoom.value || listeningRoom.value.id !== state.id || state.revision < listeningRoom.value.revision) return
    if(sleepMode.value === 'track' && activeEntry && (state.current_entry_id !== activeEntry || (!state.is_playing && duration.value > 0 && state.position >= duration.value))) { sleepTimer.trackEnded(); return }
    const oldQueue = listeningRoom.value.queue || []
    listeningRoom.value = { ...listeningRoom.value, ...state, queue: state.queue || oldQueue }
    const entries = listeningRoom.value.queue
    queue.value = entries.map(entry => entry.song)
    index.value = entries.findIndex(entry => entry.id === state.current_entry_id)
    const entry = entries[index.value]
    const audio = ensurePlayer()
    syncAnchor = { position: state.position + (state.is_playing ? Math.min(latency, 1) : 0), playing: state.is_playing, receivedAt: performance.now() }
    if (!entry) {
      audio.pause(); current.value = null; activeEntry = null; progress.value = 0; duration.value = 0
      return
    }
    const changed = activeEntry !== entry.id || audio.getAttribute('src') !== mediaUrl(entry.song.audio)
    if (changed) {
      ++playRequestId
      activeEntry = entry.id
      current.value = { ...entry.song }
      duration.value = Number(entry.song.duration) || 0
      progress.value = state.position
      playerError.value = ''
      audio.src = mediaUrl(entry.song.audio)
      void loadDetails(entry.song.id, roomSession)
    } else current.value = { ...current.value, ...entry.song }
    const target = targetPosition()
    if (changed || Math.abs(audio.currentTime - target) > 1.2) applySeek(target)
    if (state.is_playing && audio.paused) void tryPlay()
    else if (!state.is_playing && !audio.paused) audio.pause()
    reportDuration()
  }
  async function pollRoom(session) {
    if (session !== roomSession || !listeningRoom.value) return
    const start = performance.now()
    try {
      const { data } = await api.get(`/api/music/rooms/${listeningRoom.value.id}/`, { params: { since: listeningRoom.value.revision }, timeout: 8000 })
      if (session !== roomSession) return
      syncRoomState(data.state, (performance.now() - start) / 2000)
      pollFailures = 0; syncStatus.value = '已同步'
    } catch (error) {
      if (session !== roomSession) return
      if ([401, 404].includes(error?.response?.status)) {
        await leaveRoom(false)
        roomError.value = error?.response?.status === 404 ? '房间已被删除或已失效' : '登录已失效，请重新登录'
        return
      }
      pollFailures += 1; syncStatus.value = '正在重连'
    }
    if (session === roomSession && listeningRoom.value) pollTimer = window.setTimeout(() => void pollRoom(session), Math.min(10000, 2500 * (pollFailures + 1)))
  }
  async function enterRoom(state) {
    if (listeningRoom.value) void leaveRoom()
    player?.pause()
    const session = ++roomSession
    listeningRoom.value = { ...state, queue: [] }
    activeEntry = null; roomError.value = ''; syncStatus.value = '已同步'; pollFailures = 0
    syncRoomState(state)
    pollTimer = window.setTimeout(() => void pollRoom(session), 2500)
    localStorage.setItem('music-listening-room', state.id)
  }
  async function joinRoom(roomId) {
    if (listeningRoom.value?.id === Number(roomId)) return true
    ensurePlayer()
    roomError.value = ''
    const account = user.id
    const session = roomSession
    try {
      const { data } = await api.post(`/api/music/rooms/${roomId}/join/`, {}, { timeout: 8000 })
      if (user.id !== account || !user.isLogin() || session !== roomSession) return false
      await enterRoom(data.state)
      return true
    } catch (error) { roomError.value = error?.response?.data?.result || '加入房间失败，请稍后重试'; return false }
  }
  async function createRoom(name) {
    roomError.value = ''
    const account = user.id
    const session = roomSession
    try {
      const { data } = await api.post('/api/music/rooms/', { name }, { timeout: 8000 })
      if (user.id !== account || !user.isLogin() || session !== roomSession) return false
      await enterRoom(data.state)
      return true
    } catch (error) { roomError.value = error?.response?.data?.result || '创建房间失败，请稍后重试'; return false }
  }
  async function leaveRoom(notify = true) {
    const id = listeningRoom.value?.id
    ++roomSession
    window.clearTimeout(pollTimer)
    listeningRoom.value = null; activeEntry = null; syncAnchor = null; roomBusy.value = false; syncStatus.value = ''
    player?.pause(); isPlaying.value = false; pendingSeek = null; resetShuffle()
    localStorage.removeItem('music-listening-room')
    if (id && notify) {
      try { await api.delete(`/api/music/rooms/${id}/join/`, { skipAuthRefresh: true, timeout: 5000 }) } catch { /* Presence expires without a heartbeat. */ }
    }
  }
  async function roomControl(action, payload = {}) {
    if (!listeningRoom.value || roomBusy.value) return false
    roomBusy.value = true; roomError.value = ''
    const session = roomSession
    const start = performance.now()
    try {
      const { data } = await api.post(`/api/music/rooms/${listeningRoom.value.id}/control/`, {
        action, revision: listeningRoom.value.revision, ...payload,
      }, { timeout: 8000 })
      if (session !== roomSession) return false
      syncRoomState(data.state, (performance.now() - start) / 2000)
      syncStatus.value = '已同步'
      return true
    } catch (error) {
      if (session !== roomSession) return false
      if (error?.response?.data?.state) syncRoomState(error.response.data.state)
      if (!['ended', 'metadata'].includes(action)) roomError.value = error?.response?.data?.result || '操作失败，请重试'
      return false
    } finally { if (session === roomSession) roomBusy.value = false }
  }
  const enqueueSong = (song) => roomControl('enqueue', { song_id: song.id, request_id: crypto.randomUUID() })
  const enqueuePlaylist = (songs) => roomControl('enqueue', { song_ids: songs.map(song => song.id), request_id: crypto.randomUUID() })
  const selectEntry = (id) => roomControl('select', { entry_id: id })
  const removeEntry = (id) => roomControl('remove', { entry_id: id })
  const playQueueItem = (position) => listeningRoom.value ? selectEntry(listeningRoom.value.queue[position].id) : playLocal(queue.value[position], queue.value)
  const clear = () => {
    sleepTimer.cancel()
    void leaveRoom()
    ++playRequestId
    player?.pause()
    if (player) { player.removeAttribute('src'); player.load() }
    current.value = null; queue.value = []; index.value = -1; progress.value = 0; duration.value = 0
    playerError.value = ''; showDetails.value = false; showQueue.value = false; isPlaying.value = false
    detailsLoading.value = false; detailsError.value = ''
  }
  const toggleDetails = () => { showDetails.value = !showDetails.value; showQueue.value = false }
  watch(() => user.id, (value, old) => { if (value !== old) { detailsSession++; detailsCache.clear(); detailsRequests.clear(); if (current.value || listeningRoom.value) clear() } })

  return { sleepMode, sleepRemaining, setSleepTimer, setSleepAfterTrack, cancelSleepTimer, checkSleepTimer, current, queue, queuePosition, isPlaying, progress, duration, playerError, volume, showDetails, showQueue,
    playbackMode, modeInfo, listeningRoom, roomBusy, roomError, syncStatus, PLAYBACK_MODES,
    mediaUrl, formatTime, play, toggle, pause, next, previous, seek, setVolume, clear, toggleDetails,
    getSongDetails, rememberSongDetails, reloadDetails, detailsLoading, detailsError,
    setPlaybackMode, cycleMode, playQueueItem, joinRoom, createRoom, leaveRoom, enqueueSong, enqueuePlaylist, selectEntry, removeEntry }
})
