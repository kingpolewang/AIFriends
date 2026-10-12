<script setup>
import { computed, onMounted, ref } from 'vue'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useUserStore } from '@/stores/user.js'

const user = useUserStore()
const rooms = ref([])
const active = ref(null)
const messages = ref([])
const models = ref([])
const chars = ref([])
const text = ref('')
const error = ref('')
const sending = ref(false)
const streamingSpeaker = ref('')
const streamMeta = ref(null)
const form = ref({ name: '灵感圆桌', topic: '一起讨论今天的想法', system_prompt: '保持友好、具体、有建设性的多轮讨论。', model_name: 'deepseek-chat', agent_count: 2, interval_seconds: 0, flow_mode: 'round_robin', turn_order: 'configured' })
const participants = ref([])
const orderOptions = [
  { value: 'configured', title: '固定顺序', description: '普通流程：每次发送都由全部 Agent 按列表顺序回应。' },
  { value: 'round_robin', title: '循环单人', description: '普通流程：每次只让一位 Agent 发言，自动轮换到下一位。自由讨论时改为两轮轮换起始位。' },
  { value: 'random', title: '随机顺序', description: '每次发送都让全部 Agent 回应，但顺序随机。' },
]
const flowOptions = [
  { value: 'round_robin', title: '逐位回应', description: '每位 Agent 独立回答当前问题。' },
  { value: 'moderated', title: '主持串联', description: '每位 Agent 先承接上一位，再给出行动建议。' },
  { value: 'free', title: '自由讨论', description: 'Agent 自动进行两轮互相回应，形成连续讨论。' },
]
const orderOption = computed(() => orderOptions.find(item => item.value === form.value.turn_order) || orderOptions[0])
const flowOption = computed(() => flowOptions.find(item => item.value === form.value.flow_mode) || flowOptions[0])
const effectiveOrderDescription = computed(() => form.value.flow_mode === 'free' ? `自由讨论会自动进行两轮；${orderOption.value.description}` : orderOption.value.description)
const orderPreview = computed(() => {
  const list = participants.value.filter(item => item.enabled !== false).map((item, index) => item.name || `Agent ${index + 1}`)
  if (!list.length) return '先添加参与者'
  if (form.value.flow_mode === 'free') {
    if (form.value.turn_order === 'random') return `${list.length} 位 Agent · 两轮自由讨论 · 每轮随机排序`
    if (form.value.turn_order === 'round_robin') return `${list.length} 位 Agent · 两轮自由讨论 · 第二轮轮换起始位`
    return `两轮自由讨论 · ${list.join('  →  ')}`
  }
  if (form.value.turn_order === 'random') return `${list.length} 位 Agent · 每次随机排序`
  if (form.value.turn_order === 'round_robin') return `${list.length} 位 Agent · 本轮仅第 ${((messages.value.filter(item => item.speaker_type === 'human').length) % list.length) + 1} 位发言`
  return list.join('  →  ')
})
function participant(index) { return { name: `小助手 ${String.fromCharCode(65 + index)}`, character_id: '', model_name: form.value.model_name || 'deepseek-chat', api_base: '', api_key: '', use_system_api: true, system_prompt: '', enabled: true } }
function resize() { const count = Math.max(1, Math.min(8, Number(form.value.agent_count || 2))); form.value.agent_count = count; while (participants.value.length < count) participants.value.push(participant(participants.value.length)); participants.value = participants.value.slice(0, count) }
async function load() { try { const { data } = await api.get('/api/multi-agent/rooms/'); rooms.value = data.rooms || []; models.value = data.models || []; if (rooms.value.length) await choose(rooms.value[0]); else if (data.can_configure) await create() } catch (e) { error.value = e?.response?.data?.result || '多 Agent 房间加载失败' } }
async function loadChars() { if (!user.id) return; try { const { data } = await api.get('/api/create/character/get_list/', { params: { item_count: 0, user_id: user.id } }); chars.value = data.characters || [] } catch { /* optional */ } }
async function choose(room) { active.value = room; form.value = { ...form.value, ...room }; participants.value = (room.participants || []).map(item => ({ id: item.id, name: item.name, character_id: item.character_id || '', model_name: item.model_name || room.model_name, api_base: item.api_base || '', api_key: '', has_custom_api_key: item.has_custom_api_key, use_system_api: item.use_system_api !== false, system_prompt: item.system_prompt || '', order_number: item.order_number, enabled: item.enabled !== false })); resize(); try { const { data } = await api.get(`/api/multi-agent/rooms/${room.id}/messages/`); messages.value = data.messages || [] } catch { messages.value = [] } }
async function create() { if (!user.canConfigureMultiAgent) return; resize(); try { const { data } = await api.post('/api/multi-agent/rooms/', { ...form.value, participants: participants.value }); rooms.value.unshift(data.room); await choose(data.room) } catch (e) { error.value = e?.response?.data?.result || '创建房间失败' } }
async function save() { if (!active.value) return; resize(); try { const { data } = await api.patch(`/api/multi-agent/rooms/${active.value.id}/`, { ...form.value, participants: participants.value }); rooms.value = rooms.value.map(room => room.id === data.room.id ? data.room : room); await choose(data.room) } catch (e) { error.value = e?.response?.data?.result || '保存失败' } }
async function removeRoom() { if (!active.value || !confirm(`删除聊天室“${active.value.name}”？`)) return; try { await api.delete(`/api/multi-agent/rooms/${active.value.id}/`); rooms.value = rooms.value.filter(room => room.id !== active.value.id); active.value = rooms.value[0] || null; if (active.value) await choose(active.value); else messages.value = [] } catch (e) { error.value = e?.response?.data?.result || '删除失败' } }
function handleSseEvent(rawEvent) {
  const data = rawEvent.split(/\r?\n/).filter(line => line.startsWith('data:')).map(line => line.slice(5).trim()).join('\n')
  if (!data || data === '[DONE]') return
  let payload; try { payload = JSON.parse(data) } catch { return }
  if (payload.type === 'agent_start') { const id = `stream-${Date.now()}-${payload.agent_index || 0}`; messages.value.push({ id, speaker_type: 'agent', speaker_name: payload.speaker_name, content: '', streaming: true, round_index: payload.round_index, total_rounds: payload.total_rounds }); streamingSpeaker.value = payload.speaker_name || 'Agent'; streamMeta.value = { ...payload, messageId: id } }
  else if (payload.type === 'delta') { const item = messages.value.find(message => message.id === streamMeta.value?.messageId); if (item) item.content += payload.content || '' }
  else if (payload.type === 'agent_done') { const index = messages.value.findIndex(message => message.id === streamMeta.value?.messageId); if (index >= 0) { const previous = messages.value[index]; messages.value[index] = { ...payload.message, streaming: false, round_index: payload.round_index || previous.round_index, total_rounds: previous.total_rounds } } else if (payload.message) messages.value.push(payload.message); streamingSpeaker.value = ''; streamMeta.value = null }
  else if (payload.type === 'done') { for (const item of payload.messages || []) { const index = messages.value.findIndex(message => message.id === item.id); if (index >= 0) { const previous = messages.value[index]; messages.value[index] = { ...item, round_index: previous.round_index, total_rounds: previous.total_rounds } } else messages.value.push(item) } streamingSpeaker.value = ''; streamMeta.value = null }
}
async function send() {
  const value = text.value.trim(); if (!value || !active.value || sending.value) return
  sending.value = true; error.value = ''; messages.value.push({ id: `local-${Date.now()}`, speaker_type: 'human', speaker_name: user.username, content: value })
  try {
    const headers = { 'Content-Type': 'application/json', Accept: 'text/event-stream' }
    if (user.accessToken) headers.Authorization = `Bearer ${user.accessToken}`
    const response = await fetch(`${CONFIG_API.HTTP_URL.replace(/\/+$/, '')}/api/multi-agent/rooms/${active.value.id}/messages/`, { method: 'POST', credentials: 'include', headers, body: JSON.stringify({ message: value }) })
    if (!response.ok) { const payload = await response.json().catch(() => ({})); throw new Error(payload.result || '发送失败') }
    const reader = response.body?.getReader(); if (!reader) throw new Error('浏览器未提供流式读取能力')
    const decoder = new TextDecoder(); let buffer = ''; text.value = ''
    while (true) { const chunk = await reader.read(); if (chunk.done) break; buffer += decoder.decode(chunk.value, { stream: true }); const events = buffer.split(/\r?\n\r?\n/); buffer = events.pop() || ''; events.forEach(handleSseEvent) }
    buffer += decoder.decode(); if (buffer.trim()) handleSseEvent(buffer)
  } catch (e) { error.value = e?.message || '发送失败'; streamingSpeaker.value = ''; streamMeta.value = null } finally { sending.value = false }
}
onMounted(() => { void Promise.all([load(), loadChars()]) })
</script>

