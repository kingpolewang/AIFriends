<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useUserStore } from '@/stores/user.js'
import { useMusicStore } from '@/stores/music.js'
import { usePagedSearch } from '@/js/utils/paged_search.js'
import { useUploadProgress } from '@/js/utils/upload_progress.js'
import { shareLink } from '@/js/utils/share.js'
import { cinemaPosition, mergeCinemaMessages, isPlaybackPage } from '@/js/utils/cinema_sync.js'
import ImageUrlInput from '@/components/common/ImageUrlInput.vue'
import { createVideoSourceController, VIDEO_SOURCE_TYPES } from '@/js/utils/video_source.js'
import CollapsiblePanel from '@/components/common/CollapsiblePanel.vue'

const route = useRoute(), router = useRouter(), user = useUserStore(), music = useMusicStore()
const query = ref(''), scope = ref('all'), category = ref(''), sort = ref('latest')
const { items: movies, loading, error: listError, hasMore, loadMore, reload } = usePagedSearch({ url:'/api/cinema/movies/', key:'movies', pageSize:24,
  sources:[query,scope,category,sort], params:() => ({q:query.value,scope:scope.value,category:category.value,sort:sort.value}) })
const video = ref(null), current = ref(null), favorite = ref(false), error = ref(''), notice = ref(''), playing = ref(false), position = ref(0), duration = ref(0), rate = ref(1)
const volume = ref(Math.max(0,Math.min(1,Number(localStorage.getItem('cinema-volume') || .8))))
const room = ref(null), rooms = ref([]), members = ref([]), messages = ref([]), roomName = ref(''), message = ref(''), chatBox = ref(null)
const roomBusy = ref(false), sending = ref(false), roomLoading = ref(false), theater = ref(false), tvMode = ref(false)
const resolvedPlayback = ref(null), resolving = ref(false), playbackError = ref(''), previewBusy = ref(false), previewInfo = ref('')
const chatError = ref(''), chatStatus = ref('连接中'), followChat = ref(true), unreadCount = ref(0), chatCollapsed = ref(false)
const historyBusy = ref(false), historyMore = ref(true)
const uploadOpen = ref(false), uploading = ref(false), editMode = ref(false), imageBusy = ref(false)
const form = ref({title:'',description:'',category:'电影',source_url:'',source_type:'auto',video:null,cover:null,is_public:true})
const transfer = useUploadProgress(), categories = ['电影','电视剧','动漫','纪录片','音乐现场','其他']
const canControl = computed(() => !room.value || room.value.can_control)
const needsResolve = computed(() => current.value && isPlaybackPage(current.value.source,current.value.source_type || 'auto'))
const source = computed(() => mediaUrl(resolvedPlayback.value && resolvedPlayback.value.movie_id===current.value?.id ? resolvedPlayback.value.source : needsResolve.value ? '' : current.value?.source))
const playbackType = computed(() => resolvedPlayback.value && resolvedPlayback.value.movie_id===current.value?.id ? resolvedPlayback.value.source_type : current.value?.source_type || 'auto')
function setVolume() { if(video.value)video.value.volume=volume.value; localStorage.setItem('cinema-volume',String(volume.value)) }
const time = seconds => `${Math.floor((Number(seconds)||0)/60)}:${String(Math.floor((Number(seconds)||0)%60)).padStart(2,'0')}`
const invitation = computed(() => Number(route.query.room) || null)
const mediaUrl = value => value ? (/^https?:\/\//i.test(value) ? value : `${CONFIG_API.HTTP_URL.replace(/\/+$/,'')}${value.startsWith('/')?'':'/'}${value}`) : ''
const videoSourceController = createVideoSourceController({onError:message=>{if(!disposed)playbackError.value=message}})
watch([video,source,playbackType,()=>current.value?.id], ([element,url,type])=>{void videoSourceController.attach(element,url,type)}, {flush:'post'})
watch([()=>current.value?.id,()=>current.value?.source,()=>current.value?.source_type],()=>{void resolveCurrentMovie()}, {flush:'post'})
let roomRefreshes = 0
let timer, pollController, sourceController, disposed = false, session = 0, switching = 0, lastSave = 0, messageKey = null, sourceVersion = 0

async function resolveCurrentMovie() {
  const own=++sourceVersion, movie=current.value
  sourceController?.abort(); resolvedPlayback.value=null; playbackError.value=''; resolving.value=false
  if (!movie || !isPlaybackPage(movie.source,movie.source_type || 'auto')) return
  resolving.value=true; sourceController=new AbortController()
  try {
    const {data}=await api.get(`/api/cinema/movies/${movie.id}/playback/`,{signal:sourceController.signal,timeout:60000})
    if(!disposed && own===sourceVersion) resolvedPlayback.value={...data.playback,movie_id:movie.id}
  } catch(e) { if(!disposed && own===sourceVersion && e.code!=='ERR_CANCELED') playbackError.value=e.response?.data?.result || '片源解析失败，请刷新片源或检查原站是否能播放' }
  finally { if(own===sourceVersion) resolving.value=false }
}
async function previewSource() {
  if(previewBusy.value || !form.value.source_url.trim()) return
  const url=form.value.source_url.trim(); previewBusy.value=true; previewInfo.value=''
  try {
    const {data}=await api.post('/api/cinema/resolve/',{url},{timeout:60000})
    if(form.value.source_url.trim()!==url || disposed) return
    if(!form.value.title.trim()) form.value.title=data.playback.title || '新视频'
    form.value.source_type='page'; previewInfo.value=`已找到 ${data.playback.source_type.toUpperCase()} 片源，保存时保留网页链接，播放时重新解析。`
  } catch(e) { if(form.value.source_url.trim()===url) previewInfo.value=e.response?.data?.result || '解析失败，请检查原站播放情况' }
  finally { previewBusy.value=false }
}
function retryPlayback() {
  if(needsResolve.value) { void resolveCurrentMovie(); return }
  playbackError.value=''
  void videoSourceController.attach(video.value,source.value,playbackType.value)
}
const messageTime = value => { const date=new Date(value); return Number.isNaN(date.getTime()) ? '' : date.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}) }
function onChatScroll() { const node=chatBox.value; if(node) followChat.value=node.scrollHeight-node.scrollTop-node.clientHeight<60; if(followChat.value) unreadCount.value=0 }
async function scrollChat(force=false) { await nextTick(); if(chatBox.value && (force || followChat.value) && !chatCollapsed.value) { chatBox.value.scrollTop=chatBox.value.scrollHeight; unreadCount.value=0; followChat.value=true } }
function toggleChat() { chatCollapsed.value=!chatCollapsed.value; if(!chatCollapsed.value) void scrollChat(true) }
function appendEmoji(emoji) { if(message.value.length+emoji.length<=1000) { message.value+=emoji; messageKey=null } }
function startChat() { if(!current.value?.is_public) { error.value='边看边聊需要公开视频，请先编辑视频并开启公开展示'; return } roomName.value=`${current.value.title.slice(0,75)} · 一起看`; void createRoom() }
async function loadHistory() {
  if(!room.value || historyBusy.value) return
  const own=session,id=room.value.id, node=chatBox.value, height=node?.scrollHeight || 0, top=node?.scrollTop || 0
  historyBusy.value=true
  try {
    const {data}=await api.get(`/api/cinema/rooms/${id}/messages/`,{params:{before_id:messages.value[0]?.id || 0},timeout:10000})
    if(own!==session || disposed) return
    // Keep loaded history within the same 250-message UI budget without dropping it immediately.
    messages.value=[...new Map([...data.messages,...messages.value].map(item=>[item.id,item])).values()].sort((a,b)=>a.id-b.id).slice(0,250)
    historyMore.value=data.has_more && messages.value.length<250
    await nextTick(); if(node) node.scrollTop=top+node.scrollHeight-height
  } catch(e) { if(own===session) chatError.value=e.response?.data?.result || '历史消息暂时无法读取' }
  finally { if(own===session) historyBusy.value=false }
}

