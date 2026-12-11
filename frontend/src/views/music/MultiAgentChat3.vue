<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useUserStore } from '@/stores/user.js'
import { createDiscussionDeltaBuffer, markDiscussionInterrupted, readDiscussionStream, reconcileDiscussionMessages, upsertDiscussionMessage } from '@/js/http/multiAgentStream.js'
import ModelPicker from '@/components/music/ModelPicker.vue'

const user = useUserStore()
const rooms = ref([]), active = ref(null), messages = ref([]), models = ref([]), chars = ref([])
const text = ref(''), error = ref(''), sending = ref(false), saving = ref(false)
const run = ref(null), controlPending = ref(false), streamingSpeaker = ref(''), streamMeta = ref(null)
const canUse = ref(false), accessChecked = ref(false), connectionChecks = ref({})
const roomLoadFailed = ref(false)
const roomSearch = ref(''), focusMode = ref(false), copiedMessage = ref(null)
const mobileRoomsOpen = ref(false)
const composerExpanded = ref(false), composerInput = ref(null)
let copyTimer
const settingsDialog = ref(null), messagesViewport = ref(null), followLatest = ref(true)
const bubbleElements = new Map(), bubbleFollow = new Map()
let connectionVersion = 0, roomVersion = 0, localStream = null, pollTimer, disposed = false
let scrollFrame = null, forceScroll = false, messageRequest = null
const baseURL = CONFIG_API.HTTP_URL.replace(/\/+$/, '')
const busy = computed(() => sending.value || ['running', 'paused'].includes(run.value?.status))
const canControl = computed(() => run.value?.can_control && ['running', 'paused'].includes(run.value?.status))
const statusText = computed(() => run.value?.status === 'paused' ? '讨论已暂停' : busy.value ? (streamingSpeaker.value || run.value?.current_speaker ? `${streamingSpeaker.value || run.value.current_speaker} 正在发言` : '正在连接 SSE…') : run.value?.status === 'stopped' ? '已打断，内容已保留' : '准备就绪')
const form = ref({ name: '灵感圆桌', topic: '一起讨论今天的想法', system_prompt: '保持友好、具体、有建设性的多轮讨论。', model_name: 'deepseek-chat', agent_count: 2, interval_seconds: 0, flow_mode: 'round_robin', turn_order: 'configured' })
const participants = ref([])
const orderOptions = [
  { value: 'configured', title: '固定顺序', description: '每次让全部 Agent 按下方列表顺序回应。' },
  { value: 'round_robin', title: '循环单人', description: '每次只让一位 Agent 回应，自动轮换；自由讨论时进行两轮并轮换起始位。' },
  { value: 'random', title: '随机顺序', description: '全部 Agent 回应，每轮随机排列顺序。' },
]
const flowOptions = [
  { value: 'round_robin', title: '逐位回应', description: '每位 Agent 独立回答当前问题。' },
  { value: 'moderated', title: '主持串联', description: '承接上一位的发言，再给出行动建议。' },
  { value: 'free', title: '自由讨论', description: '自动进行两轮互相回应，不需要用户逐次触发。' },
]
const orderOption = computed(() => orderOptions.find(item => item.value === form.value.turn_order) || orderOptions[0])
const flowOption = computed(() => flowOptions.find(item => item.value === form.value.flow_mode) || flowOptions[0])
const visibleRooms = computed(() => {
  const query = roomSearch.value.trim().toLocaleLowerCase()
  return query ? rooms.value.filter(room => `${room.name} ${room.topic || ''}`.toLocaleLowerCase().includes(query)) : rooms.value
})
const enabledAgents = computed(() => (active.value?.participants || []).filter(p => p.enabled !== false))
const savedFlowTitle = computed(() => flowOptions.find(option => option.value === active.value?.flow_mode)?.title || '逐位回应')
const currentAgentId = computed(() => streamMeta.value?.message?.participant_id || messages.value.find(item => item.streaming)?.participant_id)
function isCurrentAgent(p) { return busy.value && (currentAgentId.value ? p.id === currentAgentId.value : p.name === run.value?.current_speaker) }
function agentForMessage(item) { return active.value?.participants?.find(p => p.id === item.participant_id) }
function avatarText(item) {
  if (item.speaker_type === 'human') return '我'
  if (item.speaker_type === 'system') return '!'
  return Array.from(item.speaker_name || 'AI').slice(0, /^[a-z]/i.test(item.speaker_name || '') ? 2 : 1).join('').toUpperCase()
}
function messageTime(item) {
  if (!item.created_at) return '刚刚'
  const date = new Date(item.created_at)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}
