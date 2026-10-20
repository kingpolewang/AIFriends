<script setup>
import { onMounted, onBeforeUnmount, ref, computed } from 'vue'
import { useRoute } from 'vue-router'
import api from '@/js/http/api.js'
import { useMusicStore } from '@/stores/music.js'
import { useUserStore } from '@/stores/user.js'

const music = useMusicStore()
const user = useUserStore()
const route = useRoute()
const rooms = ref([])
const name = ref('')
const loading = ref(false)
const joining = ref(false)
const error = ref('')
const notice = ref('')
const showAll = ref(false)
const savedRoom = ref(Number(localStorage.getItem('music-listening-room')) || null)
const invitation = computed(() => {
  const id = Number(route.query.listen) || savedRoom.value
  return Number.isSafeInteger(id) && id > 0 ? id : null
})
const visibleRooms = computed(() => showAll.value ? rooms.value : rooms.value.slice(0, 4))
let timer = null
let disposed = false

async function refresh() {
  if (loading.value) return
  loading.value = true
  try {
    const { data } = await api.get('/api/music/rooms/', { timeout: 8000 })
    if (!disposed) { rooms.value = data.rooms; error.value = '' }
  } catch { if (!disposed) error.value = '听歌房间加载失败，请点击刷新重试' }
  finally { loading.value = false }
}
async function join(id) {
  if (joining.value || music.listeningRoom?.id === id) return
  joining.value = true
  try { await music.joinRoom(id); savedRoom.value = null; await refresh() }
  finally { joining.value = false }
}
async function create() {
  if (joining.value || !name.value.trim()) return
  joining.value = true
  try { if (await music.createRoom(name.value.trim())) name.value = ''; await refresh() }
  finally { joining.value = false }
}
async function remove(room) {
  if (!confirm(`删除「${room.name}」？所有听众将退出房间，歌曲文件会保留。`)) return
  try {
    await api.delete(`/api/music/rooms/${room.id}/`)
    if (music.listeningRoom?.id === room.id) await music.leaveRoom(false)
    await refresh()
  } catch (err) { error.value = err?.response?.data?.result || '删除房间失败' }
}
async function invite() {
  const url = `${location.origin}/music?listen=${music.listeningRoom.id}`
  try { await navigator.clipboard.writeText(url); notice.value = '邀请链接已复制，发送给朋友即可加入' }
  catch { notice.value = `邀请链接：${url}` }
}
async function leave() { await music.leaveRoom(); savedRoom.value = null; await refresh() }
onMounted(() => { void refresh(); timer = window.setInterval(() => { if (!document.hidden) void refresh() }, 15000) })
onBeforeUnmount(() => { disposed = true; window.clearInterval(timer) })
</script>