<template>
  <div class="page-container multi-agent-page pb-24">
    <div class="multi-agent-hero mb-6"><div><p class="text-sm text-primary font-semibold tracking-[0.24em]">COLLABORATION LAB</p><h1 class="text-4xl font-bold mt-2">多 Agent 聊天室</h1><p class="opacity-65 mt-2 max-w-2xl">实时查看每个 Agent 的发言顺序和流式输出。每位 Agent 可以使用独立模型，也可以统一使用系统 API。</p></div><button v-if="user.canConfigureMultiAgent" class="btn btn-primary" @click="create">＋ 新建房间</button></div>
    <div v-if="error" class="alert alert-warning mb-4">{{ error }}</div>
    <div class="grid grid-cols-1 xl:grid-cols-[230px_minmax(0,1fr)_380px] gap-5 min-h-[680px]">
      <aside class="glass-card multi-agent-side p-3 h-fit"><div class="flex items-center justify-between px-2 py-2 mb-1"><div class="font-bold">讨论房间</div><span class="badge badge-ghost">{{ rooms.length }}</span></div><button v-for="room in rooms" :key="room.id" class="multi-agent-room w-full text-left p-3 rounded-xl" :class="active?.id === room.id && 'multi-agent-room-active'" @click="choose(room)"><div class="font-semibold truncate">{{ room.name }}</div><div class="text-xs opacity-60 truncate mt-1">{{ room.topic || '开放讨论' }}</div><div class="flex items-center gap-2 text-[11px] opacity-55 mt-2"><span>{{ room.agent_count }} 位 Agent</span><span>·</span><span>{{ room.flow_mode === 'free' ? '自由讨论' : room.flow_mode === 'moderated' ? '主持串联' : '逐位回应' }}</span></div></button><div v-if="!rooms.length" class="p-4 text-sm opacity-60">暂无房间</div></aside>
      <section class="glass-card multi-agent-chat flex flex-col overflow-hidden"><header class="multi-agent-chat-header p-5 border-b border-base-content/10"><div class="flex items-start gap-3"><div class="flex-1 min-w-0"><h2 class="text-xl font-bold truncate">{{ active?.name || '选择一个房间' }}</h2><p class="text-sm opacity-60 mt-1 truncate">{{ active?.topic || '发送一条消息，开始讨论' }}</p></div><div v-if="active" class="flex flex-wrap justify-end gap-2"><span class="badge badge-primary badge-outline">{{ orderOption.title }}</span><span class="badge badge-secondary badge-outline">{{ flowOption.title }}</span><button v-if="active.can_configure" class="btn btn-ghost btn-sm text-error" @click="removeRoom">删除</button></div></div><div v-if="active" class="multi-agent-flow-strip mt-4"><span class="text-xs opacity-60">本轮路径</span><span class="font-medium text-sm truncate">{{ orderPreview }}</span><span v-if="sending" class="ml-auto inline-flex items-center gap-2 text-xs text-primary"><span class="loading loading-dots loading-xs"></span>{{ streamingSpeaker ? `${streamingSpeaker} 正在发言` : '正在连接 SSE' }}</span></div></header><div class="multi-agent-messages flex-1 p-5 space-y-5 overflow-y-auto"><div v-if="!messages.length" class="h-full min-h-[380px] grid place-items-center text-center opacity-50"><div><div class="text-4xl mb-3">◌</div><p>发送一条消息，开始圆桌讨论</p><p class="text-xs mt-2">流式响应会逐字显示在这里</p></div></div><div v-for="item in messages" :key="item.id" class="flex gap-3 multi-agent-message" :class="item.speaker_type === 'human' && 'flex-row-reverse'"><div class="multi-agent-avatar w-9 h-9 rounded-xl shrink-0 grid place-items-center" :class="item.speaker_type === 'human' ? 'bg-primary text-primary-content' : 'bg-secondary/20 text-secondary'">{{ item.speaker_type === 'human' ? '我' : 'AI' }}</div><div class="max-w-[84%] min-w-0"><div class="flex items-center gap-2 text-xs opacity-60 mb-1" :class="item.speaker_type === 'human' && 'justify-end'"><span>{{ item.speaker_name }}</span><span v-if="item.streaming" class="text-primary inline-flex items-center gap-1"><span class="loading loading-dots loading-xs"></span>实时</span><span v-else-if="item.round_index" class="opacity-50">第 {{ item.round_index }} 轮</span></div><div class="multi-agent-bubble rounded-2xl px-4 py-3 whitespace-pre-wrap break-words" :class="item.speaker_type === 'human' ? 'multi-agent-human rounded-tr-sm' : 'multi-agent-agent rounded-tl-sm'">{{ item.content }}<span v-if="item.streaming" class="multi-agent-cursor" aria-hidden="true"></span></div></div></div></div><form class="multi-agent-composer p-4 border-t border-base-content/10 flex gap-2" @submit.prevent="send"><input v-model="text" class="input input-bordered flex-1" :disabled="!active || sending" placeholder="输入主题、追问或补充信息…" /><button class="btn btn-primary min-w-20" :disabled="!active || !text.trim() || sending">{{ sending ? '讨论中…' : '发送' }}</button></form></section>
      <aside v-if="active && active.can_configure" class="glass-card multi-agent-config p-5 space-y-4 h-fit"><div class="flex items-center justify-between"><div><h2 class="font-bold text-lg">房间配置</h2><p class="text-xs opacity-55 mt-1">保存后立即用于下一轮对话</p></div><span class="badge badge-success badge-outline">可配置</span></div><input v-model="form.name" class="input input-bordered w-full" placeholder="房间名称" /><input v-model="form.topic" class="input input-bordered w-full" placeholder="对话主题" /><textarea v-model="form.system_prompt" class="textarea textarea-bordered w-full h-24" placeholder="系统提示词（会参与每个 Agent 的上下文）"></textarea><div class="grid grid-cols-2 gap-2"><label class="text-xs">默认模型<select v-model="form.model_name" class="select select-bordered select-sm w-full mt-1"><option v-for="model in models" :key="model" :value="model">{{ model }}</option></select></label><label class="text-xs">Agent 数量<input v-model.number="form.agent_count" @change="resize" type="number" min="1" max="8" class="input input-bordered input-sm w-full mt-1" /></label></div><label class="text-xs">发言顺序<select v-model="form.turn_order" class="select select-bordered w-full mt-1"><option v-for="option in orderOptions" :key="option.value" :value="option.value">{{ option.title }}</option></select></label><div class="multi-agent-explain rounded-xl p-3 text-xs"><div class="font-semibold">{{ orderOption.title }}</div><div class="opacity-70 mt-1 leading-5">{{ effectiveOrderDescription }}</div><div class="font-medium mt-2 truncate">{{ orderPreview }}</div></div><label class="text-xs">对话流程<select v-model="form.flow_mode" class="select select-bordered w-full mt-1"><option v-for="option in flowOptions" :key="option.value" :value="option.value">{{ option.title }}</option></select></label><div class="text-xs opacity-60 leading-5">{{ flowOption.description }}{{ form.interval_seconds ? ` 每轮间隔 ${form.interval_seconds} 秒。` : '' }}</div><label class="text-xs">频率限制（秒）<input v-model.number="form.interval_seconds" type="number" min="0" max="3600" class="input input-bordered input-sm w-full mt-1" /></label><div class="divider my-1">参与者顺序与独立 API</div><div class="text-xs opacity-65 leading-5">填写 Agent API 地址或 API Key 后，会优先使用该 Agent 的自定义配置；留空时才使用系统 API。</div><div v-for="(p, i) in participants" :key="i" class="multi-agent-participant rounded-xl border border-base-content/10 p-3 space-y-2"><div class="flex items-center gap-2"><span class="multi-agent-number">{{ i + 1 }}</span><input v-model="p.name" class="input input-bordered input-sm flex-1" :placeholder="`Agent ${i + 1}`" /><label class="cursor-pointer" title="启用该 Agent"><input v-model="p.enabled" type="checkbox" class="checkbox checkbox-sm checkbox-primary" /></label></div><div class="grid grid-cols-[1fr_110px] gap-2"><select v-model="p.character_id" class="select select-bordered select-sm"><option value="">自定义角色</option><option v-for="c in chars" :key="c.id" :value="c.id">{{ c.name }}</option></select><select v-model="p.model_name" class="select select-bordered select-sm"><option v-for="model in models" :key="model" :value="model">{{ model }}</option></select></div><input v-model="p.api_base" class="input input-bordered input-sm w-full" placeholder="Agent API 地址（可选）" /><input v-model="p.api_key" type="password" class="input input-bordered input-sm w-full" :placeholder="p.has_custom_api_key ? '已保存 API Key，留空保持不变' : 'Agent API Key（可选）'" /><label class="label cursor-pointer justify-start gap-2 py-0"><input v-model="p.use_system_api" type="checkbox" class="checkbox checkbox-sm checkbox-primary" /><span class="text-xs">没有自定义配置时使用系统 API</span></label><textarea v-model="p.system_prompt" class="textarea textarea-bordered textarea-sm w-full" rows="2" placeholder="该 Agent 的系统提示词"></textarea></div><button class="btn btn-primary w-full" @click="save">保存配置</button></aside>
      <aside v-else class="glass-card multi-agent-config p-5 h-fit"><h2 class="font-bold text-lg">讨论说明</h2><p class="text-sm opacity-65 mt-3 leading-6">房间配置由创建者和指定权限用户管理。右侧的流程标签会说明本轮发言规则，系统提示词会和最近对话一起传给每个 Agent。</p></aside>
    </div>
  </div>