async function copyMessage(item) {
  try {
    await navigator.clipboard.writeText(item.content || '')
    if (disposed) return
    copiedMessage.value = item.id; clearTimeout(copyTimer)
    copyTimer = setTimeout(() => { copiedMessage.value = null }, 2000)
  } catch { error.value = '复制失败，请选中消息文字手动复制' }
}
const orderPreview = computed(() => {
  // Display saved configuration while edits are still a draft in the dialog.
  const room = active.value
  const list = (room?.participants || []).filter(item => item.enabled !== false).map(item => item.name)
  if (!list.length) return '先在配置中添加参与者'
  if (room.flow_mode === 'free') return `两轮讨论 · ${room.turn_order === 'random' ? '每轮随机排序' : list.join(' → ')}`
  if (room.turn_order === 'random') return `${list.length} 位 Agent · 随机排序`
  if (room.turn_order === 'round_robin') return `${list.length} 位 Agent · 每次一位，依次轮换`
  return list.join(' → ')
})
const checkKey = (p, i) => String(p.id || `new-${i}`)
const connectionState = (p, i) => connectionChecks.value[checkKey(p, i)]
function useCustomApi(p) { p.use_system_api = false }
function changeApiMode(p) {
  if (p.use_system_api) { p.api_base = ''; p.api_key = ''; p.has_custom_api_key = false; p.clear_api_key = true }
}
async function testConnection(p, i) {
  const key = checkKey(p, i), version = connectionVersion
  if (connectionChecks.value[key]?.loading) return
  connectionChecks.value[key] = { loading: true, message: '正在检查模型和 SSE 连接…' }
  try {
    const { data } = await api.post('/api/multi-agent/test-connection/', { ...p, default_model: form.value.model_name }, { timeout: 45000 })
    if (version === connectionVersion) connectionChecks.value[key] = { ok: true, message: `${data.model} · ${data.api_source === 'custom' ? '自定义 API' : '系统 API'} · SSE 正常：${data.sample}` }
  } catch (e) {
    if (version === connectionVersion) connectionChecks.value[key] = { ok: false, message: e?.response?.data?.result || '连接测试失败或超时，请检查服务器网络' }
  }
}
function participant(index) { return { name: `小助手 ${String.fromCharCode(65 + index)}`, character_id: '', model_name: '', api_base: '', api_key: '', use_system_api: true, system_prompt: '', enabled: true } }
function resize() {
  const count = Math.max(1, Math.min(8, Number(form.value.agent_count || 2)))
  form.value.agent_count = count
  while (participants.value.length < count) participants.value.push(participant(participants.value.length))
  participants.value = participants.value.slice(0, count)
}
function resetDraft(room) {
  connectionVersion += 1; connectionChecks.value = {}
  form.value = { ...form.value, ...room }
  participants.value = (room.participants || []).map(item => ({ ...item, character_id: item.character_id || '', model_name: item.model_name || '', api_key: '', use_system_api: item.use_system_api !== false, enabled: item.enabled !== false }))
  resize()
}
function openSettings() { if (!active.value?.can_configure) return; resetDraft(active.value); settingsDialog.value?.showModal() }
async function toggleComposer() {
  composerExpanded.value = !composerExpanded.value
  await nextTick()
  if (composerExpanded.value) composerInput.value?.focus()
}
function rememberBubble(el, id) { if (el) bubbleElements.set(id, el); else { bubbleElements.delete(id); bubbleFollow.delete(id) } }
function trackBubble(event, id) { const el = event.target; bubbleFollow.set(id, el.scrollHeight - el.scrollTop - el.clientHeight < 40) }
function trackScroll() { const el = messagesViewport.value; if (el) followLatest.value = el.scrollHeight - el.scrollTop - el.clientHeight < 70 }
async function scrollLatest(force = false) {
  if (disposed) return
  forceScroll ||= force
  if (scrollFrame !== null) return
  scrollFrame = requestAnimationFrame(async () => {
    await nextTick()
    scrollFrame = null
    if (disposed) return
    const force = forceScroll; forceScroll = false
    const el = messagesViewport.value
    const id = streamMeta.value?.messageId, bubble = bubbleElements.get(id)
    // Read layout together, then write scroll positions once per animation frame.
    const outerHeight = el && (force || followLatest.value) ? el.scrollHeight : null
    const bubbleHeight = bubble && bubbleFollow.get(id) !== false ? bubble.scrollHeight : null
    if (outerHeight !== null) el.scrollTop = outerHeight
    if (bubbleHeight !== null) bubble.scrollTop = bubbleHeight
    if (force) followLatest.value = true
  })
}
async function refreshMessages(roomId = active.value?.id) {
  if (!roomId || sending.value || disposed) return
  const version = roomVersion
  if (messageRequest?.roomId === roomId && messageRequest.version === version) return messageRequest.promise
  messageRequest?.controller.abort()
  const request = { roomId, version, controller: new AbortController() }
  messageRequest = request
  request.promise = (async () => {
    const { data } = await api.get(`/api/multi-agent/rooms/${roomId}/messages/`, { signal: request.controller.signal, timeout: 15000 })
    if (disposed || active.value?.id !== roomId || version !== roomVersion || sending.value) return
    const next = reconcileDiscussionMessages(messages.value, data.messages || [])
    const changed = next.length !== messages.value.length || next.some((item, index) => item !== messages.value[index])
    if (changed) messages.value = next
    run.value = data.active_run || (run.value ? { ...run.value, status: messages.value.at(-1)?.status === 'interrupted' ? 'stopped' : 'completed' } : null)
    if (changed) void scrollLatest()
  })()
  try { return await request.promise }
  finally { if (messageRequest === request) messageRequest = null }
}
async function reloadMessages() {
  try { await refreshMessages() }
  catch (problem) { if (!disposed && problem.code !== 'ERR_CANCELED') error.value = '消息刷新失败，请稍后重试' }
}
async function load() {
  if (sending.value) return
  error.value = ''; roomLoadFailed.value = false; accessChecked.value = false
  try {
    const { data } = await api.get('/api/multi-agent/rooms/', { timeout: 20000 })
    if (disposed) return
    if (!data || data.result !== 'success' || !Array.isArray(data.rooms)) throw new Error('房间接口返回异常，请联系管理员检查服务部署')
    canUse.value = Boolean(data.can_use_multi_agent ?? data.can_configure)
    user.canConfigureMultiAgent = Boolean(data.can_configure)
    rooms.value = data.rooms || []; models.value = data.models || []
    if (!canUse.value) { active.value = null; messages.value = []; return }
    if (rooms.value.length) await choose(rooms.value.find(room => room.id === active.value?.id) || rooms.value[0])
    else if (data.can_configure) await create()
  } catch (e) {
    if (disposed) return
    roomLoadFailed.value = true
    error.value = e?.response?.data?.result || e?.response?.data?.detail || (e?.response?.status >= 500 ? '多 Agent 服务暂不可用，请联系管理员检查数据库迁移和服务日志。' : e?.message || '网络连接失败，请稍后重试')
  }
  finally { accessChecked.value = true }
}
async function loadChars() {
  if (!user.id) return
  try { const { data } = await api.get('/api/create/character/get_list/', { params: { item_count: 0, user_id: user.id } }); chars.value = data.characters || [] } catch { /* optional */ }
}
function detachStream() {
  const context = localStream
  if (!context) return
  context.deltas.close()
  localStream = null
  // keepalive also works when the route is unmounted before the request ends.
  if (!context.finished) void fetch(`${baseURL}/api/multi-agent/rooms/${context.roomId}/control/`, {
    method: 'POST', credentials: 'include', keepalive: true,
    headers: { 'Content-Type': 'application/json', ...(user.accessToken ? { Authorization: `Bearer ${user.accessToken}` } : {}) },
    body: JSON.stringify({ run_id: context.id, action: 'stop' }),
  }).catch(() => {})
  context.controller.abort()
  sending.value = false; streamingSpeaker.value = ''; streamMeta.value = null
}
async function choose(room) {
  mobileRoomsOpen.value = false
  if (active.value?.id === room.id && sending.value) return
  if (active.value?.id !== room.id) detachStream()
  const version = ++roomVersion
  messageRequest?.controller.abort()
  bubbleElements.clear(); bubbleFollow.clear(); followLatest.value = true
  active.value = room; messages.value = []; run.value = room.active_run || null; error.value = ''
  resetDraft(room)
  try { await refreshMessages(room.id); if (version === roomVersion) void scrollLatest(true) }
  catch (e) { if (version === roomVersion) error.value = e?.response?.data?.result || '消息加载失败，请刷新重试' }
}
async function create() {
  if (!user.canConfigureMultiAgent || saving.value) return
  saving.value = true; resize()
  try { const { data } = await api.post('/api/multi-agent/rooms/', { ...form.value, name: '新建讨论房间', participants: participants.value }); rooms.value.unshift(data.room); await choose(data.room); openSettings() }
  catch (e) { error.value = e?.response?.data?.result || '创建房间失败' }
  finally { saving.value = false }
}
async function save() {
  if (!active.value || busy.value || saving.value) return
  if (!form.value.model_name?.trim()) { error.value = '请选择或填写房间默认模型'; return }
  saving.value = true; resize()
  try {
    const { data } = await api.patch(`/api/multi-agent/rooms/${active.value.id}/`, { ...form.value, participants: participants.value })
    rooms.value = rooms.value.map(room => room.id === data.room.id ? data.room : room)
    active.value = data.room; resetDraft(data.room); settingsDialog.value?.close()
  } catch (e) { error.value = e?.response?.data?.result || '保存失败' }
  finally { saving.value = false }
}
async function removeRoom() {
  if (!active.value || busy.value || !confirm(`删除聊天室“${active.value.name}”及全部消息？`)) return
  try {
    await api.delete(`/api/multi-agent/rooms/${active.value.id}/`)
    rooms.value = rooms.value.filter(room => room.id !== active.value.id); settingsDialog.value?.close()
    if (rooms.value.length) await choose(rooms.value[0])
    else { active.value = null; messages.value = []; run.value = null }
  } catch (e) { error.value = e?.response?.data?.result || '删除失败' }
}
async function controlRun(action) {
  if (!active.value || !canControl.value || controlPending.value) return
  const roomId = active.value.id, runId = run.value.id
  controlPending.value = true; error.value = ''
  try {
    const { data } = await api.post(`/api/multi-agent/rooms/${roomId}/control/`, { run_id: runId, action })
    if (active.value?.id !== roomId || run.value?.id !== runId) return
    run.value = data.run
    if (data.run.status === 'stopped') {
      localStream?.deltas.flush()
      markDiscussionInterrupted(messages.value)
      if (localStream?.id === runId) { localStream.finished = true; localStream.controller.abort() }
      streamingSpeaker.value = ''; streamMeta.value = null
    }
  } catch (e) { error.value = e?.response?.data?.result || '操作失败，请重试' }
  finally { controlPending.value = false }
}
function handleSseEvent(payload, context) {
  if (context !== localStream || active.value?.id !== context.roomId) return
  if (payload.type === 'delta') {
    context.deltas.push(streamMeta.value?.messageId, payload.content || '')
    return
  }
  context.deltas.flush()
  if (payload.type === 'run_started') {
    run.value = payload.run
    upsertDiscussionMessage(messages.value, payload.human_message, context.optimisticId)
  } else if (payload.type === 'run_state' && payload.run_id === run.value?.id && !controlPending.value) {
    // A late heartbeat must not undo an acknowledged stop.
    if (run.value.status !== 'stopped') run.value.status = payload.status
  } else if (payload.type === 'agent_start') {
    const item = { ...payload.message, streaming: true, round_index: payload.round_index, total_rounds: payload.total_rounds }
    upsertDiscussionMessage(messages.value, item)
    streamingSpeaker.value = payload.speaker_name || 'Agent'; streamMeta.value = { ...payload, messageId: item.id }
    if (run.value) run.value.current_speaker = streamingSpeaker.value
  } else if (payload.type === 'agent_error') {
    error.value = `${payload.speaker_name || 'Agent'}：${payload.error || 'API 调用失败'}`
  } else if (payload.type === 'agent_done') {
    upsertDiscussionMessage(messages.value, { ...payload.message, streaming: false, round_index: payload.round_index })
    streamingSpeaker.value = ''; streamMeta.value = null
  } else if (payload.type === 'run_stopped') {
    context.finished = true
    if (run.value) run.value.status = 'stopped'
    markDiscussionInterrupted(messages.value); streamingSpeaker.value = ''; streamMeta.value = null
  } else if (payload.type === 'done') {
    context.finished = true
    for (const item of payload.messages || []) upsertDiscussionMessage(messages.value, item)
    if (run.value && run.value.status !== 'stopped') run.value.status = 'completed'
    streamingSpeaker.value = ''; streamMeta.value = null
  }
  void scrollLatest()
}
async function send() {
  if (!canUse.value) { error.value = '多 Agent 对话尚未授权，请联系管理员'; return }
  const value = text.value.trim()
  if (!value || !active.value || busy.value) return
  // An earlier GET must not replace a newly completed discussion with its stale snapshot.
  roomVersion += 1; messageRequest?.controller.abort(); messageRequest = null
  const context = { id: crypto.randomUUID(), roomId: active.value.id, optimisticId: `local-${Date.now()}`, controller: new AbortController(), finished: false }
  context.deltas = createDiscussionDeltaBuffer(batch => {
    if (disposed || context !== localStream || active.value?.id !== context.roomId) return
    for (const [id, delta] of batch) {
      const item = messages.value.find(message => message.id === id)
      if (item) item.content = (item.content || '') + delta
    }
    void scrollLatest()
  })
  localStream = context; sending.value = true; error.value = ''; run.value = null
  messages.value.push({ id: context.optimisticId, speaker_type: 'human', speaker_name: user.username, content: value })
  void scrollLatest(true)
  try {
    const request = () => fetch(`${baseURL}/api/multi-agent/rooms/${context.roomId}/messages/`, {
      method: 'POST', credentials: 'include', signal: context.controller.signal,
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...(user.accessToken ? { Authorization: `Bearer ${user.accessToken}` } : {}) },
      body: JSON.stringify({ message: value, run_id: context.id }),
    })
    let response = await request()
    if (response.status === 401 && !context.controller.signal.aborted) {
      const { data } = await api.post('/api/user/account/refresh_token/', {}, { skipAuthRefresh: true })
      user.setAccessToken(data.access); response = await request()
    }
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}))
      if (context === localStream) {
        messages.value = messages.value.filter(item => item.id !== context.optimisticId)
        if (payload.active_run) run.value = payload.active_run
      }
      throw new Error(payload.result || payload.detail || '发送失败')
    }
    if (context === localStream) { text.value = ''; composerExpanded.value = false }
    await readDiscussionStream(response, payload => handleSseEvent(payload, context))
    if (!context.finished && !context.controller.signal.aborted) throw new Error('流式连接已中断，已收到的内容会保留，请重新发起讨论')
  } catch (e) {
    if (context === localStream && e.name !== 'AbortError') error.value = e?.message || '发送失败'
  } finally {
    context.deltas.close()
    if (context === localStream) {
      if (!context.finished) detachStream()
      else localStream = null
      sending.value = false; streamingSpeaker.value = ''; streamMeta.value = null
      try { await refreshMessages(context.roomId) } catch { markDiscussionInterrupted(messages.value) }
    }
  }
}
onMounted(() => {
  void Promise.all([load(), loadChars()])
  pollTimer = setInterval(() => {
    if (!document.hidden && active.value && !sending.value && !controlPending.value && ['running', 'paused'].includes(run.value?.status)) void refreshMessages().catch(() => {})
  }, 2500)
})
onBeforeUnmount(() => { disposed = true; roomVersion += 1; clearInterval(pollTimer); clearTimeout(copyTimer); messageRequest?.controller.abort(); if (scrollFrame !== null) cancelAnimationFrame(scrollFrame); detachStream(); bubbleElements.clear(); bubbleFollow.clear() })
</script>