<template>
  <section class="listening-workspace" aria-label="一起在线听歌">
    <div class="listening-heading">
      <div class="listening-title"><span class="listening-emblem" aria-hidden="true">♫</span><div><h2>一起听</h2><p>同一首歌，同一个时刻。把喜欢的歌点给彼此。</p></div></div>
      <button class="btn btn-ghost btn-sm" :disabled="loading" @click="refresh">{{ loading ? '刷新中…' : '刷新房间' }}</button>
    </div>
    <div v-if="error || music.roomError" class="listening-notice listening-notice--error" role="alert">{{ error || music.roomError }}</div>
    <div v-if="notice" class="listening-notice" role="status">{{ notice }}<button class="btn btn-ghost btn-xs" @click="notice = ''" aria-label="关闭提示">×</button></div>

    <div v-if="music.listeningRoom" class="listening-session">
      <div class="listening-session-top">
        <div><div class="listening-live"><span></span>{{ music.syncStatus }} · {{ music.listeningRoom.online_count }} 人在线</div><h3>{{ music.listeningRoom.name }}</h3><p>房主 {{ music.listeningRoom.owner_name }} · 所有人均可点歌、切歌和控制播放</p></div>
        <div class="listening-session-actions"><button class="btn btn-sm" @click="invite">邀请朋友</button><button class="btn btn-ghost btn-sm" @click="leave">退出一起听</button></div>
      </div>
      <div class="listening-members"><span v-for="member in music.listeningRoom.members" :key="member.id" class="listening-member">{{ member.username }}<small v-if="member.id === user.id"> · 我</small></span></div>
      <div class="listening-queue-toolbar"><strong>共同点歌队列 <small>{{ music.listeningRoom.queue.length }} 首</small></strong><label>房间模式<select :value="music.playbackMode" :disabled="music.roomBusy" @change="music.setPlaybackMode($event.target.value)"><option v-for="mode in music.PLAYBACK_MODES" :key="mode.value" :value="mode.value">{{ mode.label }}</option></select></label></div>
      <div v-if="!music.listeningRoom.queue.length" class="listening-empty">从下方音乐库点击「点歌」，让房间有第一首歌。</div>
      <div v-else class="listening-queue">
        <div v-for="(entry, position) in music.listeningRoom.queue" :key="entry.id" class="listening-entry" :class="{ 'is-current': entry.id === music.listeningRoom.current_entry_id }">
          <span class="listening-entry-number">{{ entry.id === music.listeningRoom.current_entry_id ? '♫' : String(position + 1).padStart(2, '0') }}</span>
          <img v-if="entry.song.cover" :src="music.mediaUrl(entry.song.cover)" alt="" loading="lazy" />
          <div class="listening-entry-copy"><strong>{{ entry.song.title }}</strong><span>{{ entry.song.artist }} · {{ entry.requested_by_name }} 点播</span></div>
          <button class="btn btn-sm btn-ghost" :disabled="music.roomBusy" @click="entry.id === music.listeningRoom.current_entry_id ? music.toggle() : music.selectEntry(entry.id)">{{ entry.id === music.listeningRoom.current_entry_id && music.isPlaying ? '暂停' : '播放' }}</button>
          <button v-if="entry.requested_by === user.id || music.listeningRoom.owner_id === user.id" class="btn btn-ghost btn-sm" :disabled="music.roomBusy" title="移除这首点歌" @click="music.removeEntry(entry.id)">×</button>
        </div>
      </div>
      <p class="listening-help">点歌进入共同队列；点击队列中的「播放」可立即点播。切换页面后继续同步，音量仅影响自己。</p>
    </div>

    <div v-if="invitation && !music.listeningRoom" class="listening-resume"><span>{{ route.query.listen ? '收到一起听邀请' : '上次的一起听房间' }} #{{ invitation }}</span><button class="btn btn-primary btn-sm" :disabled="joining" @click="join(invitation)">点击加入听歌</button></div>
    <div class="listening-lobby">
      <form class="listening-create" @submit.prevent="create"><label for="listening-room-name">开一个听歌房间</label><div><input id="listening-room-name" v-model="name" maxlength="100" placeholder="例如：今晚的晚风电台" :disabled="joining" /><button class="btn btn-primary btn-sm" :disabled="joining || !name.trim()">{{ joining ? '连接中…' : '创建房间' }}</button></div></form>
      <div class="listening-room-list">
        <div v-if="!rooms.length && !loading" class="listening-empty">还没有听歌房间，邀请朋友一起开启吧。</div>
        <div v-for="room in visibleRooms" :key="room.id" class="listening-room-card"><div><strong>{{ room.name }}</strong><span>{{ room.owner_name }} · {{ room.online_count }} 人在线</span></div><button class="btn btn-sm" :disabled="joining || music.listeningRoom?.id === room.id" @click="join(room.id)">{{ music.listeningRoom?.id === room.id ? '已加入' : '加入' }}</button><button v-if="room.owner_id === user.id" class="btn btn-ghost btn-sm" title="删除房间" @click="remove(room)">×</button></div>
        <button v-if="rooms.length > 4" class="btn btn-ghost btn-sm" @click="showAll = !showAll">{{ showAll ? '收起房间' : `查看全部 ${rooms.length} 个房间` }}</button>
      </div>
    </div>
  </section>
</template>
