<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/js/http/api.js'
import { createDiscussionDeltaBuffer } from '@/js/http/multiAgentStream.js'
import { friendHistoryMessages, streamFriendReply } from '@/js/http/friendChatStream.js'
import { createFriendAudio } from '@/js/utils/friend_audio.js'
import ChatIcon from './ChatIcon.vue'
import Microphone from './input_field/Microphone.vue'

const props = defineProps({ friend: Object, embedded: { type: Boolean, default: false } })
const emit = defineEmits(['close','message'])
const router = useRouter(), dialog = ref(null), viewport = ref(null), input = ref(null)
const opened = ref(false), history = ref([]), draft = ref(''), busy = ref(false), loading = ref(false), hasMore = ref(true)
const error = ref(''), notice = ref(''), showInfo = ref(false), showEmoji = ref(false), showMic = ref(false), voice = ref(false)
const query = ref(''), searchOpen = ref(false), following = ref(true)
const character = computed(() => props.friend?.character || {})
const visibleMessages = computed(() => { const q = query.value.trim().toLocaleLowerCase(); return q ? history.value.filter(item => item.content.toLocaleLowerCase().includes(q)) : history.value })
const emojis = ['😊','😄','🥰','🤔','😮','🥹','👍','👏','🙏','❤️','✨','🎉','🌷','☕','🎵','🌙']
let lastId = 0, lastCreatedAt = '', version = 0, request, generating, frame = null, noticeTimer, disposed = false
const drafts = new Map()
const conversations = new Map()
const unavailableVoiceFriends = new Set()
let openedFriend = null
const voiceReplyId = ref(null), voiceState = ref({status:'idle',available:false,position:0,duration:0,levels:[]})
const reading = ref(false), menu = ref(null)
let speechRequest
const voiceStamp = seconds => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2,'0')}`
const audio = createFriendAudio(message => { if (opened.value) toast(message) }, state => { voiceState.value = state })
function stamp(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleTimeString('zh-CN', {
    hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Shanghai',
  })
}
function jump(force = false) {
  if (force) following.value = true
  if (frame !== null || disposed) return
  frame = requestAnimationFrame(async () => { await nextTick(); frame = null; if (viewport.value && (force || following.value)) viewport.value.scrollTop = viewport.value.scrollHeight })
}
function track() { const el = viewport.value; if (el) following.value = el.scrollHeight - el.scrollTop - el.clientHeight < 80 }
function toast(message) { notice.value = message; clearTimeout(noticeTimer); noticeTimer = setTimeout(() => { notice.value = '' }, 2200) }
async function loadHistory(reset = false) {
  if (loading.value || !props.friend || (!hasMore.value && !reset)) return
  const current = version, friendId = props.friend.id
  loading.value = true; error.value = ''; request = new AbortController()
  try {
    const params = { friend_id: friendId, last_message_id: reset ? 0 : lastId }
    if (!reset && lastCreatedAt) params.last_message_time = lastCreatedAt
    const { data } = await api.get('/api/friend/message/get_history/', { params, signal: request.signal, timeout: 15000 })
    if (current !== version || !opened.value) return
    if (data.result !== 'success') throw new Error(data.result)
    const records = Array.isArray(data.messages) ? data.messages : []
    const before = viewport.value, oldHeight = before?.scrollHeight || 0, oldTop = before?.scrollTop || 0
    if(reset) {
      stopAudio()
      history.value=friendHistoryMessages(records, [])
    }
    else history.value.unshift(...friendHistoryMessages(records, history.value))
    if (records.length) {
      const cursor = records[records.length - 1]
      lastId = Number(cursor.id)
      lastCreatedAt = cursor.created_at || ''
    } else if (reset) {
      lastId = 0
      lastCreatedAt = ''
    }
    hasMore.value = data.has_more ?? records.length === 20
    await nextTick()
    if (current !== version) return
    if (reset) jump(true)
    else if (viewport.value) viewport.value.scrollTop = oldTop + viewport.value.scrollHeight - oldHeight
  } catch (problem) { if (current === version && problem.code !== 'ERR_CANCELED') error.value = problem?.response?.data?.result || problem.message || '历史消息加载失败，可点击重试' }
  finally { if (current === version) loading.value = false }
}
function stopReply() {
  const context = generating
  if (!context) { stopAudio(); return }
  context.deltas.flush()
  context.deltas.close(); context.controller.abort(); context.reply.streaming = false; context.reply.interrupted = true
  generating = null; busy.value = false; stopAudio()
}
function stopAudio() {
  speechRequest?.abort()
  speechRequest = null
  reading.value = false
  voiceReplyId.value = null
  audio.stop()
}

async function readReply(item, regenerate = false) {
  if (!item.messageId || busy.value) return
  if (voiceReplyId.value === item.id && !regenerate) {
    if (reading.value) { stopAudio(); return }
    if (voiceState.value.available) { audio.toggle(); return }
  }
  stopAudio()
  const controller = new AbortController()
  speechRequest = controller
  reading.value = true
  voiceReplyId.value = item.id
  audio.start({ streaming: false })
  try {
    const { data } = await api.post(`/api/friend/message/${item.messageId}/speech/`, {}, {
      responseType: 'blob', signal: controller.signal, timeout: 75000,
    })
    if (speechRequest !== controller) return
    if (data.type !== 'audio/mpeg' || !data.size) throw new Error('语音服务没有返回可播放的音频')
    audio.setBlob(data)
  } catch (problem) {
    if (speechRequest !== controller) return
    const data = problem.response?.data
    const detail = data instanceof Blob ? await data.text().then(JSON.parse).catch(() => null) : data
    if (speechRequest !== controller) return
    stopAudio()
    toast(problem.response?.status === 429 ? '朗读请求过于频繁，请稍后重试' :
      detail?.result || (problem.response?.status === 404 ? '这条回复已不存在，请刷新聊天记录' :
        problem.code === 'ECONNABORTED' ? '语音合成超时，请重试' : '朗读失败，请稍后重试'))
  } finally {
    if (speechRequest === controller) {
      reading.value = false
      speechRequest = null
    }
  }
}

function readLabel(item) {
  if (item.id !== voiceReplyId.value) return '朗读'
  if (reading.value) return '取消朗读'
  if (voiceState.value.status === 'playing') return '暂停'
  if (voiceState.value.status === 'ended') return '重播'
  return voiceState.value.available ? '播放' : '朗读'
}

function openChatTool(tool) {
  if (menu.value) menu.value.open = false
  if (tool === 'search') {
    searchOpen.value = !searchOpen.value
    if (!searchOpen.value) query.value = ''
  } else if (tool === 'profile') {
    showInfo.value = !showInfo.value
  } else {
    void loadHistory(true)
  }
}
async function showModal() {
  stopReply()
  rememberConversation()
  if (!props.friend || disposed) return
  const own=++version
  opened.value = true
  openedFriend = props.friend.id; draft.value = drafts.get(openedFriend) || ''
  request?.abort()
  const cached=conversations.get(openedFriend)
  history.value = cached?.history || []; lastId = cached?.lastId || 0; lastCreatedAt = cached?.lastCreatedAt || ''; hasMore.value = cached?.hasMore ?? true; loading.value = false; following.value = true
  query.value = ''; searchOpen.value = false; error.value = ''; showMic.value = false
  showInfo.value=false; showEmoji.value=false
  if (menu.value) menu.value.open = false
  try { voice.value = localStorage.getItem('friend-voice-enabled') === 'true' } catch { /* default muted */ }
  await nextTick()
  if(disposed || own!==version || !opened.value) return
  if (!props.embedded && !dialog.value.open) dialog.value.showModal()
  if(cached) jump(true)
  else await loadHistory(true)
  if (opened.value && own===version) input.value?.focus()
}
function rememberConversation() {
  if(!openedFriend) return
  drafts.set(openedFriend,draft.value)
  conversations.delete(openedFriend)
  if(!history.value.length && (loading.value || error.value)) return
  conversations.set(openedFriend,{history:history.value,lastId,lastCreatedAt,hasMore:hasMore.value})
  while(conversations.size>8) conversations.delete(conversations.keys().next().value)
}
function close() { if(props.embedded) { handleClose(); emit('close') } else dialog.value?.close() }
function handleClose() {
  stopReply(); rememberConversation()
  version++; opened.value = false; request?.abort(); showMic.value = false; loading.value = false
  if (frame !== null) { cancelAnimationFrame(frame); frame = null }
}
function toggleVoice() {
  voice.value = !voice.value
  if (!voice.value && generating?.voice) stopAudio()
  if (voice.value) unavailableVoiceFriends.delete(props.friend?.id)
  try { localStorage.setItem('friend-voice-enabled', String(voice.value)) } catch { /* preferences optional */ }
}
function openVoiceCall() {
  if (!props.friend?.id || busy.value) return
  void router.push({name: 'friend-voice-call', params: {friendId: props.friend.id}})
}
async function send(event, spoken) {
  const content = (typeof spoken === 'string' ? spoken : draft.value).trim()
  if (!content || busy.value || loading.value || !props.friend) return
  if (content.length > 1000) { error.value = '每条消息最多 1000 个字符'; return }
  error.value = ''; query.value = ''; showEmoji.value = false
  stopAudio()
  const human = { id: crypto.randomUUID(), role: 'user', content, created_at: new Date().toISOString() }
  history.value.push(human, { id: crypto.randomUUID(), role: 'ai', content: '', streaming: true, created_at: human.created_at })
  const context = { controller: new AbortController(), reply: history.value.at(-1), version,
    friendId: props.friend.id, voice: voice.value && !unavailableVoiceFriends.has(props.friend.id) }
  context.deltas = createDiscussionDeltaBuffer(batch => { if (generating === context) { context.reply.content += batch.map(([, delta]) => delta).join(''); jump() } })
  generating = context; busy.value = true; draft.value = ''; jump(true)
  if (context.voice) { voiceReplyId.value = context.reply.id; audio.start() }
  try {
    await streamFriendReply({ friend_id: props.friend.id, message: content, voice_enabled: context.voice }, { signal: context.controller.signal, onEvent(data) {
      if (generating !== context) return
      if (data.voice_warning) {
        if (data.voice_unavailable) unavailableVoiceFriends.add(context.friendId)
        context.voice = false
        voiceReplyId.value = null
        audio.stop()
        toast(data.voice_warning)
      }
      if (Number.isInteger(data.message_id)) context.reply.messageId = data.message_id
      if (typeof data.content === 'string') context.deltas.push(context.reply.id, data.content)
      if (data.audio && context.voice && voice.value) audio.push(data.audio)
    } })
    if (generating === context) {
      context.deltas.flush()
      if (!context.reply.content.trim()) throw new Error('本次没有收到回复，请稍后重试')
      if (context.voice) audio.finish()
      emit('message',{friendId:openedFriend,preview:context.reply.content.slice(0,120),updatedAt:human.created_at})
    }
  } catch (problem) {
    if (generating === context && problem.name !== 'AbortError') {
      context.deltas.flush()
      context.reply.failed = true; error.value = problem.message || '消息发送失败'; audio.stop()
      if (!context.reply.content && !draft.value) draft.value = content
    }
  } finally {
    context.deltas.close()
    if (generating === context) { context.reply.streaming = false; busy.value = false; generating = null; jump() }
  }
}
function keyboard(event) { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) { event.preventDefault(); void send() } }
async function emoji(value) { const el = input.value, start = el?.selectionStart ?? draft.value.length, end = el?.selectionEnd ?? start; draft.value = (draft.value.slice(0, start) + value + draft.value.slice(end)).slice(0, 1000); await nextTick(); el?.focus(); el?.setSelectionRange(start + value.length, start + value.length) }
async function copy(item) { try { await navigator.clipboard.writeText(item.content); toast('消息已复制') } catch { error.value = '复制失败，请选中文字手动复制' } }
function exportHistory() {
  const text = `# 与 ${character.value.name || '好友'} 的聊天\n\n` + history.value.filter(item => item.content).map(item => `### ${item.role === 'user' ? '我' : character.value.name}\n\n${item.content}`).join('\n\n')
  const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' })), a = document.createElement('a')
  a.href = url; a.download = '好友聊天记录.md'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
}
watch(showMic, value => { showEmoji.value = false; if (!value) nextTick(() => input.value?.focus()) })
watch(()=>props.friend?.id,()=>{ if(props.embedded) { if(props.friend) void showModal(); else handleClose() } },{immediate:true,flush:'post'})
onBeforeUnmount(() => { disposed = true; handleClose(); clearTimeout(noticeTimer) })
function forgetConversation(id) { if(openedFriend===id) { handleClose(); openedFriend=null; history.value=[]; lastId=0; lastCreatedAt=''; draft.value='' } drafts.delete(id); conversations.delete(id) }
defineExpose({ showModal, close, forgetConversation })
</script>