async function loadRooms() {
  try { const {data} = await api.get('/api/cinema/rooms/', {timeout:10000}); if (!disposed) rooms.value=data.rooms }
  catch { if (!disposed) error.value='房间列表暂时无法读取，请刷新重试' }
}
async function saveProgress(played = false) {
  if (!current.value || room.value || !video.value) return
  try { await api.post(`/api/cinema/movies/${current.value.id}/preference/`, {position:video.value.currentTime || 0, duration:video.value.duration || 0, played}, {timeout:8000}) } catch {}
}
async function selectMovie(movie) {
  if (room.value) { if (canControl.value) await control('movie',{movie_id:movie.id}); return }
  await saveProgress()
  const version = ++switching
  try {
    const {data} = await api.get(`/api/cinema/movies/${movie.id}/`, {timeout:10000})
    if (disposed || version !== switching) return
    current.value=data.movie; favorite.value=data.preference.favorite; position.value=data.preference.position; duration.value=data.movie.duration || 0
    rate.value=1; error.value=''; if(music.listeningRoom) await music.leaveRoom(); else music.pause(); await nextTick()
  } catch(e) { if (!disposed && version===switching) error.value=e.response?.data?.result || '视频已删除或无法读取' }
}
function metadata() {
  if (!video.value || resolving.value || !source.value) return
  duration.value=Number.isFinite(video.value.duration) ? video.value.duration : current.value?.duration || 0
  video.value.volume=volume.value
  if (room.value && current.value && duration.value > 0 && !current.value.duration) {
    void api.post(`/api/cinema/movies/${current.value.id}/preference/`,{position:Math.min(room.value.position,duration.value),duration:duration.value},{timeout:8000}).catch(()=>{})
  }
  if (room.value) void applyState(room.value, true)
  else if (position.value > 0 && position.value < duration.value) video.value.currentTime=position.value
}
function tick() {
  position.value=video.value?.currentTime || 0
  if (!room.value && performance.now()-lastSave>15000) { lastSave=performance.now(); void saveProgress() }
}
async function toggle() {
  if (!video.value || !current.value) return
  if (room.value) return control(room.value.is_playing?'pause':'play')
  if (video.value.paused) { if(music.listeningRoom) await music.leaveRoom(); else music.pause(); try { await video.value.play(); void saveProgress(true) } catch { error.value='浏览器暂时无法播放，请检查视频格式或点击原生播放按钮' } }
  else { video.value.pause(); void saveProgress() }
}
async function seek(value) { if (!canControl.value) return; if (room.value) await control('seek',{position:Number(value)}); else if(video.value) video.value.currentTime=Number(value) }
async function changeRate(value) { if (!canControl.value) return; if(room.value) await control('rate',{rate:Number(value)}); else { rate.value=Number(value); if(video.value)video.value.playbackRate=rate.value } }
async function favoriteMovie() {
  if (!current.value) return
  const id=current.value.id
  try { const {data}=await api.post(`/api/cinema/movies/${id}/preference/`, {position:video.value?.currentTime || 0,favorite:!favorite.value}); if(current.value?.id===id) favorite.value=data.favorite }
  catch { error.value='收藏未保存，请重试' }
}
async function fullScreen() { try { await video.value?.parentElement.requestFullscreen() } catch { notice.value='当前浏览器不支持全屏，可使用系统全屏模式' } }
async function pictureInPicture() { try { if(document.pictureInPictureElement) await document.exitPictureInPicture(); else await video.value?.requestPictureInPicture() } catch { notice.value='当前浏览器或视频不支持画中画' } }
async function cast() {
  try { if(video.value?.webkitShowPlaybackTargetPicker) video.value.webkitShowPlaybackTargetPicker(); else if(video.value?.remote) await video.value.remote.prompt(); else notice.value='当前浏览器未提供投屏接口，请用支持投屏的 Chrome / Safari，并连接同一网络中的电视。' }
  catch { notice.value='未连接到电视。请检查同一网络、设备与浏览器投屏支持，再重试。' }
}
function shortcuts(event) {
  if (event.target.closest('input,textarea,select,button') || !video.value) return
  if ([' ','k','ArrowLeft','ArrowRight','f','m'].includes(event.key)) event.preventDefault()
  if ([' ','k'].includes(event.key)) void toggle()
  if (event.key==='ArrowLeft') void seek(Math.max(0,position.value-10))
  if (event.key==='ArrowRight') void seek(Math.min(duration.value,position.value+10))
  if (event.key==='f') void fullScreen()
  if (event.key==='m') video.value.muted=!video.value.muted
}
async function applyState(state, force = false) {
  if (disposed || !room.value || state.id !== room.value.id) return
  if (state.revision < room.value.revision) return
  if (!('movie' in state)) state={...state,movie:state.movie_id === room.value.movie?.id ? room.value.movie : null}
  room.value=state; rate.value=state.playback_rate
  if (!state.movie) { current.value=null; video.value?.pause(); return }
  const changed=current.value?.id!==state.movie.id || current.value?.source!==state.movie.source || current.value?.source_type!==state.movie.source_type
  if (changed) { current.value=state.movie; duration.value=state.movie.duration || 0; await nextTick() }
  if (!video.value || resolving.value || !source.value) return
  const target=cinemaPosition(state,0,duration.value)
  try {
    video.value.playbackRate=state.playback_rate
    if (video.value.readyState >= 1 && (force || changed || Math.abs(video.value.currentTime-target)>1.5)) video.value.currentTime=target
    if(state.is_playing && video.value.paused) { if(music.listeningRoom) await music.leaveRoom(); else music.pause(); await video.value.play() }
    if(!state.is_playing && !video.value.paused) video.value.pause()
  } catch { notice.value='已同步房间。浏览器需要一次手动授权，请点击“允许同步播放”。' }
}
async function poll() {
  if (!room.value || roomLoading.value || disposed) return
  roomLoading.value=true; const ownSession=session, id=room.value.id
  pollController=new AbortController()
  try {
    const started=performance.now(), after=messages.value.at(-1)?.id || 0
    const {data}=await api.get(`/api/cinema/rooms/${id}/`,{params:{after_id:after,since:room.value.revision},signal:pollController.signal,timeout:10000})
    if(disposed || session!==ownSession) return
    members.value=data.members
    const existing=new Set(messages.value.map(item=>item.id))
    const added=data.messages.filter(item=>!existing.has(item.id) && item.user_id!==Number(user.id)).length
    messages.value=mergeCinemaMessages(messages.value,data.messages)
    chatStatus.value='已连接'
    if(!followChat.value || chatCollapsed.value) unreadCount.value+=added
    data.state.position=cinemaPosition(data.state,(performance.now()-started)/2000,data.state.movie?.duration || current.value?.duration)
    if(!roomBusy.value) await applyState(data.state)
    if(data.messages.length) await scrollChat()
  } catch(e) {
    if(!disposed && session===ownSession && e.code!=='ERR_CANCELED') {
      if([403,404].includes(e.response?.status)) { room.value=null; members.value=[]; error.value='观影房间已关闭，请选择其他房间' }
      else { chatStatus.value='重连中'; notice.value='房间同步暂时中断，正在尝试恢复…' }
    }
  } finally { if(session===ownSession) roomLoading.value=false }
}
async function joinRoom(id) {
  if(roomBusy.value) return
  roomBusy.value=true
  try {
    await leaveRoom(false)
    const own=session
    const {data}=await api.post(`/api/cinema/rooms/${id}/join/`)
    if(disposed || own!==session) { void api.delete(`/api/cinema/rooms/${id}/join/`).catch(()=>{}); return }
    session++; switching++; room.value=data.state; messages.value=[]; members.value=[]; followChat.value=true; historyMore.value=true; notice.value='已加入房间；可以边看边聊。'
    await applyState(data.state,true); await router.replace({query:{...route.query,room:id}}); await poll()
  } catch(e) { error.value=e.response?.data?.result || '加入房间失败' }
  finally { roomBusy.value=false }
}
async function createRoom() {
  if(roomBusy.value || !roomName.value.trim()) return
  roomBusy.value=true
  const own=session
  try {
    const {data}=await api.post('/api/cinema/rooms/', {name:roomName.value,movie_id:current.value?.is_public ? current.value.id : null})
    if(disposed || own!==session) { void api.delete(`/api/cinema/rooms/${data.state.id}/join/`).catch(()=>{}); return }
    await leaveRoom(false); session++; switching++; room.value=data.state; messages.value=[]; roomName.value=''; followChat.value=true; historyMore.value=true; chatCollapsed.value=false; await applyState(data.state,true)
    await router.replace({query:{...route.query,room:data.state.id}}); await loadRooms(); await poll()
  } catch(e) { error.value=e.response?.data?.result || '创建房间失败' }
  finally { roomBusy.value=false }
}
async function leaveRoom(clearQuery=true) {
  const id=room.value?.id; session++; switching++; pollController?.abort(); room.value=null; messages.value=[]; members.value=[]
  roomLoading.value=false; historyBusy.value=false; sending.value=false; unreadCount.value=0; chatError.value=''; chatStatus.value='连接中'; message.value=''; messageKey=null
  if(id) try { await api.delete(`/api/cinema/rooms/${id}/join/`) } catch {}
  if(clearQuery && !disposed) { const query={...route.query}; delete query.room; await router.replace({query}) }
}
async function control(action,values={}) {
  if(!room.value || roomBusy.value) return
  const id=room.value.id, ownSession=session
  roomBusy.value=true
  try { const {data}=await api.post(`/api/cinema/rooms/${id}/control/`,{action,revision:room.value.revision,...values}); if(session===ownSession) await applyState(data.state,true) }
  catch(e) { if(session===ownSession) { if(e.response?.data?.state) await applyState(e.response.data.state,true); error.value=e.response?.data?.result || '操作未同步，请重试' } }
  finally { roomBusy.value=false }
}
async function send() {
  if(!room.value || sending.value || !message.value.trim()) return
  const text=message.value, id=room.value.id, ownSession=session; messageKey ||= crypto.randomUUID(); sending.value=true
  chatError.value=''
  try {
    const {data}=await api.post(`/api/cinema/rooms/${id}/messages/`,{text,request_id:messageKey},{timeout:10000})
    if(session===ownSession) {
      if(data.message) messages.value=mergeCinemaMessages(messages.value,[data.message])
      if(message.value===text) { message.value=''; messageKey=null }
      await scrollChat(true); void poll()
    }
  } catch(e) { if(session===ownSession) chatError.value=e.response?.data?.result || '消息发送失败，内容已保留，可重试' }
  finally { if(session===ownSession) sending.value=false }
}
async function deleteRoom(item) {
  if(!confirm(`删除房间「${item.name}」？视频文件会保留。`)) return
  try { await api.delete(`/api/cinema/rooms/${item.id}/`); if(room.value?.id===item.id) await leaveRoom(); await loadRooms() } catch(e) { error.value=e.response?.data?.result || '房间删除失败' }
}
function openUpload(edit=false) {
  editMode.value=edit
  previewInfo.value=''
  form.value=edit && current.value ? {...current.value,source_url:'',video:null,cover:null} : {title:'',description:'',category:'电影',source_url:'',source_type:'auto',video:null,cover:null,is_public:true}
  uploadOpen.value=true
}
async function saveMovie() {
  if(uploading.value || imageBusy.value) return
  if(!form.value.title.trim() || (!editMode.value && !form.value.video && !form.value.source_url)) { error.value='填写视频标题并选择视频文件或直链'; return }
  uploading.value=true; transfer.reset(form.value.video?.size || 0)
  const body=new FormData()
  for(const key of ['title','description','category','is_public','cover','source_type']) if(form.value[key]!==null)body.append(key,form.value[key])
  if(form.value.video) body.append('video',form.value.video)
  else if(form.value.source_url.trim()) body.append('source_url',form.value.source_url)
  try {
    const options={timeout:30*60*1000,onUploadProgress:transfer.onProgress}
    const {data}=editMode.value ? await api.patch(`/api/cinema/movies/${form.value.id}/`,body,options) : await api.post('/api/cinema/movies/',body,options)
    if(data.result!=='success') throw new Error(data.result)
    uploadOpen.value=false; await reload(); if(!room.value) await selectMovie(data.movie)
  } catch(e) { error.value=e.response?.status===413 ? '服务器拒绝了视频大小，请检查 Nginx 上传上限，或改用视频直链' : e.response?.data?.result || e.message || '视频保存失败' }
  finally { uploading.value=false }
}
async function removeMovie() {
  if(!current.value?.can_edit || !confirm('删除这个视频及本站上传文件？')) return
  try { await api.delete(`/api/cinema/movies/${current.value.id}/`); current.value=null; await reload() } catch(e) { error.value=e.response?.data?.result || '视频删除失败' }
}
onBeforeRouteLeave(() => { if(uploading.value) { error.value='视频正在上传，请等待完成后再离开'; return false } })
function onVisibility() { if(!document.hidden && room.value) void poll() }
onMounted(() => { void loadRooms(); document.addEventListener?.('visibilitychange',onVisibility); timer=setInterval(() => { if(!document.hidden) { if(room.value) void poll(); if(++roomRefreshes % 15 === 0) void loadRooms() } },1000) })
onBeforeUnmount(() => { void saveProgress(); disposed=true; sourceVersion++; sourceController?.abort(); videoSourceController.destroy(); switching++; clearInterval(timer); pollController?.abort(); document.removeEventListener?.('visibilitychange',onVisibility); video.value?.pause(); void leaveRoom(false) })
</script>