</template>

<style scoped>
.multi-agent-page { --ma-border: color-mix(in srgb, currentColor 12%, transparent); }
.multi-agent-hero { display: flex; align-items: flex-end; justify-content: space-between; gap: 1rem; }
.multi-agent-side, .multi-agent-config, .multi-agent-chat { border: 1px solid var(--ma-border); }
.multi-agent-room { transition: background .2s ease, transform .2s ease, box-shadow .2s ease; }
.multi-agent-room:hover { background: color-mix(in srgb, var(--color-primary, #6366f1) 10%, transparent); transform: translateX(2px); }
.multi-agent-room-active { background: color-mix(in srgb, var(--color-primary, #6366f1) 16%, transparent); box-shadow: inset 3px 0 0 var(--color-primary, #6366f1); }
.multi-agent-chat { min-height: 680px; background: var(--ui-surface, rgba(255,255,255,.92)); color: var(--ui-text, #182230); }
.multi-agent-chat-header { background: color-mix(in srgb, var(--ui-surface, #fff) 92%, transparent); }
.multi-agent-flow-strip { display: flex; align-items: center; gap: .7rem; border: 1px solid var(--ma-border); border-radius: .75rem; padding: .55rem .75rem; background: color-mix(in srgb, currentColor 4%, transparent); }
.multi-agent-bubble { line-height: 1.65; border: 1px solid transparent; }
.multi-agent-human { box-shadow: 0 6px 18px color-mix(in srgb, var(--color-primary, #6366f1) 18%, transparent); }
.multi-agent-agent { color: var(--ui-text, #182230); background: color-mix(in srgb, var(--ui-surface, #fff) 88%, var(--ui-text, #182230) 12%); border-color: var(--ui-border, var(--ma-border)); }
.multi-agent-cursor { display: inline-block; width: 2px; height: 1.1em; margin-left: 3px; vertical-align: text-bottom; background: currentColor; animation: ma-blink 1s steps(2, start) infinite; }
.multi-agent-explain { border: 1px solid var(--ma-border); background: color-mix(in srgb, currentColor 4%, transparent); }
.multi-agent-number { display: grid; place-items: center; width: 1.45rem; height: 1.45rem; border-radius: 999px; background: color-mix(in srgb, var(--color-primary, #6366f1) 15%, transparent); color: var(--color-primary, #6366f1); font-size: .72rem; font-weight: 700; flex: 0 0 auto; }
@keyframes ma-blink { 50% { opacity: 0; } }
@media (max-width: 768px) { .multi-agent-hero { align-items: flex-start; flex-direction: column; } .multi-agent-chat { min-height: 560px; } .multi-agent-messages { max-height: 62vh; } }
</style>