<template>
  <div class="page-container multi-agent-page pb-24">
    <datalist id="multi-agent-model-options"><option v-for="model in models" :key="model" :value="model"></option></datalist>
    <div class="multi-agent-hero mb-5">
      <div><p class="text-sm text-primary font-semibold tracking-[0.24em]">COLLABORATION LAB</p><h1 class="text-3xl font-bold mt-2">多 Agent 聊天室</h1><p class="ma-muted text-sm mt-2">多个视角，一起讨论。支持独立模型、流式输出与随时暂停。</p></div>
      <div class="ma-page-actions"><button v-if="canUse && accessChecked && !roomLoadFailed" class="btn btn-outline btn-sm" :aria-pressed="focusMode" @click="focusMode = !focusMode">{{ focusMode ? '显示房间列表' : '专注阅读' }}</button><button v-if="user.canConfigureMultiAgent" class="btn btn-primary btn-sm" :disabled="saving || !accessChecked || roomLoadFailed" @click="create">＋ 新建房间</button></div>
    </div>
    <div v-if="error" class="alert alert-warning mb-4" role="alert"><span>{{ error }}</span><button class="btn btn-ghost btn-xs" aria-label="关闭提示" @click="error = ''">×</button></div>
    <div v-if="!accessChecked" class="route-skeleton" role="status"><span class="loading loading-spinner"></span>正在确认对话权限…</div>
    <div v-else-if="roomLoadFailed" class="multi-agent-access-card glass-card" role="status"><h2>暂时无法加载讨论房间</h2><p>请根据上方提示检查服务状态。恢复后可直接重试，无需重复创建房间或重新申请授权。</p><button class="btn btn-primary" @click="load">重新加载</button></div>
    <div v-else-if="!canUse" class="multi-agent-access-card glass-card"><h2>多 Agent 对话需要授权</h2><p>请联系管理员，在 admin 的用户页面为账号开启「允许使用和配置多 Agent 对话」。</p><button class="btn btn-primary" @click="load">刷新权限</button></div>
    <div v-else class="ma-workspace" :class="{ 'is-focused': focusMode }">
      <aside class="glass-card multi-agent-side" :class="{ 'is-mobile-open': mobileRoomsOpen }">
        <button class="ma-mobile-room-toggle" :aria-expanded="mobileRoomsOpen" aria-controls="ma-room-navigation" @click="mobileRoomsOpen = !mobileRoomsOpen"><span>当前房间 <b>{{ active?.name || '未选择' }}</b></span><span>{{ mobileRoomsOpen ? '收起 ↑' : '切换房间 ↓' }}</span></button>
        <div class="ma-side-heading"><div><p class="ma-section-eyebrow">你的讨论空间</p><h2 class="font-bold">讨论房间</h2></div><span class="ma-count">{{ rooms.length }}</span></div>
        <label v-if="rooms.length > 5 || roomSearch" class="ma-room-search"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></svg><input v-model="roomSearch" type="search" placeholder="筛选房间或主题" aria-label="筛选房间或主题" /></label>
        <nav id="ma-room-navigation" class="ma-room-list" aria-label="讨论房间">
          <button v-for="room in visibleRooms" :key="room.id" class="multi-agent-room" :class="{ 'multi-agent-room-active': active?.id === room.id }" :aria-current="active?.id === room.id ? 'true' : undefined" @click="choose(room)">
            <span class="ma-room-icon" aria-hidden="true">◈</span><span class="ma-room-copy"><span class="font-semibold truncate">{{ room.name }}</span><span class="ma-muted text-xs truncate">{{ room.topic || '开放讨论' }}</span><span class="ma-room-meta">{{ room.agent_count }} 位 Agent<span>·</span>{{ flowOptions.find(option => option.value === room.flow_mode)?.title }}</span></span><span v-if="active?.id === room.id" class="ma-room-selected" aria-label="当前房间"></span>
          </button>
          <p v-if="!visibleRooms.length" class="ma-muted p-4 text-sm">{{ roomSearch.trim() ? '没有匹配的房间，试试其他关键词' : '暂无房间，创建你的第一个讨论空间' }}</p>
        </nav>
        <div class="ma-side-note"><span class="ma-status-dot"></span><p>把一个问题，交给多个视角。<br><small>配置可收起，注意力留给讨论。</small></p></div>
      </aside>
      <section class="glass-card multi-agent-chat" aria-label="Agent 对话">
        <header class="multi-agent-chat-header">
          <div class="ma-heading-row"><span class="ma-chat-emblem" aria-hidden="true">◈</span><div class="min-w-0 flex-1"><div class="ma-room-title"><h2 :title="active?.name">{{ active?.name || '选择一个房间' }}</h2><span v-if="active" class="ma-flow-label">{{ savedFlowTitle }}</span></div><p class="ma-topic" :title="active?.topic">{{ active?.topic || '从一个问题开始，听见不同的思考' }}</p></div><button v-if="active?.can_configure" class="btn btn-outline btn-sm ma-config-button" @click="openSettings"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M4 7h16M4 17h16M8 4v6M16 14v6"/></svg>配置</button></div>
          <details v-if="active" class="ma-roster"><summary><span class="ma-roster-heading">{{ enabledAgents.length }} 位参与者</span><span class="ma-muted truncate" :title="orderPreview">{{ orderPreview }}</span><span class="ma-roster-toggle">详情</span></summary><div class="ma-roster-list"><span v-for="(p, index) in active.participants" :key="p.id" class="ma-agent-chip" :class="{ 'is-disabled': p.enabled === false, 'is-current': isCurrentAgent(p) }"><span class="ma-agent-index">{{ String(index + 1).padStart(2, '0') }}</span><span class="min-w-0"><b>{{ p.name }}</b><small>{{ p.model_name || active.model_name }} · {{ p.use_system_api ? '系统 API' : '自定义 API' }}</small></span><span v-if="isCurrentAgent(p)" class="ma-chip-status">{{ run?.status === 'paused' ? '已暂停' : '发言中' }}</span><span v-else-if="p.enabled === false" class="ma-chip-status">已停用</span></span></div></details>
        </header>
        <div class="ma-run-toolbar">
          <div class="ma-status-copy"><span class="ma-run-state" role="status"><span v-if="busy && run?.status !== 'paused'" class="loading loading-dots loading-xs"></span><span v-else class="ma-status-dot" :class="{ 'is-paused': run?.status === 'paused' }"></span><span>{{ statusText }}</span></span><span v-if="streamMeta" class="ma-progress-meta">第 {{ streamMeta.round_index }} / {{ streamMeta.total_rounds }} 轮 · Agent {{ streamMeta.agent_index }} / {{ streamMeta.total_agents }}</span><span v-else-if="messages.length" class="ma-progress-meta">{{ messages.length }} 条消息</span></div>
          <div v-if="canControl" class="ma-run-actions"><button class="btn btn-outline btn-sm" :disabled="controlPending" @click="controlRun(run.status === 'paused' ? 'resume' : 'pause')">{{ run.status === 'paused' ? '▶ 继续' : 'Ⅱ 暂停' }}</button><button class="btn btn-outline btn-sm ma-stop-button" :disabled="controlPending" title="结束本轮讨论，保留已生成内容" @click="controlRun('stop')">■ 打断</button></div>
          <button v-else-if="active && !busy" class="btn btn-ghost btn-sm" aria-label="刷新消息" @click="reloadMessages">刷新</button>
        </div>
        <div ref="messagesViewport" class="multi-agent-messages" role="log" aria-label="讨论消息，长消息可在框内滚动" @scroll="trackScroll">
          <div v-if="!messages.length" class="ma-empty"><span class="ma-empty-mark" aria-hidden="true">◈</span><span class="ma-section-eyebrow">LET IDEAS MEET</span><h3>一个问题，多种可能</h3><p>邀请不同 Agent，补充、质疑，再一起找到答案。</p><small>{{ active ? '在下方输入想讨论的话题' : '先选择或创建一个房间' }}</small></div>
          <div v-else class="ma-message-list">
          <article v-for="item in messages" :key="item.id" v-memo="[item, item.content, item.streaming, item.status, copiedMessage === item.id, item.streaming && run?.status === 'paused', active]" class="multi-agent-message" :class="{ 'is-human': item.speaker_type === 'human', 'is-streaming': item.streaming }">
            <div class="multi-agent-avatar" :class="{ 'is-user': item.speaker_type === 'human' }" aria-hidden="true">{{ avatarText(item) }}</div>
            <div class="ma-message-body"><div class="ma-message-meta"><b>{{ item.speaker_name }}</b><span v-if="item.speaker_type === 'agent'" class="ma-model-label">{{ agentForMessage(item)?.model_name || active?.model_name || 'Agent' }}</span><span v-if="item.streaming" class="ma-message-state">{{ run?.status === 'paused' ? '已暂停' : '实时输出' }}</span><span v-else-if="item.status === 'interrupted'" class="ma-message-state">已打断</span><span v-else-if="item.status === 'failed'" class="ma-message-state">调用失败</span><span v-if="item.round_index" class="ma-round-label">第 {{ item.round_index }} 轮</span></div>
              <div :ref="el => rememberBubble(el, item.id)" class="multi-agent-bubble" :class="item.speaker_type === 'human' ? 'multi-agent-human' : item.speaker_type === 'system' ? 'multi-agent-system' : 'multi-agent-agent'" tabindex="0" :aria-label="`${item.speaker_name}的消息，可滚动阅读`" @scroll="trackBubble($event, item.id)">{{ item.content || (item.status === 'interrupted' ? '已停止本次发言' : item.streaming ? '等待模型响应…' : '') }}<span v-if="item.streaming && run?.status !== 'paused'" class="multi-agent-cursor" aria-hidden="true"></span></div>
              <div class="ma-message-footer"><span><time :datetime="item.created_at">{{ messageTime(item) }}</time><span class="ma-footer-divider">·</span>{{ item.content?.length || 0 }} 字符<span v-if="(item.content?.length || 0) > 500" class="ma-scroll-hint"> · 框内滚动阅读</span></span><button type="button" class="ma-copy-button" :disabled="!item.content" :aria-label="`复制${item.speaker_name}的消息`" @click="copyMessage(item)">{{ copiedMessage === item.id ? '已复制 ✓' : '复制' }}</button></div>
            </div>
          </article>
          </div>
        </div>
        <div class="ma-scroll-dock"><button v-if="!followLatest && messages.length" class="ma-jump btn btn-sm btn-outline" @click="scrollLatest(true)">↓ 回到最新消息</button></div>
        <form class="multi-agent-composer" :class="{ 'is-collapsed': !composerExpanded }" @submit.prevent="send">
          <div class="ma-composer-heading"><button type="button" class="ma-composer-toggle" :aria-expanded="composerExpanded" aria-controls="ma-message-input-panel" @click="toggleComposer"><span>{{ composerExpanded ? '收起输入框 ↓' : text.trim() ? '继续撰写消息 ↑' : '撰写消息 ↑' }}</span><small>{{ text.length ? `${text.length} 字符，折叠后保留` : composerExpanded ? 'Enter 换行' : '展开输入框，补充你的想法' }}</small></button><span v-if="busy" class="ma-composer-note">{{ run?.status === 'paused' ? '讨论已暂停' : '正在讨论' }}</span></div>
          <div v-show="composerExpanded" id="ma-message-input-panel" class="ma-input-box"><textarea ref="composerInput" v-model="text" class="textarea textarea-bordered" rows="1" maxlength="20000" :disabled="!active" :placeholder="busy ? '可以先写下一个问题…' : '输入问题或补充你的想法…'" aria-label="发送给 Agent 的消息" @keydown.ctrl.enter.prevent="send" @keydown.meta.enter.prevent="send"></textarea><div class="ma-compose-row"><span v-if="busy" class="ma-composer-note" title="可以暂停或打断；切换房间、离开页面会结束本轮讨论。">{{ run?.status === 'paused' ? '已暂停，可继续或打断' : '离开页面将结束本轮讨论' }}</span><span v-else class="ma-input-hint">Enter 换行 <span>· Ctrl / ⌘ + Enter 发送</span></span><button class="btn btn-primary btn-sm" :disabled="!active || !text.trim() || busy">{{ busy ? '讨论进行中' : '发送消息' }}<svg v-if="!busy" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="m4 4 17 8-17 8 3-8-3-8Zm3 8h14"/></svg></button></div></div>
        </form>
      </section>
    </div>

    <dialog ref="settingsDialog" class="ma-settings-dialog" aria-labelledby="ma-settings-title" @click="event => { if (event.target === settingsDialog) settingsDialog.close() }">
      <div class="ma-settings-header"><div><h2 id="ma-settings-title" class="text-xl font-bold">房间配置</h2><p class="ma-muted text-xs mt-1">展开 Agent 编辑详细信息，保存后用于下一轮讨论</p></div><button class="btn btn-ghost btn-sm" aria-label="关闭房间配置" @click="settingsDialog.close()">✕</button></div>
      <div class="ma-settings-scroll">
        <p v-if="error" class="alert alert-warning mb-3" role="alert">{{ error }}</p>
        <p v-if="busy" class="multi-agent-explain">正在讨论，请先打断或等待结束，再保存配置。</p>
        <fieldset :disabled="busy || saving" class="ma-config-fields">
          <div class="ma-form-grid"><label>房间名称<input v-model="form.name" maxlength="100" class="input input-bordered w-full" /></label><label>讨论主题<input v-model="form.topic" maxlength="500" class="input input-bordered w-full" /></label><ModelPicker v-model="form.model_name" label="房间默认模型" :choices="models" /><label>Agent 数量<input v-model.number="form.agent_count" type="number" min="1" max="8" class="input input-bordered w-full" @change="resize" /></label><label>发言顺序<select v-model="form.turn_order" class="select select-bordered w-full"><option v-for="option in orderOptions" :key="option.value" :value="option.value">{{ option.title }}</option></select></label><label>对话流程<select v-model="form.flow_mode" class="select select-bordered w-full"><option v-for="option in flowOptions" :key="option.value" :value="option.value">{{ option.title }}</option></select></label></div>
          <p class="multi-agent-explain">{{ orderOption.description }} {{ flowOption.description }}</p>
          <details class="ma-settings-section"><summary>共享提示词与聊天频率</summary><div class="ma-detail-fields"><label>系统提示词<textarea v-model="form.system_prompt" rows="3" maxlength="20000" class="textarea textarea-bordered w-full" placeholder="参与每个 Agent 的上下文"></textarea></label><label>新一轮讨论的最短间隔（秒）<input v-model.number="form.interval_seconds" type="number" min="0" max="3600" class="input input-bordered w-full" /></label></div></details>
          <div class="ma-section-heading"><h3 class="font-semibold">参与者与独立 API</h3><span class="ma-muted text-xs">序号即固定发言顺序</span></div>
          <details v-for="(p, i) in participants" :key="p.id || i" class="ma-settings-section multi-agent-participant">
            <summary><span class="multi-agent-number">{{ i + 1 }}</span><div class="min-w-0 flex-1"><b class="block truncate">{{ p.name || `Agent ${i + 1}` }}</b><span class="ma-muted text-xs">{{ p.model_name || form.model_name }} · {{ p.use_system_api ? '系统 API' : '自定义 API' }}</span></div><span class="ma-muted text-xs">{{ p.enabled ? '已启用' : '已停用' }}</span></summary>
            <div class="ma-detail-fields"><div class="ma-form-grid"><label>Agent 名称<input v-model="p.name" maxlength="100" class="input input-bordered w-full" /></label><label>角色<select v-model="p.character_id" class="select select-bordered w-full"><option value="">自定义角色</option><option v-for="c in chars" :key="c.id" :value="c.id">{{ c.name }}</option></select></label></div><ModelPicker v-model="p.model_name" label="该 Agent 使用的模型" :choices="models" allow-inherit :default-model="form.model_name" /><div class="ma-toggle-row"><label><input v-model="p.enabled" type="checkbox" class="checkbox checkbox-sm checkbox-primary" />启用 Agent</label><label><input v-model="p.use_system_api" type="checkbox" class="checkbox checkbox-sm checkbox-primary" @change="changeApiMode(p)" />使用系统 API</label></div><template v-if="!p.use_system_api"><label>自定义 API 地址<input v-model="p.api_base" class="input input-bordered w-full" placeholder="API Base 或完整 /v1/chat/completions 地址" @input="useCustomApi(p)" /></label><label>API Key<input v-model="p.api_key" type="password" autocomplete="new-password" class="input input-bordered w-full" :placeholder="p.has_custom_api_key ? '密钥已保存，留空保持不变' : '输入自定义 API Key'" @input="useCustomApi(p)" /></label></template><small class="ma-muted">切换到系统 API 并保存，会清除该 Agent 的自定义地址和密钥。</small><label>该 Agent 的提示词<textarea v-model="p.system_prompt" rows="3" maxlength="20000" class="textarea textarea-bordered w-full" placeholder="设定身份、观点或讨论职责"></textarea></label><div class="multi-agent-connection-tools"><small>连接测试会发送一条短消息</small><button type="button" class="btn btn-outline btn-sm" :disabled="connectionState(p, i)?.loading" @click="testConnection(p, i)">{{ connectionState(p, i)?.loading ? '测试中…' : '测试连接' }}</button></div><div v-if="connectionState(p, i)" class="multi-agent-connection-state" :class="{ 'is-error': connectionState(p, i).ok === false }" role="status">{{ connectionState(p, i).message }}</div></div>
          </details>
        </fieldset>
      </div>
      <div class="ma-settings-footer"><button class="btn btn-ghost text-error" :disabled="busy || saving" @click="removeRoom">删除房间</button><div class="flex gap-2"><button class="btn btn-ghost" @click="settingsDialog.close()">取消</button><button class="btn btn-primary" :disabled="busy || saving" @click="save">{{ saving ? '保存中…' : '保存配置' }}</button></div></div>
    </dialog>
  </div>