<template>
  <main class="page-container cinema-page" :class="{'is-theater':theater,'is-tv':tvMode}">
    <header class="cinema-heading">
      <div><span class="cinema-eyebrow">WATCH TOGETHER</span><h1>同步影院</h1><p>选一部喜欢的电影，和朋友边看边聊。</p></div>
      <div class="cinema-actions">
        <button class="btn btn-primary btn-sm" @click="openUpload()">＋ 添加视频</button>
        <button class="btn btn-outline btn-sm" @click="tvMode=!tvMode">{{tvMode?'退出电视模式':'电视模式'}}</button>
      </div>
    </header>
    <div v-if="error || listError" class="cinema-feedback" role="alert"><span>{{error || listError}}</span><button @click="error=''; reload()">重试 / 关闭</button></div>
    <p v-if="notice" class="cinema-notice" role="status">{{notice}}</p>

    <div v-if="current || room" class="cinema-watch-grid" :class="{'is-chat-collapsed':room && chatCollapsed}">
      <section v-if="current" class="cinema-player-card" @keydown="shortcuts" tabindex="0" aria-label="视频播放器，空格播放，左右键快进，F全屏">
        <div class="cinema-screen">
          <video ref="video" :poster="mediaUrl(current.cover)" :controls="!room" playsinline preload="metadata" x-webkit-airplay="allow" @loadedmetadata="metadata" @timeupdate="tick" @play="playing=true" @pause="playing=false"></video>
          <div v-if="resolving" class="cinema-source-overlay" role="status"><span class="cinema-spinner"></span><strong>正在获取播放地址</strong><p>首次解析可能需要几秒钟</p></div>
          <div v-else-if="playbackError" class="cinema-source-overlay cinema-source-error" role="alert"><strong>片源暂时无法播放</strong><p>{{playbackError}}</p><button class="btn btn-primary btn-sm" @click="retryPlayback">重新获取片源</button><a v-if="needsResolve" :href="current.source" target="_blank" rel="noopener noreferrer">在原站打开 ↗</a></div>
        </div>
        <div class="cinema-controls">
          <button class="btn btn-primary btn-sm" :disabled="!canControl || roomBusy || resolving || Boolean(playbackError)" @click="toggle">{{playing?'暂停':'播放'}}</button>
          <span class="cinema-time">{{time(position)}} / {{time(duration)}}</span>
          <input class="cinema-seek" :value="position" :max="duration || 86400" :disabled="!canControl || roomBusy || resolving" type="range" min="0" step=".1" aria-label="播放进度" @change="seek($event.target.value)" />
          <select :value="rate" :disabled="!canControl || roomBusy" aria-label="播放速度" @change="changeRate($event.target.value)"><option v-for="n in [.5,.75,1,1.25,1.5,2]" :key="n" :value="n">{{n}}×</option></select>
          <input v-model.number="volume" class="cinema-volume" type="range" min="0" max="1" step=".05" aria-label="音量" @input="setVolume" />
          <button @click="theater=!theater">{{theater?'标准':'宽屏'}}</button><button @click="pictureInPicture">画中画</button><button @click="cast">投屏</button><button @click="fullScreen">全屏</button>
        </div>
        <button v-if="room?.is_playing && !playing" class="cinema-enable" :disabled="resolving" @click="applyState(room,true)">允许同步播放</button>
        <div class="cinema-video-info">
          <div class="cinema-title-copy"><div class="cinema-video-kicker"><span>{{current.category}}</span><span v-if="needsResolve">网页片源 · {{resolvedPlayback?.source_type?.toUpperCase() || '待解析'}}</span></div><h2>{{current.title}}</h2><p>{{current.owner_name}} 上传 · {{current.play_count}} 次播放</p></div>
          <div class="cinema-actions">
            <button class="btn btn-outline btn-xs" @click="favoriteMovie">{{favorite?'已收藏':'收藏'}}</button>
            <button v-if="needsResolve" class="btn btn-outline btn-xs" :disabled="resolving" @click="resolveCurrentMovie">刷新片源</button>
            <a v-if="needsResolve" class="cinema-small-button" :href="current.source" target="_blank" rel="noopener noreferrer">原站 ↗</a>
            <button v-if="current.can_edit" class="cinema-small-button" @click="openUpload(true)">编辑</button><button v-if="current.can_edit" class="cinema-small-button" @click="removeMovie">删除</button>
          </div>
        </div>
        <details v-if="current.description"><summary>视频简介</summary><p class="cinema-description">{{current.description}}</p></details>
      </section>
      <section v-else class="cinema-player-card cinema-awaiting"><span>▷</span><h2>房间已就绪</h2><p>从下方片库选择视频，聊天现在就可以开始。</p></section>

      <aside v-if="room" class="cinema-chat" :class="{'is-collapsed':chatCollapsed}" aria-label="观影实时聊天">
        <header class="cinema-chat-heading"><div><span class="cinema-eyebrow">LIVE CHAT</span><h2>{{room.name}}</h2><span class="cinema-chat-status" :class="{'is-reconnecting':chatStatus!=='已连接'}">● {{chatStatus}} · {{members.length}} 人在线</span></div><button class="cinema-small-button" type="button" :aria-expanded="!chatCollapsed" @click="toggleChat">{{chatCollapsed?`展开聊天${unreadCount?' ('+unreadCount+')':''}`:'收起'}}</button></header>
        <template v-if="!chatCollapsed">
          <p class="cinema-member-list" :title="members.map(row=>row.username).join('、')">{{members.map(row=>row.username).join(' · ') || '等待朋友加入'}}</p>
          <div ref="chatBox" class="cinema-messages" role="log" aria-live="polite" aria-relevant="additions text" @scroll.passive="onChatScroll">
            <button v-if="historyMore && messages.length" type="button" class="cinema-history-button" :disabled="historyBusy" @click="loadHistory">{{historyBusy?'加载中…':'查看更早消息'}}</button>
            <article v-for="item in messages" :key="item.id" class="cinema-message" :class="{'is-own':item.user_id===Number(user.id)}"><div class="cinema-message-meta"><strong>{{item.username}}</strong><time :datetime="item.created_at">{{messageTime(item.created_at)}}</time></div><p>{{item.text}}</p></article>
            <div v-if="!messages.length" class="cinema-chat-empty"><span>🍿</span><strong>好电影，值得一起聊</strong><p>发一句话，分享此刻的剧情。</p></div>
          </div>
          <button v-if="unreadCount" type="button" class="cinema-new-messages" @click="scrollChat(true)">{{unreadCount}} 条新消息 ↓</button>
          <form class="cinema-chat-composer" @submit.prevent="send">
            <div class="cinema-emoji"><button v-for="emoji in ['😊','😂','❤️','👏','🍿','🎬','😮','👍']" :key="emoji" type="button" :aria-label="`插入表情 ${emoji}`" @click="appendEmoji(emoji)">{{emoji}}</button></div>
            <div class="cinema-chat-entry"><textarea v-model="message" aria-label="观影聊天消息" maxlength="1000" rows="2" placeholder="一起聊聊剧情…" @input="messageKey=null" @keydown.enter.exact.prevent="!$event.isComposing && send()"></textarea><button class="btn btn-primary btn-sm" :disabled="sending || !message.trim()">{{sending?'发送中':'发送'}}</button></div>
            <div class="cinema-composer-hint"><span>Enter 发送 · Shift+Enter 换行</span><span>{{message.length}}/1000</span></div>
            <p v-if="chatError" class="cinema-chat-error" role="alert">{{chatError}}</p>
          </form>
        </template>
      </aside>
      <aside v-else class="cinema-chat-start"><span>🍿</span><h2>边看边聊</h2><p>为当前视频创建观影房间，邀请朋友同步观看、实时交流。</p><button class="btn btn-primary btn-sm" :disabled="roomBusy" @click="startChat">开启边看边聊</button><small>朋友通过房间邀请链接加入</small></aside>
    </div>

    <CollapsiblePanel id="cinema-rooms" title="一起看 · 观影房间" default-open>
      <div v-if="room" class="cinema-room-current"><strong>正在房间：{{room.name}}</strong><button class="btn btn-outline btn-xs" @click="async()=>{notice=await shareLink(`/cinema?room=${room.id}`)}">邀请朋友</button><button class="btn btn-outline btn-xs" @click="leaveRoom()">离开房间</button><label v-if="room.owner_id===Number(user.id)"><input :checked="room.allow_control" type="checkbox" @change="control('permissions',{allow_control:$event.target.checked})" /> 允许成员共同控制</label><p class="cinema-notice">{{room.can_control?'选择下方公开视频可切换房间片源。':'由房主选片、控制播放。'}}</p></div>
      <div v-else class="cinema-room-create"><input v-model="roomName" aria-label="新建观影房间名称" maxlength="100" placeholder="新建观影房间" /><button class="btn btn-primary btn-sm" :disabled="roomBusy || !roomName.trim()" @click="createRoom">创建房间</button><button v-if="invitation" class="btn btn-outline btn-sm" :disabled="roomBusy" @click="joinRoom(invitation)">加入邀请房间 #{{invitation}}</button></div>
      <div class="cinema-room-list"><article v-for="item in rooms" :key="item.id"><div><strong>{{item.name}}</strong><p>{{item.movie_title || '等待选片'}} · {{item.online_count}} 人在线</p></div><button class="btn btn-outline btn-xs" :disabled="roomBusy || room?.id===item.id" @click="joinRoom(item.id)">{{room?.id===item.id?'当前房间':'加入'}}</button><button v-if="item.owner_id===Number(user.id)" class="cinema-small-button" @click="deleteRoom(item)">删除</button></article></div><button class="cinema-small-button" @click="loadRooms">刷新房间</button>
    </CollapsiblePanel>

    <section class="cinema-library">
      <div class="cinema-library-toolbar"><h2>片库</h2><div class="cinema-filters"><input v-model="query" type="search" placeholder="搜索视频标题 / 简介" aria-label="搜索片库" /><select v-model="scope" aria-label="视频范围"><option value="all">全部视频</option><option value="mine">我的上传</option><option value="favorite">我的收藏</option><option value="history">观看记录</option></select><select v-model="category" aria-label="视频分类"><option value="">全部分类</option><option v-for="name in categories" :key="name">{{name}}</option></select><select v-model="sort" aria-label="视频排序"><option value="latest">最新上传</option><option value="popular">最多播放</option></select></div></div>
      <div class="cinema-movie-grid"><button v-for="movie in movies" :key="movie.id" class="cinema-movie" :class="{'is-current':current?.id===movie.id}" :disabled="room && !canControl" @click="selectMovie(movie)"><div class="cinema-movie-poster"><img v-if="movie.cover" :src="mediaUrl(movie.cover)" alt="" loading="lazy" /><span v-else>▷</span><b>{{movie.duration ? time(movie.duration) : movie.category}}</b></div><h3 :title="movie.title">{{movie.title}}</h3><p>{{movie.owner_name}} · {{movie.is_public?'公开':'仅自己'}} · {{movie.play_count}} 次</p></button></div>
      <p v-if="!movies.length && !loading" class="cinema-notice">还没有匹配的视频，添加一个片源开始观看。</p><button v-if="hasMore" class="btn btn-outline btn-sm" :disabled="loading" @click="loadMore">{{loading?'加载中…':'加载更多'}}</button>
    </section>

    <dialog :open="uploadOpen" class="modal cinema-modal"><div class="modal-box">
      <h2>{{editMode?'编辑视频':'上传 / 添加视频'}}</h2><p class="cinema-notice">可上传本地视频，或填写媒体直链 / 支持的播放网页。网页链接会在播放时获取实际片源。</p>
      <fieldset :disabled="uploading" class="cinema-upload-form">
        <label>视频标题<input v-model="form.title" maxlength="160" required placeholder="给这个视频起一个名字" /></label>
        <div class="cinema-video-inputs"><label>{{editMode?'替换本地视频（可选）':'本地视频文件（默认上限 1GB）'}}<input type="file" accept="video/mp4,video/webm,video/ogg,.m4v" @change="form.video=$event.target.files[0]; form.source_url=''" /></label><span class="cinema-input-divider">或使用链接</span><label>视频链接<input v-model="form.source_url" type="url" :disabled="Boolean(form.video)" placeholder="https://…/play/…html 或 https://…/playlist.m3u8" @input="previewInfo=''" /></label><button v-if="form.video" type="button" class="cinema-small-button" @click="form.video=null">移除视频文件，改用链接</button><label v-if="!form.video">链接播放类型<select v-model="form.source_type"><option v-for="kind in VIDEO_SOURCE_TYPES" :key="kind.id" :value="kind.id">{{kind.name}}</option></select></label><button v-if="!form.video" class="btn btn-outline btn-sm" type="button" :disabled="previewBusy || !form.source_url.trim()" @click="previewSource">{{previewBusy?'解析中…':'检查 / 解析网页链接'}}</button><p v-if="previewInfo" class="cinema-notice" role="status">{{previewInfo}}</p><small>支持追影播放页与包含公开媒体地址的网页。外站清单、分片需允许跨域；不保证所有网站都能解析。</small></div>
        <div class="cinema-form-row"><label>分类<select v-model="form.category"><option v-for="name in categories" :key="name">{{name}}</option></select></label><label class="cinema-checkbox"><input v-model="form.is_public" type="checkbox" /> 在片库公开展示，可共同观影</label></div>
        <label>视频简介<textarea v-model="form.description" maxlength="10000" rows="3"></textarea></label>
        <details class="cinema-cover-options"><summary>封面图片（可选）</summary><label>选择本地封面<input type="file" accept="image/*" @change="form.cover=$event.target.files[0]" /></label><ImageUrlInput :disabled="uploading" @busy="imageBusy=$event" @select="form.cover=$event" /></details>
      </fieldset>
      <div v-if="uploading" class="cinema-transfer" role="status"><progress :value="transfer.percent.value" max="100"></progress><p>{{transfer.summary.value}} · {{transfer.remaining.value}}</p></div><p v-if="error" role="alert" class="cinema-chat-error">{{error}}</p><div class="modal-action"><button class="btn btn-outline" :disabled="uploading" @click="uploadOpen=false">关闭</button><button class="btn btn-primary" :disabled="uploading || imageBusy || previewBusy" @click="saveMovie">{{uploading?'保存中…':'保存视频'}}</button></div>
    </div></dialog>
  </main>
