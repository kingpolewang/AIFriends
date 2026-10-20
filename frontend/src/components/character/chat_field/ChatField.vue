<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import api from '@/js/http/api.js'
import { useUserStore } from '@/stores/user.js'
import { createDiscussionDeltaBuffer } from '@/js/http/multiAgentStream.js'
import { friendHistoryMessages, streamFriendReply } from '@/js/http/friendChatStream.js'
import { createFriendAudio } from '@/js/utils/friend_audio.js'
import Microphone from './input_field/Microphone.vue'

const props = defineProps(['friend'])
const user = useUserStore(), dialog = ref(null), viewport = ref(null), input = ref(null)
const opened = ref(false), history = ref([]), draft = ref(''), busy = ref(false), loading = ref(false), hasMore = ref(true)
const error = ref(''), notice = ref(''), showInfo = ref(false), showEmoji = ref(false), showMic = ref(false), voice = ref(false)
const query = ref(''), searchOpen = ref(false), following = ref(true)
const character = computed(() => props.friend?.character || {})
const visibleMessages = computed(() => { const q = query.value.trim().toLocaleLowerCase(); return q ? history.value.filter(item => item.content.toLocaleLowerCase().includes(q)) : history.value })
const emojis = ['😊','😄','🥰','🤔','😮','🥹','👍','👏','🙏','❤️','✨','🎉','🌷','☕','🎵','🌙']
let lastId = 0, version = 0, request, generating, frame = null, noticeTimer, disposed = false
const drafts = new Map()
let openedFriend = null
const audio = createFriendAudio(message => { if (opened.value) error.value = message })
const stamp = value => value ? new Date(value).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) : ''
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
    const { data } = await api.get('/api/friend/message/get_history/', { params: { friend_id: friendId, last_message_id: reset ? 0 : lastId }, signal: request.signal, timeout: 15000 })
    if (current !== version || !opened.value) return
    if (data.result !== 'success') throw new Error(data.result)
    const records = Array.isArray(data.messages) ? data.messages : []
    const before = viewport.value, oldHeight = before?.scrollHeight || 0, oldTop = before?.scrollTop || 0
    history.value.unshift(...friendHistoryMessages(records, history.value))
    if (records.length) lastId = Math.min(...records.map(item => Number(item.id)))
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
  if (!context) { audio.stop(); return }
  context.deltas.close(); context.controller.abort(); context.reply.streaming = false; context.reply.interrupted = true
  generating = null; busy.value = false; audio.stop()
}
async function showModal() {
  if (openedFriend) drafts.set(openedFriend, draft.value)
  opened.value = true
  await nextTick()
  if (!props.friend || disposed) return
  openedFriend = props.friend.id; draft.value = drafts.get(openedFriend) || ''
  version++; request?.abort(); stopReply()
  history.value = []; lastId = 0; hasMore.value = true; loading.value = false; following.value = true
  query.value = ''; searchOpen.value = false; error.value = ''; showMic.value = false
  try { voice.value = localStorage.getItem('friend-voice-enabled') === 'true' } catch { /* default muted */ }
  if (!dialog.value.open) dialog.value.showModal()
  await loadHistory(true)
  if (opened.value) input.value?.focus()
}
function close() { dialog.value?.close() }
function handleClose() {
  if (openedFriend) drafts.set(openedFriend, draft.value)
  version++; opened.value = false; request?.abort(); stopReply(); showMic.value = false; loading.value = false
  if (frame !== null) { cancelAnimationFrame(frame); frame = null }
}
function toggleVoice() {
  voice.value = !voice.value
  if (!voice.value) audio.stop()
  try { localStorage.setItem('friend-voice-enabled', String(voice.value)) } catch { /* preferences optional */ }
}
async function send(event, spoken) {
  const content = (typeof spoken === 'string' ? spoken : draft.value).trim()
  if (!content || busy.value || loading.value || !props.friend) return
  if (content.length > 1000) { error.value = '每条消息最多 1000 个字符'; return }
  error.value = ''; query.value = ''; showEmoji.value = false
  const human = { id: crypto.randomUUID(), role: 'user', content, created_at: new Date().toISOString() }
  history.value.push(human, { id: crypto.randomUUID(), role: 'ai', content: '', streaming: true, created_at: human.created_at })
  const context = { controller: new AbortController(), reply: history.value.at(-1), version, voice: voice.value }
  context.deltas = createDiscussionDeltaBuffer(batch => { if (generating === context) { context.reply.content += batch.map(([, delta]) => delta).join(''); jump() } })
  generating = context; busy.value = true; draft.value = ''; jump(true)
  if (context.voice) audio.start()
  try {
    await streamFriendReply({ friend_id: props.friend.id, message: content, voice_enabled: context.voice }, { signal: context.controller.signal, onEvent(data) {
      if (generating !== context) return
      if (typeof data.content === 'string') context.deltas.push(context.reply.id, data.content)
      if (data.audio && context.voice && voice.value) audio.push(data.audio)
    } })
    if (generating === context) {
      context.deltas.flush()
      if (!context.reply.content.trim()) throw new Error('本次没有收到回复，请稍后重试')
      if (context.voice) audio.finish()
    }
  } catch (problem) {
    if (generating === context && problem.name !== 'AbortError') {
      context.deltas.flush()
      context.reply.failed = true; error.value = problem.message || '消息发送失败'; audio.stop()
      if (!context.reply.content) draft.value = content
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
onBeforeUnmount(() => { disposed = true; handleClose(); clearTimeout(noticeTimer) })
defineExpose({ showModal })
</script>

<template>
  <dialog ref="dialog" class="modal friend-chat-dialog" @close="handleClose" @click="event => { if (event.target === dialog) close() }">
    <section v-if="opened && friend" class="friend-chat-panel" aria-label="与好友聊天">
      <header class="friend-chat-header"><img v-if="character.photo" :src="character.photo" alt="" /><div class="friend-chat-heading"><h2>{{ character.name }}</h2><span>{{ busy ? '正在回复你的消息…' : '专属对话 · 记录彼此的想法' }}</span></div><div class="friend-header-actions"><button type="button" :aria-pressed="searchOpen" aria-label="搜索已加载消息" @click="searchOpen = !searchOpen">⌕</button><button type="button" :aria-pressed="showInfo" aria-label="角色资料" @click="showInfo = !showInfo">ⓘ</button><button type="button" aria-label="关闭聊天" @click="close">✕</button></div></header>
      <div v-if="showInfo" class="friend-profile"><p>{{ character.profile || '从一句问候开始，慢慢了解彼此。' }}</p><button type="button" :disabled="!history.length" @click="exportHistory">导出已加载记录 ↓</button></div>
      <label v-if="searchOpen" class="friend-search"><span>查找记录</span><input v-model="query" type="search" placeholder="搜索本次已加载消息" /><small>{{ query.trim() ? `${visibleMessages.length} 条匹配` : '仅搜索已加载的记录' }}</small></label>
      <div v-if="error" class="friend-chat-alert" role="alert"><span>{{ error }}</span><button type="button" aria-label="关闭提示" @click="error = ''">×</button></div>
      <div ref="viewport" class="friend-chat-history" role="log" aria-label="好友聊天记录" :aria-live="busy ? 'off' : 'polite'" @scroll.passive="track">
        <div class="friend-history-control"><button v-if="hasMore || loading" type="button" :disabled="loading || busy" @click="loadHistory()">{{ loading ? '正在读取记录…' : '加载更早的消息' }}</button><span v-else>你们的故事，从这里开始</span></div>
        <div v-if="!history.length && !loading" class="friend-chat-empty"><span>☁</span><h3>你好，{{ user.username || '朋友' }}</h3><p>聊聊今天的心情，或分享一个新想法。</p><div><button v-for="idea in ['今天有什么值得开心的事？', '陪我聊聊最近的想法', '给我一点灵感吧']" :key="idea" type="button" @click="draft = idea; input.focus()">{{ idea }}</button></div></div>
        <article v-for="item in visibleMessages" :key="item.id" v-memo="[item, item.content, item.streaming, item.interrupted, item.failed]" class="friend-message" :class="{ 'from-me': item.role === 'user' }"><img v-if="item.role === 'ai' && character.photo" :src="character.photo" class="friend-message-avatar" alt="" /><div class="friend-message-main"><div class="friend-message-name">{{ item.role === 'user' ? '我' : character.name }}<time>{{ stamp(item.created_at) }}</time></div><div class="friend-message-bubble">{{ item.content || (item.streaming ? '正在思考…' : item.failed ? '本次回复未完成' : '已停止本次回复') }}<span v-if="item.streaming" class="friend-stream-cursor" aria-hidden="true">▍</span></div><div class="friend-message-actions"><span v-if="item.streaming">实时回复</span><span v-else-if="item.interrupted">已停止接收</span><span v-else-if="item.failed">未完成</span><button v-if="item.content" type="button" @click="copy(item)">复制</button></div></div></article>
        <p v-if="query.trim() && !visibleMessages.length" class="friend-search-empty">未找到匹配消息，可加载更早的记录后再搜索。</p>
      </div>
      <div class="friend-jump-anchor"><button v-if="!following && history.length" type="button" class="friend-jump" @click="jump(true)">↓ 最新消息</button></div>
      <footer class="friend-chat-composer"><div class="friend-compose-tools"><button type="button" :aria-expanded="showEmoji" @click="showEmoji = !showEmoji">☺ 表情</button><button type="button" :aria-pressed="voice" :disabled="busy && !voice" title="开启语音对下一轮生效，关闭可停止当前播放" @click="toggleVoice">{{ voice ? '♫ 语音回复已开' : '♫ 语音回复已关' }}</button><button type="button" :aria-pressed="showMic" @click="showMic = !showMic">{{ showMic ? '切回键盘' : '使用麦克风' }}</button><button v-if="busy" type="button" class="friend-stop" @click="stopReply">■ 停止生成</button></div><div v-if="showEmoji" class="friend-emoji-grid" aria-label="选择表情"><button v-for="value in emojis" :key="value" type="button" :aria-label="value" @click="emoji(value)">{{ value }}</button></div>
        <form v-show="!showMic" @submit.prevent="send"><textarea ref="input" v-model="draft" maxlength="1000" rows="2" aria-label="聊天消息" placeholder="写下你想说的话…" @keydown="keyboard"></textarea><div class="friend-compose-bottom"><span>Enter 发送 · Shift + Enter 换行 <small>{{ draft.length }}/1000</small></span><button type="submit" class="btn btn-primary btn-sm" :disabled="busy || loading || !draft.trim()">{{ busy ? '回复中…' : '发送 ↗' }}</button></div></form>
        <Microphone v-if="showMic" @close="showMic = false" @send="send" @stop="stopReply" @error="error = $event" />
      </footer><div v-if="notice" class="friend-chat-notice" role="status">{{ notice }}</div>
    </section>
  </dialog>
</template>

<style scoped>
.friend-chat-dialog { color: var(--ui-text); }
.friend-chat-dialog::backdrop { background: rgb(0 0 0 / .5); backdrop-filter: blur(3px); }
.friend-chat-panel { display: flex; flex-direction: column; position: relative; width: min(880px, calc(100vw - 32px)); height: min(820px, calc(100dvh - 48px)); min-height: 0; overflow: hidden; background: var(--ui-surface); color: var(--ui-text); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); box-shadow: var(--ui-shadow); font-family: var(--site-font, sans-serif); }
.friend-chat-header { display: flex; align-items: center; gap: .9rem; padding: 1.1rem 1.5rem; border-bottom: 1px solid var(--ui-border); flex-shrink: 0; }
.friend-chat-header > img { width: 44px; height: 44px; border-radius: 50%; object-fit: cover; border: 1px solid var(--ui-border); }
.friend-chat-heading { flex: 1; min-width: 0; } .friend-chat-heading h2 { font-size: 1.05rem; font-weight: 650; overflow-wrap: anywhere; } .friend-chat-heading > span { color: var(--ui-muted); font-size: .68rem; }
.friend-header-actions { display: flex; gap: .3rem; } .friend-header-actions button { width: 32px; height: 32px; border-radius: .5rem; color: var(--ui-text); background: var(--ui-control); border: 1px solid var(--ui-border); }
.friend-profile { padding: 1rem 1.5rem; border-bottom: 1px solid var(--ui-border); background: var(--ui-control); font-size: .78rem; line-height: 1.8; } .friend-profile p { white-space: pre-wrap; max-height: 110px; overflow-y: auto; overflow-wrap: anywhere; } .friend-profile button { color: var(--ui-primary); font-size: .7rem; margin-top: .4rem; }
.friend-search { display: flex; align-items: center; flex-wrap: wrap; gap: .5rem; padding: .6rem 1.5rem; border-bottom: 1px solid var(--ui-border); font-size: .7rem; } .friend-search input { flex: 1; min-width: 100px; background: var(--ui-control); color: var(--ui-text); padding: .45rem .65rem; border: 1px solid var(--ui-border); border-radius: .4rem; } .friend-search small { color: var(--ui-muted); }
.friend-chat-alert { display: flex; justify-content: space-between; gap: .7rem; padding: .7rem 1.5rem; color: var(--ui-text); border-bottom: 1px solid var(--ui-border); border-left: 3px solid var(--ui-primary); background: var(--ui-control); font-size: .75rem; }
.friend-chat-history { flex: 1 1 0; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: .5rem 1.8rem 1rem; scrollbar-gutter: stable; }
.friend-history-control { display: flex; justify-content: center; padding: .65rem; color: var(--ui-muted); font-size: .65rem; } .friend-history-control button { color: var(--ui-primary); padding: .3rem .7rem; }
.friend-message { display: flex; align-items: flex-start; gap: .65rem; margin: 1.2rem 0; } .friend-message-avatar { width: 32px; height: 32px; border-radius: 50%; object-fit: cover; flex-shrink: 0; }
.friend-message-main { min-width: 0; max-width: 84%; } .friend-message.from-me { flex-direction: row-reverse; } .from-me .friend-message-main { max-width: 80%; }
.friend-message-name { display: flex; align-items: center; gap: .7rem; font-size: .67rem; color: var(--ui-muted); margin-bottom: .4rem; } .friend-message-name time { font-size: .6rem; } .from-me .friend-message-name { justify-content: flex-end; }
.friend-message-bubble { white-space: pre-wrap; overflow-wrap: anywhere; background: var(--ui-control); color: var(--ui-text); padding: .8rem 1rem; border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .8rem); line-height: 1.9; font-size: .88rem; }
.from-me .friend-message-bubble { color: var(--ui-on-primary); background: var(--ui-primary); border-color: transparent; }
.friend-message-actions { display: flex; gap: .6rem; align-items: center; margin-top: .2rem; color: var(--ui-muted); font-size: .6rem; min-height: 25px; } .friend-message-actions button { padding: .2rem .3rem; } .friend-message-actions button:hover { color: var(--ui-text); } .from-me .friend-message-actions { justify-content: flex-end; }
.friend-chat-empty { text-align: center; padding: 2.5rem 1rem; color: var(--ui-muted); } .friend-chat-empty > span { font-size: 2rem; color: var(--ui-primary); } .friend-chat-empty h3 { color: var(--ui-text); font-size: 1.3rem; margin: .8rem 0; } .friend-chat-empty p { font-size: .8rem; } .friend-chat-empty > div { display: flex; flex-wrap: wrap; gap: .5rem; justify-content: center; margin-top: 1.5rem; } .friend-chat-empty button { padding: .5rem .8rem; border: 1px solid var(--ui-border); background: var(--ui-control); color: var(--ui-text); font-size: .7rem; border-radius: .7rem; }
.friend-search-empty { text-align: center; color: var(--ui-muted); font-size: .75rem; padding: 2rem; }
.friend-chat-composer { padding: .7rem 1.3rem 1rem; border-top: 1px solid var(--ui-border); background: var(--ui-surface); flex-shrink: 0; }
.friend-compose-tools { display: flex; flex-wrap: wrap; align-items: center; gap: .4rem 1rem; margin-bottom: .55rem; } .friend-compose-tools button { padding: .3rem 0; color: var(--ui-muted); font-size: .68rem; } .friend-compose-tools button[aria-pressed="true"], .friend-compose-tools .friend-stop { color: var(--ui-primary); } .friend-stop { margin-left: auto; }
.friend-chat-composer form { background: var(--ui-control); border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .75rem); overflow: hidden; }
.friend-chat-composer form:focus-within { border-color: var(--ui-primary); }
.friend-chat-dialog .friend-chat-composer textarea { display: block; width: 100%; height: 72px; min-height: 60px; max-height: 140px; padding: .75rem .9rem; resize: vertical; background: transparent; color: var(--ui-text); font: .85rem/1.7 var(--site-font, sans-serif); border: 0; border-radius: 0; box-shadow: none; outline: none; }
.friend-chat-composer textarea::placeholder { color: var(--ui-muted); }
.friend-compose-bottom { display: flex; justify-content: space-between; align-items: center; gap: .5rem; padding: .35rem .6rem .5rem .9rem; } .friend-compose-bottom > span { font-size: .6rem; color: var(--ui-muted); } .friend-compose-bottom small { margin-left: .8rem; }
.friend-emoji-grid { display: flex; flex-wrap: wrap; gap: .3rem; padding: .5rem; margin-bottom: .6rem; border: 1px solid var(--ui-border); background: var(--ui-control); border-radius: .6rem; } .friend-emoji-grid button { width: 32px; height: 32px; font-size: 1.15rem; border-radius: .4rem; } .friend-emoji-grid button:hover { background: var(--ui-surface); }
.friend-jump-anchor { height: 0; position: relative; z-index: 2; } .friend-jump { position: absolute; left: 50%; bottom: .8rem; transform: translateX(-50%); padding: .4rem .8rem; border: 1px solid var(--ui-border); border-radius: 1rem; background: var(--ui-surface); color: var(--ui-primary); font-size: .7rem; box-shadow: var(--ui-shadow); white-space: nowrap; }
.friend-chat-notice { position: absolute; top: 5.5rem; left: 50%; transform: translateX(-50%); padding: .6rem 1rem; border: 1px solid var(--ui-border); border-radius: .6rem; background: var(--ui-surface); color: var(--ui-text); font-size: .75rem; box-shadow: var(--ui-shadow); }
.friend-chat-panel button:focus-visible, .friend-chat-panel input:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
.friend-stream-cursor { color: var(--ui-primary); animation: friend-blink 1s steps(2) infinite; } @keyframes friend-blink { 50% { opacity: 0; } }
@media(max-width: 600px) { .friend-chat-panel { width: calc(100vw - 12px); height: calc(100dvh - 16px); border-radius: var(--ui-radius-sm, .7rem); } .friend-chat-header { padding: .85rem; gap: .6rem; } .friend-chat-header > img { width: 36px; height: 36px; } .friend-chat-heading h2 { font-size: .95rem; } .friend-chat-heading > span { font-size: .6rem; } .friend-chat-history { padding-inline: .8rem; } .friend-chat-composer { padding: .6rem .7rem; } .friend-compose-tools { gap: .35rem .7rem; } .friend-compose-bottom > span { font-size: .55rem; } .friend-compose-bottom small { display: none; } .friend-message-main { max-width: calc(100% - 40px); } .friend-chat-composer textarea { height: 60px; } .friend-profile, .friend-search { padding: .65rem .85rem; } }
@media(prefers-reduced-motion: reduce) { .friend-stream-cursor { animation: none; } }
</style>