</template>

<style scoped>
.multi-agent-page { --ma-border: var(--ui-border); --ma-panel-height: clamp(640px, calc(100dvh - 135px), 1200px); color: var(--ui-text); }
.site-shell .multi-agent-page .multi-agent-hero { background: var(--ui-surface); border: 1px solid var(--ui-border); box-shadow: none; padding: .65rem .9rem; margin-bottom: .6rem; }
.multi-agent-hero h1 { font-size: 1.5rem; line-height: 1.4; margin-top: .2rem; }
.multi-agent-hero > div:first-child > p:first-child { font-size: .6rem; }
.multi-agent-hero > div:first-child > p:last-child { display: none; }
.site-shell .multi-agent-page.page-container { padding-top: 1.25rem; padding-bottom: 1.5rem; }
.multi-agent-page :is(.multi-agent-chat, .multi-agent-side):hover { transform: none; }
.ma-mobile-room-toggle { display: none; }
.ma-muted { color: var(--ui-muted); }
.multi-agent-hero { display: flex; align-items: center; justify-content: space-between; gap: 1rem; }
.ma-page-actions { display: flex; flex-wrap: wrap; gap: .55rem; flex-shrink: 0; }
.ma-page-actions .btn-outline { color: var(--ui-text); border-color: var(--ma-border); background: var(--ui-control); }
.ma-workspace { display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: 1rem; }
.ma-workspace.is-focused { grid-template-columns: minmax(0, 1fr); }
.ma-workspace.is-focused .multi-agent-side { display: none; }
.multi-agent-side, .multi-agent-chat { border: 1px solid var(--ma-border); height: var(--ma-panel-height); min-height: 0; background: var(--ui-surface); color: var(--ui-text); }
.multi-agent-side { display: flex; flex-direction: column; padding: .75rem; overflow: hidden; }
.ma-side-heading { display: flex; align-items: center; justify-content: space-between; padding: .6rem .4rem .9rem; }
.ma-section-eyebrow { color: var(--ui-muted); font-size: .65rem; letter-spacing: .08em; margin-bottom: .25rem; }
.ma-count { color: var(--ui-primary); font-size: .75rem; padding: .2rem .5rem; border: 1px solid var(--ma-border); border-radius: .45rem; font-variant-numeric: tabular-nums; }
.ma-room-search { display: flex; align-items: center; gap: .5rem; padding: .55rem .65rem; border: 1px solid var(--ma-border); border-radius: var(--ui-radius-sm, .65rem); background: var(--ui-control); margin-bottom: .8rem; }
.ma-room-search:focus-within { border-color: var(--ui-primary); }
.ma-room-search svg { width: 16px; height: 16px; color: var(--ui-muted); flex-shrink: 0; }
.ma-room-search input { width: 100%; min-width: 0; color: var(--ui-text); background: transparent; border: 0; outline: 0; font-size: .75rem; }
.ma-room-search input::placeholder { color: var(--ui-muted); }
.ma-room-list { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; display: flex; flex-direction: column; gap: .45rem; }
.multi-agent-room { display: flex; align-items: flex-start; gap: .6rem; width: 100%; text-align: left; padding: .85rem .65rem; border: 1px solid transparent; border-radius: var(--ui-radius-sm, .65rem); color: var(--ui-text); transition: background .2s ease, border-color .2s ease; }
.multi-agent-room:hover { color: var(--ui-text); background: var(--ui-control); }
.multi-agent-room-active { background: var(--ui-control); border-color: var(--ma-border); box-shadow: inset 3px 0 var(--ui-primary); }
.ma-room-icon { display: grid; place-items: center; width: 26px; height: 28px; border: 1px solid var(--ma-border); border-radius: .5rem; color: var(--ui-muted); flex-shrink: 0; }
.multi-agent-room-active .ma-room-icon { color: var(--ui-primary); border-color: var(--ui-primary); }
.ma-room-copy { display: grid; gap: .35rem; flex: 1; min-width: 0; font-size: .85rem; }
.ma-room-meta { display: flex; align-items: center; gap: .35rem; color: var(--ui-muted); font-size: .64rem; }
.ma-room-selected { width: 5px; height: 5px; flex-shrink: 0; border-radius: 50%; background: var(--ui-primary); margin-top: .55rem; }
.ma-side-note { display: flex; align-items: flex-start; gap: .55rem; padding: 1rem .4rem .3rem; margin-top: .75rem; border-top: 1px solid var(--ma-border); font-size: .72rem; color: var(--ui-text); line-height: 1.8; }
.ma-side-note .ma-status-dot { margin-top: .45rem; flex-shrink: 0; }
.ma-side-note small { color: var(--ui-muted); font-size: .65rem; }
.multi-agent-chat { display: flex; flex-direction: column; overflow: hidden; position: relative; }
.site-shell .multi-agent-page .multi-agent-chat { backdrop-filter: none; background: var(--ui-surface); }
.multi-agent-chat-header { flex: 0 0 auto; padding: .8rem 1.35rem .6rem; border-bottom: 1px solid var(--ma-border); }
.ma-heading-row { display: flex; align-items: center; gap: .75rem; }
.ma-chat-emblem { display: grid; place-items: center; width: 42px; height: 42px; flex-shrink: 0; border-radius: var(--ui-radius-sm, .8rem); border: 1px solid var(--ma-border); background: var(--ui-control); color: var(--ui-primary); font-size: 1.5rem; }
.ma-room-title { display: flex; flex-wrap: wrap; align-items: center; gap: .55rem; }
.ma-room-title h2 { font-size: 1.1rem; font-weight: 700; overflow-wrap: anywhere; line-height: 1.4; max-height: 3.1em; overflow: hidden; }
.ma-flow-label { color: var(--ui-primary); background: var(--ui-control); border: 1px solid var(--ma-border); border-radius: .35rem; padding: .15rem .4rem; font-size: .62rem; white-space: nowrap; }
.ma-topic { color: var(--ui-muted); font-size: .77rem; margin-top: .35rem; line-height: 1.5; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.ma-config-button { flex-shrink: 0; }
.ma-config-button svg { width: 17px; height: 17px; }
.ma-roster { margin-top: .8rem; }
.ma-roster summary { display: flex; align-items: center; gap: .6rem; font-size: .75rem; cursor: pointer; }
.ma-roster summary::before { content: '›'; color: var(--ui-primary); font-size: 1.15rem; }
.ma-roster[open] summary::before { transform: rotate(90deg); }
.ma-roster-heading { flex-shrink: 0; font-weight: 600; }
.ma-roster-toggle { margin-left: auto; color: var(--ui-muted); font-size: .68rem; flex-shrink: 0; }
.ma-roster-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr)); gap: .5rem; padding: .7rem 0 0; max-height: 108px; overflow-y: auto; }
.ma-agent-chip { display: flex; align-items: center; gap: .5rem; padding: .55rem .65rem; border: 1px solid var(--ma-border); background: var(--ui-control); border-radius: .6rem; font-size: .75rem; }
.ma-agent-chip.is-current { border-color: var(--ui-primary); }
.ma-agent-chip b { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ma-agent-chip small { display: block; color: var(--ui-muted); font-size: .62rem; overflow-wrap: anywhere; }
.ma-agent-index { font-size: .65rem; color: var(--ui-primary); font-variant-numeric: tabular-nums; }
.ma-chip-status { margin-left: auto; color: var(--ui-primary); font-size: .6rem; flex-shrink: 0; }
.ma-agent-chip.is-disabled { opacity: .6; }
.ma-run-toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .5rem; padding: .4rem 1.35rem; border-bottom: 1px solid var(--ma-border); background: var(--ui-control); flex-shrink: 0; min-height: 44px; }
.ma-status-copy { display: flex; align-items: center; flex-wrap: wrap; gap: .4rem 1rem; min-width: 0; flex: 1; }
.ma-progress-meta { font-size: .66rem; color: var(--ui-muted); font-variant-numeric: tabular-nums; }
.ma-run-state, .ma-run-actions { display: flex; align-items: center; gap: .55rem; font-size: .8rem; }
.ma-run-state { min-width: 0; overflow-wrap: anywhere; }
.ma-run-state > :first-child { flex-shrink: 0; }
.ma-run-actions { flex-shrink: 0; }
.ma-status-dot { width: .45rem; height: .45rem; border-radius: 50%; background: var(--ui-primary); }
.ma-status-dot.is-paused { background: var(--ui-muted); }
.multi-agent-messages { flex: 1 1 0; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 1.65rem 1.5rem .75rem; scrollbar-gutter: stable; }
.ma-message-list { max-width: 960px; width: 100%; margin-inline: auto; }
.ma-empty { height: 100%; display: flex; flex-direction: column; justify-content: center; align-items: center; text-align: center; color: var(--ui-muted); }
.ma-empty-mark { display: grid; place-items: center; border: 1px solid var(--ma-border); border-radius: 1.25rem; width: 64px; height: 64px; background: var(--ui-control); color: var(--ui-primary); font-size: 2rem; margin-bottom: 1rem; }
.ma-empty h3 { font-size: 1.35rem; font-weight: 600; color: var(--ui-text); margin: .4rem 0; }
.ma-empty p { font-size: .8rem; line-height: 1.8; }
.ma-empty small { font-size: .7rem; margin-top: .65rem; }
.multi-agent-message { display: flex; align-items: flex-start; gap: .75rem; margin-bottom: 1.4rem; }
.multi-agent-message:not(.is-streaming) { content-visibility: auto; contain-intrinsic-size: auto 180px; }
.multi-agent-bubble { overflow-anchor: none; }
.multi-agent-message.is-human { flex-direction: row-reverse; }
.multi-agent-avatar { width: 2.25rem; height: 2.25rem; flex: 0 0 auto; display: grid; place-items: center; border-radius: .75rem; background: var(--ui-control); color: var(--ui-primary); border: 1px solid var(--ma-border); font-size: .9rem; font-weight: 600; }
.multi-agent-avatar.is-user { color: var(--ui-on-primary); background: var(--ui-primary); border-color: transparent; }
.ma-message-body { min-width: 0; max-width: calc(100% - 3rem); flex: 1; }
.is-human .ma-message-body { flex: 0 1 auto; max-width: 78%; }
.ma-message-meta { display: flex; flex-wrap: wrap; align-items: center; gap: .3rem .5rem; margin: 0 0 .5rem .15rem; color: var(--ui-muted); font-size: .72rem; min-height: 20px; }
.ma-message-meta b { color: var(--ui-text); font-weight: 600; }
.ma-model-label { font-size: .65rem; overflow-wrap: anywhere; }
.ma-message-state { padding: .05rem .35rem; border: 1px solid var(--ma-border); border-radius: .3rem; color: var(--ui-primary); font-size: .62rem; background: var(--ui-control); }
.ma-round-label { margin-left: auto; font-size: .63rem; white-space: nowrap; }
.is-human .ma-message-meta { justify-content: flex-end; }
.multi-agent-bubble { max-height: min(360px, 44dvh); overflow-y: auto; overscroll-behavior: contain; white-space: pre-wrap; overflow-wrap: anywhere; padding: 1rem 1.15rem; line-height: 1.85; border-radius: var(--ui-radius-sm, .85rem); border: 1px solid var(--ma-border); font-size: .9rem; tab-size: 4; }
.multi-agent-bubble::-webkit-scrollbar, .ma-room-list::-webkit-scrollbar, .multi-agent-messages::-webkit-scrollbar { width: 6px; height: 6px; }
.multi-agent-bubble::-webkit-scrollbar-track, .ma-room-list::-webkit-scrollbar-track, .multi-agent-messages::-webkit-scrollbar-track { background: transparent; }
.multi-agent-bubble::-webkit-scrollbar-thumb, .ma-room-list::-webkit-scrollbar-thumb, .multi-agent-messages::-webkit-scrollbar-thumb { border: 0; background: color-mix(in srgb, var(--ui-muted) 45%, transparent); }
.multi-agent-bubble:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
.multi-agent-human { color: var(--ui-on-primary); background: var(--ui-primary); }
.ma-message-footer { display: flex; align-items: center; justify-content: space-between; gap: .6rem; padding: .4rem .2rem 0; color: var(--ui-muted); font-size: .62rem; }
.ma-footer-divider { margin-inline: .35rem; }
.ma-copy-button { display: inline-flex; align-items: center; justify-content: center; padding: .15rem .4rem; min-height: 26px; color: var(--ui-muted); border-radius: .35rem; cursor: pointer; white-space: nowrap; flex-shrink: 0; }
.ma-copy-button:hover { color: var(--ui-text); background: var(--ui-control); }
.ma-copy-button:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
.ma-copy-button:disabled { cursor: default; }
.multi-agent-cursor { display: inline-block; width: 2px; height: 1.1em; margin-left: 3px; vertical-align: text-bottom; background: currentColor; animation: ma-blink 1s steps(2, start) infinite; }
.ma-scroll-dock { position: relative; height: 0; flex: 0 0 auto; z-index: 2; }
.ma-jump { position: absolute; bottom: 12px; left: 50%; transform: translateX(-50%); background: var(--ui-control); color: var(--ui-text); border-color: var(--ma-border); box-shadow: var(--ui-shadow); white-space: nowrap; }
.ma-jump:hover { transform: translateX(-50%); }
.multi-agent-composer { padding: .5rem 1.35rem; border-top: 1px solid var(--ma-border); flex: 0 0 auto; background: var(--ui-surface); }
.ma-composer-heading { display: flex; align-items: center; justify-content: space-between; gap: .6rem; min-height: 30px; }
.ma-composer-toggle { display: flex; flex-wrap: wrap; align-items: center; gap: .25rem .8rem; min-height: 30px; text-align: left; color: var(--ui-primary); font-size: .76rem; }
.ma-composer-toggle small { color: var(--ui-muted); font-size: .65rem; }
.ma-composer-toggle:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; border-radius: .3rem; }
.multi-agent-composer:not(.is-collapsed) .ma-composer-heading { margin-bottom: .4rem; }
.ma-input-box { max-width: 960px; margin-inline: auto; border: 1px solid var(--ma-border); border-radius: var(--ui-radius-sm, .85rem); background: var(--ui-control); overflow: hidden; }
.ma-input-box:focus-within { border-color: var(--ui-primary); box-shadow: 0 0 0 2px color-mix(in srgb, var(--ui-primary) 12%, transparent); }
.multi-agent-page .ma-input-box textarea { display: block; width: 100%; min-width: 0; min-height: 42px; height: 42px; max-height: 42px; resize: none; overflow-y: auto; padding: .55rem .8rem .25rem; border: 0; border-radius: 0; background: transparent; outline: none; box-shadow: none; font-size: .83rem; line-height: 1.7; color: var(--ui-text); }
.ma-input-box textarea::placeholder { color: var(--ui-muted); opacity: 1; }
.ma-compose-row { display: flex; align-items: center; justify-content: space-between; gap: .65rem; padding: .15rem .5rem .35rem .8rem; }
.ma-input-hint { font-size: .63rem; color: var(--ui-muted); }
.ma-compose-row > button { min-width: 6.5rem; flex-shrink: 0; }
.ma-compose-row svg { width: 15px; height: 15px; }
.ma-composer-note { min-width: 0; font-size: .63rem; line-height: 1.5; color: var(--ui-muted); }
.ma-settings-dialog { margin: auto; padding: 0; width: min(720px, calc(100vw - 24px)); height: min(820px, 90dvh); max-height: 90dvh; background: var(--ui-surface); color: var(--ui-text); border: 1px solid var(--ma-border); border-radius: var(--ui-radius); box-shadow: var(--ui-shadow); }
.ma-settings-dialog[open] { display: flex; flex-direction: column; }
.ma-settings-dialog::backdrop { background: rgba(0, 0, 0, .48); backdrop-filter: blur(4px); }
.multi-agent-page :is(.ma-run-toolbar, .ma-heading-row, .ma-settings-dialog) .btn:not(.btn-primary):not(.text-error) { color: var(--ui-text); border-color: var(--ma-border); background: var(--ui-control); }
.multi-agent-page :is(.ma-run-toolbar, .ma-heading-row, .ma-settings-dialog) .btn:not(.btn-primary):hover { background: var(--ui-control); }
.ma-settings-header, .ma-settings-footer { display: flex; align-items: center; justify-content: space-between; gap: .75rem; padding: 1rem 1.25rem; flex-shrink: 0; }
.ma-settings-header { border-bottom: 1px solid var(--ma-border); }
.ma-settings-footer { border-top: 1px solid var(--ma-border); }
.ma-settings-scroll { min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 1.25rem; }
.ma-config-fields, .ma-detail-fields { display: grid; gap: .9rem; min-width: 0; }
.ma-form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: .85rem; }
.ma-config-fields label { display: grid; gap: .4rem; font-size: .8rem; }
.ma-config-fields :is(input, textarea, select) { background: var(--ui-control); color: var(--ui-text); border-color: var(--ma-border); }
.ma-settings-section { border: 1px solid var(--ma-border); border-radius: var(--ui-radius-sm, .65rem); background: var(--ui-control); }
.ma-settings-section summary { display: flex; align-items: center; gap: .7rem; padding: .8rem; cursor: pointer; font-size: .85rem; }
.ma-settings-section summary::after { content: '+'; color: var(--ui-muted); }
.ma-settings-section[open] summary::after { content: '−'; }
.ma-settings-section[open] summary { border-bottom: 1px solid var(--ma-border); }
.ma-detail-fields { padding: 1rem; }
.ma-section-heading { display: flex; justify-content: space-between; align-items: center; gap: .7rem; margin-top: .25rem; }
.ma-toggle-row { display: flex; flex-wrap: wrap; gap: 1rem; }
.ma-toggle-row label { display: flex; align-items: center; gap: .5rem; }
.multi-agent-explain { border: 1px solid var(--ma-border); background: var(--ui-control); color: var(--ui-muted); padding: .75rem; border-radius: .65rem; font-size: .75rem; line-height: 1.7; }
.multi-agent-number { display: grid; place-items: center; width: 1.65rem; height: 1.65rem; border-radius: 50%; color: var(--ui-primary); border: 1px solid var(--ma-border); font-weight: 700; flex-shrink: 0; }
@keyframes ma-blink { 50% { opacity: 0; } }
@media (max-width: 1100px) { .ma-workspace { grid-template-columns: 210px minmax(0, 1fr); } .ma-progress-meta { display: none; } .ma-input-hint > span { display: none; } }
@media (max-width: 900px) { .multi-agent-hero { align-items: flex-start; flex-direction: column; gap: .8rem; } .ma-workspace { grid-template-columns: 1fr; gap: .8rem; } .multi-agent-side { height: auto; padding: .6rem; } .ma-side-heading, .ma-side-note { display: none; } .ma-mobile-room-toggle { display: flex; align-items: center; justify-content: space-between; gap: .5rem; width: 100%; text-align: left; color: var(--ui-muted); font-size: .7rem; min-height: 30px; } .ma-mobile-room-toggle > span:first-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .ma-mobile-room-toggle > span:last-child { flex-shrink: 0; color: var(--ui-primary); } .ma-mobile-room-toggle b { color: var(--ui-text); margin-left: .5rem; } .ma-room-search { display: none; margin-block: .55rem; padding-block: .45rem; } .ma-room-list { display: none; flex-direction: row; gap: .4rem; overflow-x: auto; } .is-mobile-open :is(.ma-room-search, .ma-room-list) { display: flex; } .multi-agent-room { width: 215px; flex-shrink: 0; padding: .65rem; } .ma-room-meta { display: none; } .ma-room-selected { display: none; } }
@media (max-width: 600px) { .multi-agent-page { --ma-panel-height: max(470px, 76dvh); } .multi-agent-chat-header, .ma-run-toolbar, .multi-agent-composer { padding: .8rem; } .ma-heading-row { gap: .55rem; } .ma-chat-emblem { width: 33px; height: 36px; font-size: 1.2rem; } .ma-room-title h2 { font-size: .95rem; } .ma-flow-label { display: none; } .ma-topic { font-size: .72rem; } .ma-roster summary { gap: .4rem; font-size: .68rem; } .ma-roster-toggle { display: none; } .ma-run-state { font-size: .72rem; } .ma-run-actions { gap: .35rem; } .ma-run-actions .btn { font-size: .7rem; padding-inline: .55rem; } .multi-agent-messages { padding: 1rem .7rem .5rem; } .multi-agent-message { gap: .5rem; } .multi-agent-avatar { width: 1.8rem; height: 1.8rem; font-size: .76rem; border-radius: .6rem; } .ma-message-body { max-width: calc(100% - 2.3rem); } .is-human .ma-message-body { max-width: 84%; } .multi-agent-bubble { max-height: 200px; padding: .75rem .85rem; font-size: .85rem; } .ma-message-meta { font-size: .68rem; } .ma-model-label { font-size: .6rem; } .ma-scroll-hint { display: none; } .ma-input-hint { font-size: .6rem; } .ma-input-box textarea { font-size: .8rem; } .ma-compose-row { padding-left: .7rem; } .ma-settings-header, .ma-settings-footer, .ma-settings-scroll { padding: .85rem; } .ma-form-grid { grid-template-columns: 1fr; } }
@media (max-width: 600px) {
  .multi-agent-page { --ma-panel-height: max(560px, calc(100dvh - 185px)); }
  .multi-agent-bubble { max-height: min(300px, 42dvh); }
  .multi-agent-composer { padding: .45rem .8rem; }
  .multi-agent-hero { gap: .6rem; margin-bottom: .85rem; }
  .multi-agent-hero > div:first-child > p:first-child { font-size: .55rem; }
  .multi-agent-hero > div:first-child > p:last-child { display: none; }
  .multi-agent-hero h1 { font-size: 1.3rem; line-height: 1.35; margin-top: .3rem; }
  .ma-page-actions .btn { height: 30px; min-height: 30px; font-size: .7rem; }
}
@media (prefers-reduced-motion: reduce) { .multi-agent-cursor { animation: none; } }
</style>