<template>
  <component :is="embedded ? 'section' : 'dialog'" ref="dialog" class="friend-chat-dialog"
    :class="{ 'friend-chat-inline': embedded, modal: !embedded }"
    @close="handleClose" @click="event => { if (!embedded && event.target === dialog) close() }">
    <section v-if="opened && friend" class="friend-chat-panel" aria-label="与好友聊天">
      <header class="friend-chat-header">
        <button v-if="embedded" type="button" class="friend-icon-button friend-back" aria-label="返回好友列表" @click="close">
          <ChatIcon name="back" />
        </button>
        <img v-if="character.photo" :src="character.photo" alt="" class="friend-avatar" />
        <span v-else class="friend-avatar friend-avatar-fallback">{{ character.name?.slice(0, 1) || 'AI' }}</span>
        <h2 class="friend-chat-title">{{ character.name }}</h2>
        <div class="friend-header-actions">
          <button type="button" class="friend-call-entry" aria-label="语音通话" :disabled="busy" @click="openVoiceCall">
            <ChatIcon name="call" /><span>语音通话</span>
          </button>
          <details ref="menu" class="friend-chat-menu">
            <summary class="friend-icon-button" aria-label="更多聊天操作"><ChatIcon name="more" /></summary>
            <div class="friend-menu-items">
              <button type="button" @click="openChatTool('search')">{{ searchOpen ? '关闭搜索' : '搜索消息' }}</button>
              <button type="button" @click="openChatTool('profile')">{{ showInfo ? '收起好友资料' : '好友资料' }}</button>
              <button type="button" :disabled="busy || loading" @click="openChatTool('refresh')">刷新聊天记录</button>
            </div>
          </details>
          <button v-if="!embedded" type="button" class="friend-icon-button" aria-label="关闭聊天" @click="close">
            <ChatIcon name="close" />
          </button>
        </div>
      </header>

      <div v-if="showInfo" class="friend-profile">
        <p>{{ character.profile || '暂无好友介绍' }}</p>
        <button type="button" :disabled="!history.length" @click="exportHistory">导出已加载记录</button>
      </div>
      <label v-if="searchOpen" class="friend-search">
        <input v-model="query" type="search" aria-label="搜索已加载消息" placeholder="搜索已加载消息" />
        <span v-if="query.trim()">{{ visibleMessages.length }} 条匹配</span>
      </label>
      <div v-if="error" class="friend-chat-alert" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="friend-icon-button" aria-label="关闭提示" @click="error = ''"><ChatIcon name="close" /></button>
      </div>

      <div ref="viewport" class="friend-chat-history" role="log" aria-label="好友聊天记录"
        :aria-live="busy ? 'off' : 'polite'" @scroll.passive="track">
        <div v-if="hasMore || loading" class="friend-history-control">
          <button type="button" :disabled="loading || busy" @click="loadHistory()">
            {{ loading ? '加载中…' : '加载更早的消息' }}
          </button>
        </div>
        <div v-if="!history.length && !loading" class="friend-chat-empty">
          <h3>和{{ character.name || '好友' }}聊些什么？</h3>
          <div>
            <button v-for="idea in ['今天过得怎么样？', '陪我聊聊最近的想法', '给我一点灵感']" :key="idea"
              type="button" @click="draft = idea; input?.focus()">{{ idea }}</button>
          </div>
        </div>

        <article v-for="item in visibleMessages" :key="item.id" class="friend-message" :class="{ 'from-me': item.role === 'user' }"
          v-memo="[item, item.content, item.streaming, item.interrupted, item.failed, item.messageId, character.photo, character.name, busy, item.id === voiceReplyId ? voiceState : null, item.id === voiceReplyId && reading]">
          <template v-if="item.role === 'ai'">
            <img v-if="character.photo" :src="character.photo" alt="" class="friend-avatar" />
            <span v-else class="friend-avatar friend-avatar-fallback">{{ character.name?.slice(0, 1) || 'AI' }}</span>
          </template>
          <div class="friend-message-main">
            <div class="friend-message-meta">
              <span v-if="item.source === 'voice'">语音通话</span>
              <time :datetime="item.created_at">{{ stamp(item.created_at) }}</time>
            </div>
            <div class="friend-message-bubble">
              {{ item.content || (item.streaming ? '正在思考…' : item.failed ? '回复未完成' : '已停止回复') }}
              <span v-if="item.streaming" class="friend-stream-cursor" aria-hidden="true">▍</span>
            </div>
            <div v-if="item.content && !item.streaming" class="friend-message-actions">
              <button v-if="item.messageId" type="button" class="friend-read"
                :aria-label="readLabel(item)" :disabled="busy" @click="readReply(item)">
                <ChatIcon :name="item.id === voiceReplyId && reading ? 'stop' : item.id === voiceReplyId && voiceState.status === 'playing' ? 'pause' : 'volume'" />
                <span>{{ item.id === voiceReplyId && reading ? '合成中…' : readLabel(item) }}</span>
              </button>
              <button type="button" class="friend-icon-button" title="复制消息" aria-label="复制消息" @click="copy(item)">
                <ChatIcon name="copy" />
              </button>
              <button v-if="item.id === voiceReplyId && voiceState.available" type="button"
                class="friend-icon-button" title="重新合成" aria-label="重新合成" :disabled="busy || reading" @click="readReply(item, true)">
                <ChatIcon name="refresh" />
              </button>
              <span v-if="item.id === voiceReplyId && voiceState.available" class="friend-audio-time">
                {{ voiceStamp(voiceState.position) }}<template v-if="voiceState.duration"> / {{ voiceStamp(voiceState.duration) }}</template>
              </span>
              <span v-if="item.id === voiceReplyId && voiceState.status === 'playing'" class="friend-audio-wave" aria-hidden="true">
                <i v-for="index in 5" :key="index" :style="{ '--level': voiceState.levels[index * 3] || .12 }" />
              </span>
              <span v-if="item.interrupted || item.failed">{{ item.interrupted ? '已停止' : '未完成' }}</span>
            </div>
          </div>
        </article>
        <p v-if="query.trim() && !visibleMessages.length" class="friend-search-empty">未找到匹配的消息</p>
      </div>

      <footer class="friend-chat-composer">
        <button v-if="!following && history.length" type="button" class="friend-jump" @click="jump(true)">↓ 最新消息</button>
        <div v-if="showEmoji" class="friend-emoji-grid" aria-label="选择表情">
          <button v-for="value in emojis" :key="value" type="button" :aria-label="value" @click="emoji(value)">{{ value }}</button>
        </div>
        <form v-if="!showMic" @submit.prevent="send">
          <textarea ref="input" v-model="draft" maxlength="1000" rows="2" aria-label="聊天消息" placeholder="发消息…" @keydown="keyboard"></textarea>
          <div class="friend-compose-tools">
            <button type="button" class="friend-icon-button" :aria-expanded="showEmoji" title="表情" aria-label="表情" @click="showEmoji = !showEmoji">
              <ChatIcon name="smile" />
            </button>
            <button type="button" class="friend-icon-button" :disabled="busy || loading" title="语音输入" aria-label="语音输入" @click="showMic = true">
              <ChatIcon name="mic" />
            </button>
            <button type="button" class="friend-icon-button" :aria-pressed="voice" :disabled="busy && !voice"
              :aria-label="voice ? '关闭自动朗读' : '开启自动朗读'" :title="voice ? '自动朗读已开启' : '自动朗读已关闭'" @click="toggleVoice">
              <ChatIcon :name="voice ? 'volume' : 'volumeOff'" />
            </button>
            <span v-if="draft.length >= 900" class="friend-compose-count">{{ draft.length }}/1000</span>
            <button v-if="busy" type="button" class="friend-send-button" aria-label="停止回复" title="停止回复" @click="stopReply">
              <ChatIcon name="stop" />
            </button>
            <button v-else type="submit" class="friend-send-button" :disabled="loading || !draft.trim()" aria-label="发送消息">
              <ChatIcon name="send" />
            </button>
          </div>
        </form>
        <Microphone v-else @close="showMic = false" @send="send" @stop="stopReply" @error="error = $event" />
      </footer>
      <div v-if="notice" class="friend-chat-notice" role="status">{{ notice }}</div>
    </section>
  </component>