</template>

<style scoped>
.cinema-page { color:var(--ui-text); }
.cinema-heading,.cinema-video-info,.cinema-library-toolbar { display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:.85rem;margin-bottom:1rem; }
.cinema-heading h1 {font-size:1.5rem;font-weight:750;letter-spacing:-.03em;margin:.15rem 0;}
.cinema-heading p,.cinema-video-info p {font-size:.78rem;line-height:1.8;color:var(--ui-muted);}
.cinema-eyebrow {font-size:.6rem;font-weight:700;letter-spacing:.16em;color:var(--ui-primary);}
.cinema-actions {display:flex;align-items:center;flex-wrap:wrap;gap:.5rem;}
.cinema-watch-grid {display:grid;grid-template-columns:minmax(0,1fr) minmax(280px,320px);align-items:start;gap:1rem;margin:1rem 0 1.5rem;}
.cinema-watch-grid.is-chat-collapsed {grid-template-columns:minmax(0,1fr) 180px;}
.cinema-player-card,.cinema-chat,.cinema-chat-start,.cinema-library {min-width:0;background:var(--ui-surface);border:1px solid var(--ui-border);border-radius:var(--ui-radius);overflow:hidden;}
.cinema-player-card:focus-visible {outline:2px solid var(--ui-primary);outline-offset:3px;}
.cinema-screen {position:relative;background:#080b10;aspect-ratio:16/9;display:flex;align-items:center;justify-content:center;}
.cinema-screen video {width:100%;height:100%;max-height:75vh;object-fit:contain;}
.cinema-screen:fullscreen {width:100%;height:100%;aspect-ratio:auto;}
.cinema-screen:fullscreen video {max-height:100vh;}
.cinema-source-overlay {position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:.8rem;text-align:center;padding:1.25rem;background:rgba(8,11,16,.9);color:#f3f6fc;}
.cinema-source-overlay strong {font-size:1rem;}.cinema-source-overlay p {font-size:.8rem;line-height:1.8;max-width:34rem;color:#d3ddeb;overflow-wrap:anywhere;}.cinema-source-overlay a {color:#c7e1ff;text-decoration:underline;font-size:.8rem;}
.cinema-spinner {width:25px;height:25px;border:2px solid #5e6877;border-top-color:#e3efff;border-radius:50%;animation:cinema-spin .9s linear infinite;}
@keyframes cinema-spin {to {transform:rotate(360deg);}}
.cinema-controls {display:flex;flex-wrap:wrap;align-items:center;gap:.6rem;padding:.8rem;background:var(--ui-control);font-size:.74rem;border-bottom:1px solid var(--ui-border);}
.cinema-controls .cinema-volume {flex:0 0 65px;min-width:55px;max-width:75px;}
.cinema-controls .cinema-seek {flex:1;min-width:100px;}
.cinema-controls input[type=range] {accent-color:var(--ui-primary);}
.cinema-controls button:not(.btn) {color:var(--ui-text);padding:.3rem;min-height:30px;}
.cinema-time {font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--ui-text);}
.cinema-video-info {padding:1rem;margin:0;align-items:flex-start;}.cinema-title-copy {min-width:0;flex:1 1 180px;}.cinema-video-info h2 {font-size:1.08rem;font-weight:700;overflow-wrap:anywhere;line-height:1.6;}
.cinema-video-kicker {display:flex;gap:.7rem;font-size:.65rem;color:var(--ui-muted);margin-bottom:.25rem;}.cinema-video-kicker span:first-child {color:var(--ui-primary);}
.cinema-player-card details {padding:0 1rem 1rem;font-size:.78rem;}.cinema-description {white-space:pre-wrap;line-height:1.9;color:var(--ui-muted);max-height:160px;overflow:auto;}
.cinema-chat {display:flex;flex-direction:column;height:min(690px,calc(100dvh - 135px));min-height:440px;position:sticky;top:80px;}.cinema-chat.is-collapsed {height:auto;min-height:0;}
.cinema-chat-heading {display:flex;justify-content:space-between;align-items:flex-start;gap:.6rem;padding:1rem;flex-shrink:0;}.cinema-chat-heading > div {min-width:0;}.cinema-chat-heading h2 {font-size:.9rem;font-weight:700;line-height:1.7;overflow-wrap:anywhere;}.cinema-chat-heading button {flex-shrink:0;}
.cinema-chat-status {display:block;font-size:.65rem;color:var(--ui-primary);margin-top:.3rem;}.cinema-chat-status.is-reconnecting {color:var(--ui-muted);}
.cinema-member-list {color:var(--ui-muted);font-size:.68rem;padding:0 1rem .8rem;border-bottom:1px solid var(--ui-border);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex-shrink:0;}
.cinema-messages {flex:1;overflow-y:auto;min-height:0;padding:1rem .85rem;overscroll-behavior:contain;scrollbar-width:thin;}
.cinema-message {margin-bottom:1rem;display:flex;flex-direction:column;align-items:flex-start;}.cinema-message-meta {display:flex;gap:.5rem;align-items:center;margin-bottom:.35rem;font-size:.65rem;color:var(--ui-muted);}.cinema-message-meta strong {font-weight:550;max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}.cinema-message-meta time {font-size:.6rem;font-variant-numeric:tabular-nums;}
.cinema-message p {max-width:95%;color:var(--ui-text);background:var(--ui-control);border:1px solid var(--ui-border);padding:.6rem .8rem;border-radius:.2rem .85rem .85rem;font-size:.82rem;line-height:1.8;white-space:pre-wrap;overflow-wrap:anywhere;}
.cinema-message.is-own {align-items:flex-end;}.cinema-message.is-own p {border-color:var(--ui-primary);border-radius:.85rem .2rem .85rem .85rem;}.cinema-message.is-own .cinema-message-meta strong {color:var(--ui-primary);}
.cinema-chat-composer {padding:.85rem;border-top:1px solid var(--ui-border);background:var(--ui-surface);flex-shrink:0;}.cinema-chat-entry {display:flex;gap:.5rem;align-items:flex-end;}.cinema-chat-entry textarea {min-width:0;flex:1;resize:none;height:72px;line-height:1.7;}.cinema-emoji {display:flex;gap:.3rem;justify-content:space-between;margin-bottom:.55rem;}.cinema-emoji button {min-width:26px;min-height:28px;border-radius:.35rem;}.cinema-emoji button:hover {background:var(--ui-control);}
.cinema-composer-hint {display:flex;justify-content:space-between;gap:.3rem;color:var(--ui-muted);font-size:.6rem;margin-top:.5rem;}.cinema-chat-error {font-size:.74rem;line-height:1.7;color:var(--ui-text);border-left:2px solid var(--ui-primary);padding-left:.6rem;margin-top:.5rem;}
.cinema-chat-empty,.cinema-chat-start,.cinema-awaiting {display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:.8rem;padding:2rem 1.25rem;}.cinema-chat-empty {min-height:200px;color:var(--ui-muted);font-size:.78rem;}.cinema-chat-empty > span,.cinema-chat-start > span,.cinema-awaiting > span {font-size:2rem;}.cinema-chat-start {min-height:320px;}.cinema-chat-start h2,.cinema-awaiting h2 {font-size:1rem;font-weight:650;}.cinema-chat-start p,.cinema-awaiting p {font-size:.78rem;line-height:1.9;color:var(--ui-muted);}.cinema-chat-start small {font-size:.66rem;color:var(--ui-muted);}.cinema-awaiting {min-height:360px;}
.cinema-history-button {display:block;margin:0 auto 1rem;font-size:.66rem;color:var(--ui-primary);padding:.3rem;}.cinema-new-messages {align-self:center;margin:.4rem;padding:.35rem .8rem;border-radius:1rem;background:var(--ui-control);color:var(--ui-primary);border:1px solid var(--ui-border);font-size:.7rem;}
.cinema-room-create,.cinema-room-current {display:flex;align-items:center;flex-wrap:wrap;gap:.65rem;font-size:.78rem;}.cinema-room-current label {display:flex;align-items:center;gap:.4rem;}.cinema-room-current > p {flex-basis:100%;}
.cinema-room-list {display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:.65rem;margin:.8rem 0;}.cinema-room-list article {display:flex;align-items:center;gap:.5rem;padding:.8rem;background:var(--ui-control);border:1px solid var(--ui-border);border-radius:.6rem;}.cinema-room-list article > div {flex:1;min-width:0;font-size:.8rem;}.cinema-room-list strong {display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;}.cinema-room-list p {font-size:.68rem;color:var(--ui-muted);margin-top:.3rem;overflow-wrap:anywhere;}
.cinema-library {padding:1.1rem;}.cinema-library-toolbar {align-items:flex-start;}.cinema-library-toolbar h2 {font-size:1.1rem;font-weight:700;line-height:2;}.cinema-filters {display:grid;grid-template-columns:minmax(180px,1fr) repeat(3,auto);gap:.5rem;max-width:100%;}
.cinema-movie-grid {display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:1.25rem 1rem;}.cinema-movie {min-width:0;text-align:left;padding:.35rem;border:1px solid transparent;border-radius:.7rem;color:var(--ui-text);transition:background .2s,border-color .2s;}.cinema-movie:hover,.cinema-movie.is-current {border-color:var(--ui-primary);background:var(--ui-control);color:var(--ui-text);}.cinema-movie:disabled {opacity:.65;cursor:not-allowed;}
.cinema-movie-poster {position:relative;aspect-ratio:16/9;background:var(--ui-control);border-radius:.5rem;overflow:hidden;display:grid;place-items:center;}.cinema-movie-poster img {width:100%;height:100%;object-fit:cover;}.cinema-movie-poster > span {font-size:2.5rem;color:var(--ui-primary);}.cinema-movie-poster b {position:absolute;bottom:.4rem;right:.4rem;background:rgba(0,0,0,.75);color:#fff;padding:.15rem .35rem;border-radius:.25rem;font-size:.65rem;}.cinema-movie h3 {font-weight:600;font-size:.86rem;line-height:1.65;margin:.5rem 0 .2rem;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:2.8em;overflow-wrap:anywhere;}.cinema-movie > p {font-size:.68rem;color:var(--ui-muted);line-height:1.8;}
.cinema-page :is(input:not([type=checkbox]):not([type=range]),textarea,select) {min-width:0;max-width:100%;background:var(--ui-control);color:var(--ui-text);border:1px solid var(--ui-border);border-radius:.5rem;padding:.55rem .7rem;font:inherit;font-size:.78rem;}.cinema-page input::placeholder,.cinema-page textarea::placeholder {color:var(--ui-muted);}.cinema-page .btn-outline {color:var(--ui-text);border-color:var(--ui-border);background:var(--ui-control);}.cinema-page button:focus-visible,.cinema-page a:focus-visible {outline:2px solid var(--ui-primary);outline-offset:3px;}.cinema-page button:disabled {cursor:not-allowed;}
.cinema-small-button,.cinema-enable {font-size:.73rem;color:var(--ui-primary);padding:.4rem;}.cinema-enable {margin:0 1rem .7rem;}.cinema-notice {font-size:.74rem;line-height:1.8;color:var(--ui-muted);margin:.5rem 0;}.cinema-feedback {display:flex;justify-content:space-between;gap:.7rem;background:var(--ui-control);border-left:3px solid var(--ui-primary);padding:.8rem 1rem;margin-bottom:1rem;font-size:.8rem;overflow-wrap:anywhere;}.cinema-feedback button {flex-shrink:0;color:var(--ui-primary);}
.cinema-upload-form {display:grid;gap:1rem;margin-top:1rem;}.cinema-upload-form label {display:grid;gap:.45rem;font-size:.8rem;}.cinema-video-inputs {display:grid;gap:.75rem;padding:1rem;border:1px solid var(--ui-border);border-radius:.7rem;}.cinema-video-inputs small {font-size:.68rem;color:var(--ui-muted);line-height:1.8;}.cinema-input-divider {font-size:.68rem;color:var(--ui-muted);text-align:center;}.cinema-form-row {display:grid;grid-template-columns:1fr 2fr;align-items:end;gap:1rem;}.cinema-upload-form .cinema-checkbox {display:flex;align-items:center;gap:.5rem;min-height:40px;font-size:.75rem;}.cinema-cover-options summary {font-size:.8rem;cursor:pointer;color:var(--ui-primary);}.cinema-cover-options label {margin:.8rem 0;}.cinema-modal .modal-box {max-width:620px;max-height:calc(100dvh - 40px);overflow:auto;background:var(--ui-surface);color:var(--ui-text);border:1px solid var(--ui-border);}.cinema-modal h2 {font-size:1.1rem;font-weight:700;}.cinema-transfer progress {width:100%;accent-color:var(--ui-primary);}.cinema-transfer p {font-size:.72rem;color:var(--ui-muted);}
.is-theater .cinema-watch-grid {grid-template-columns:1fr;}.is-theater .cinema-chat {position:static;height:420px;}.is-tv :is(button,select,input) {min-height:44px;}.is-tv :focus-visible {outline:3px solid var(--ui-primary);outline-offset:4px;}.is-tv .cinema-movie h3 {font-size:1rem;}
@media(max-width:1100px) {.cinema-filters {grid-template-columns:minmax(140px,1fr) repeat(3,auto);width:100%;}.cinema-library-toolbar {display:block;}.cinema-library-toolbar h2 {margin-bottom:.7rem;}}
@media(max-width:900px) {.cinema-watch-grid,.cinema-watch-grid.is-chat-collapsed {grid-template-columns:1fr;}.cinema-chat {position:static;height:460px;min-height:360px;}.cinema-chat-start {min-height:200px;}.cinema-chat.is-collapsed {min-height:0;}.cinema-chat-heading {padding:.8rem 1rem;}}
@media(max-width:600px) {.cinema-heading {align-items:flex-start;}.cinema-heading h1 {font-size:1.3rem;}.cinema-filters {grid-template-columns:repeat(3,minmax(0,1fr));}.cinema-filters input {grid-column:1/-1;width:100%;}.cinema-movie-grid {grid-template-columns:repeat(2,minmax(0,1fr));gap:.7rem;}.cinema-controls {gap:.45rem;}.cinema-controls .cinema-seek {order:2;flex-basis:100%;}.cinema-library {padding:.75rem;}.cinema-video-info {padding:.8rem;}.cinema-form-row {grid-template-columns:1fr;}.cinema-source-overlay {gap:.4rem;padding:.7rem;}.cinema-source-overlay strong {font-size:.85rem;}.cinema-source-overlay p {font-size:.7rem;}.cinema-chat {height:440px;}.cinema-composer-hint {font-size:.58rem;}}
@media(prefers-reduced-motion:reduce) {.cinema-spinner {animation:none;}.cinema-movie {transition:none;}}
</style>