</template>

<style scoped>
.friend-chat-dialog { padding: 0; }
.friend-chat-inline { width: 100%; min-height: 0; }
.friend-chat-panel {
  position: relative; display: flex; flex-direction: column; overflow: hidden;
  width: min(840px, calc(100vw - 24px)); height: min(780px, calc(100dvh - 28px));
  background: var(--ui-surface); color: var(--ui-text); border: 1px solid var(--ui-border);
  border-radius: var(--ui-radius); font-family: var(--site-font, sans-serif);
}
.friend-chat-inline .friend-chat-panel { width: 100%; height: 100%; border: 0; border-radius: 0; }
.friend-chat-header {
  display: flex; align-items: center; gap: .55rem; min-height: 57px; flex-shrink: 0;
  padding: .6rem clamp(.6rem, 2vw, 1.1rem); border-bottom: 1px solid var(--ui-border);
}
.friend-avatar { width: 32px; height: 32px; flex: 0 0 auto; object-fit: cover; border-radius: 50%; }
.friend-avatar-fallback { display: grid; place-items: center; color: var(--ui-primary); background: var(--ui-control); font-size: .78rem; }
.friend-chat-title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 650; }
.friend-header-actions { display: flex; align-items: center; gap: .25rem; }
.friend-icon-button, .friend-call-entry, .friend-read {
  min-width: 34px; min-height: 34px; display: inline-flex; align-items: center; justify-content: center;
  gap: .35rem; padding: .25rem; color: var(--ui-muted); border-radius: .55rem; white-space: nowrap;
}
.friend-icon-button:hover, .friend-read:hover, .friend-icon-button[aria-pressed="true"], .friend-chat-menu[open] summary {
  background: var(--ui-control); color: var(--ui-text);
}
.friend-call-entry { padding: .3rem .6rem; font-size: .74rem; color: var(--ui-text); background: var(--ui-control); }
.friend-call-entry:hover { color: var(--ui-primary); }
.friend-chat-menu { position: relative; }
.friend-chat-menu summary { cursor: pointer; list-style: none; }
.friend-chat-menu summary::-webkit-details-marker { display: none; }
.friend-menu-items {
  position: absolute; top: calc(100% + .35rem); right: 0; z-index: 4; width: max-content; padding: .28rem;
  border: 1px solid var(--ui-border); border-radius: .75rem; background: var(--ui-surface); box-shadow: var(--ui-shadow);
}
.friend-menu-items button { display: block; width: 100%; padding: .45rem .7rem; text-align: left; border-radius: .45rem; font-size: .79rem; }
.friend-menu-items button:hover { background: var(--ui-control); }
.friend-profile, .friend-search, .friend-chat-alert {
  padding: .55rem 1rem; border-bottom: 1px solid var(--ui-border); font-size: .8rem;
}
.friend-profile p { max-height: 8rem; overflow: auto; overflow-wrap: anywhere; white-space: pre-wrap; }
.friend-profile button { margin-top: .4rem; color: var(--ui-primary); }
.friend-search, .friend-chat-alert { display: flex; align-items: center; justify-content: space-between; gap: .5rem; }
.friend-search input { min-width: 0; flex: 1; padding: .4rem .65rem; border-radius: .5rem; background: var(--ui-control); color: var(--ui-text); }
.friend-search span { color: var(--ui-muted); white-space: nowrap; }
.friend-chat-history {
  flex: 1; min-height: 0; overflow: auto; padding: .8rem clamp(.6rem, 2vw, 1.2rem);
  overscroll-behavior: contain; scrollbar-width: thin;
}
.friend-history-control, .friend-search-empty, .friend-chat-empty { text-align: center; color: var(--ui-muted); font-size: .78rem; }
.friend-history-control button { padding: .4rem .65rem; color: var(--ui-primary); }
.friend-chat-empty { padding: clamp(1.5rem, 8vh, 5rem) .3rem 1rem; }
.friend-chat-empty h3 { font-size: clamp(1rem, 3vw, 1.5rem); color: var(--ui-text); font-weight: 650; }
.friend-chat-empty div { display: flex; justify-content: center; flex-wrap: wrap; gap: .45rem; margin-top: .8rem; }
.friend-chat-empty button { padding: .38rem .6rem; border: 1px solid var(--ui-border); border-radius: .65rem; color: var(--ui-text); }
.friend-chat-empty button:hover { background: var(--ui-control); }
.friend-message { display: flex; align-items: flex-start; gap: .55rem; width: min(100%, 760px); margin: .85rem auto; }
.friend-message .friend-avatar { width: 27px; height: 27px; }
.friend-message.from-me { justify-content: flex-end; }
.friend-message-main { min-width: 0; max-width: calc(100% - 2.2rem); }
.from-me .friend-message-main { max-width: min(86%, 640px); }
.friend-message-meta { display: flex; align-items: center; gap: .45rem; font-size: .66rem; color: var(--ui-muted); }
.from-me .friend-message-meta { justify-content: flex-end; }
.friend-message-bubble { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .91rem; line-height: 1.75; padding: .15rem 0; }
.from-me .friend-message-bubble {
  margin-top: .15rem; padding: .55rem .75rem; border-radius: 1rem 1rem .3rem 1rem;
  background: color-mix(in srgb, var(--ui-primary) 13%, var(--ui-surface)); color: var(--ui-text);
}
.friend-message-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .2rem; color: var(--ui-muted); font-size: .72rem; }
.friend-message-actions button { min-height: 30px; min-width: 30px; }
.friend-message-actions svg { width: 15px; height: 15px; }
.from-me .friend-message-actions { justify-content: flex-end; }
.friend-audio-time, .friend-compose-count { font-variant-numeric: tabular-nums; }
.friend-audio-wave { display: inline-flex; align-items: center; gap: 2px; height: 15px; }
.friend-audio-wave i { width: 2px; height: calc(3px + var(--level) * 12px); border-radius: 2px; background: var(--ui-primary); }
.friend-stream-cursor { color: var(--ui-primary); }
.friend-chat-composer { position: relative; flex-shrink: 0; padding: .55rem max(.6rem, calc((100% - 760px)/2)) max(.65rem, env(safe-area-inset-bottom)); }
.friend-chat-composer form {
  padding: .3rem .45rem; border: 1px solid var(--ui-border); border-radius: 1rem; background: var(--ui-control);
}
.friend-chat-composer form:focus-within { border-color: var(--ui-primary); }
.friend-chat-composer textarea {
  display: block; padding: .38rem .45rem .2rem; width: 100%; min-height: 42px; max-height: 110px; resize: none;
  background: transparent; color: var(--ui-text); border: 0; box-shadow: none; outline: 0; font: inherit; font-size: .87rem;
}
.friend-chat-composer textarea::placeholder { color: var(--ui-muted); }
.friend-compose-tools { display: flex; align-items: center; gap: .2rem; }
.friend-compose-tools .friend-icon-button:hover, .friend-compose-tools .friend-icon-button[aria-pressed="true"] { background: var(--ui-surface); }
.friend-send-button {
  display: grid; place-items: center; flex: 0 0 auto; width: 35px; height: 35px; margin-left: auto;
  border-radius: 50%; color: var(--ui-on-primary); background: var(--ui-primary);
}
.friend-compose-count { margin-left: auto; color: var(--ui-muted); font-size: .67rem; }
.friend-compose-count + .friend-send-button { margin-left: .3rem; }
.friend-emoji-grid {
  position: absolute; bottom: 100%; left: max(.6rem, calc((100% - 760px)/2)); z-index: 3;
  display: grid; grid-template-columns: repeat(8, 1fr); gap: .12rem; padding: .35rem;
  border: 1px solid var(--ui-border); border-radius: .7rem; background: var(--ui-surface); box-shadow: var(--ui-shadow);
}
.friend-emoji-grid button { padding: .25rem; border-radius: .35rem; }
.friend-emoji-grid button:hover { background: var(--ui-control); }
.friend-jump, .friend-chat-notice {
  position: absolute; z-index: 2; left: 50%; transform: translateX(-50%); padding: .4rem .65rem;
  border: 1px solid var(--ui-border); border-radius: .7rem; color: var(--ui-text); background: var(--ui-surface); font-size: .73rem;
}
.friend-jump { bottom: 100%; white-space: nowrap; }
.friend-chat-notice { top: 63px; max-width: 90%; text-align: center; box-shadow: var(--ui-shadow); }
.friend-chat-panel button:disabled { opacity: .5; cursor: default; }
.friend-chat-panel :is(button, summary, input):focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
@media (max-width: 480px) {
  .friend-chat-header { min-height: 53px; }
  .friend-call-entry span { display: none; }
}
</style>
