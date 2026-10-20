<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import api from '@/js/http/api.js'
import ChatField from '@/components/character/chat_field/ChatField.vue'

const friends = ref([]), loading = ref(false), hasMore = ref(true), error = ref(''), query = ref('')
const selected = ref(null), chat = ref(null)
const removing = ref(null)
let controller, disposed = false, offset = 0
const visible = computed(() => { const text = query.value.trim().toLocaleLowerCase(); return text ? friends.value.filter(friend => `${friend.character.name} ${friend.character.profile || ''}`.toLocaleLowerCase().includes(text)) : friends.value })
async function loadMore() {
  if (loading.value || !hasMore.value) return
  loading.value = true; error.value = ''; controller = new AbortController()
  try {
    const { data } = await api.get('/api/friend/get_list/', { params: { items_count: offset }, signal: controller.signal, timeout: 15000 })
    if (disposed) return
    if (data.result !== 'success') throw new Error(data.result)
    const rows = Array.isArray(data.friends) ? data.friends : [], known = new Set(friends.value.map(item => item.id))
    friends.value.push(...rows.filter(item => !known.has(item.id))); offset += rows.length; hasMore.value = rows.length === 20
  } catch (problem) { if (!disposed && problem.code !== 'ERR_CANCELED') error.value = problem.message || '好友加载失败，请重试' }
  finally { if (!disposed) loading.value = false }
}
async function open(friend) { selected.value = friend; await nextTick(); await chat.value.showModal() }
async function remove(friend) {
  if (removing.value !== null || loading.value) return
  if (!confirm(`移除与「${friend.character.name}」的好友关系？`)) return
  removing.value = friend.id
  try { const { data } = await api.post('/api/friend/remove/', { friend_id: friend.id }); if (data.result !== 'success') throw new Error(data.result); friends.value = friends.value.filter(item => item.id !== friend.id); offset = Math.max(0, offset - 1) }
  catch (problem) { error.value = problem.message || '移除失败，请重试' }
  finally { removing.value = null }
}
onMounted(loadMore)
onBeforeUnmount(() => { disposed = true; controller?.abort() })
</script>

<template>
  <div class="page-container friend-lounge"><header class="friend-lounge-header"><div><p class="friend-eyebrow">YOUR LITTLE LOUNGE</p><h1>好友 · 聊天空间</h1><p>留一个安静的角落，给每一次认真交流。</p></div><RouterLink :to="{ name: 'homepage-index' }" class="btn btn-primary btn-sm">发现更多角色 ↗</RouterLink></header><div class="friend-lounge-bar"><label><span aria-hidden="true">⌕</span><input v-model="query" type="search" placeholder="搜索已加载好友的名字或介绍" aria-label="搜索好友" /></label><span>{{ friends.length }} 位好友</span></div><div v-if="error" class="friend-lounge-alert" role="alert">{{ error }}<button type="button" @click="loadMore">重新加载</button></div><div class="friend-lounge-grid"><article v-for="friend in visible" :key="friend.id" class="friend-lounge-card"><div class="friend-card-cover" :style="friend.character.background_image ? { backgroundImage: `url(${JSON.stringify(friend.character.background_image)})` } : {}"><button type="button" class="friend-remove" :disabled="removing !== null || loading" :aria-label="`移除好友 ${friend.character.name}`" @click="remove(friend)">×</button></div><div class="friend-card-copy"><img v-if="friend.character.photo" :src="friend.character.photo" alt="" loading="lazy" /><h2>{{ friend.character.name }}</h2><p>{{ friend.character.profile || '还没有留下介绍，去聊聊吧。' }}</p><button type="button" class="btn btn-primary btn-sm" @click="open(friend)">开始聊天 <span aria-hidden="true">↗</span></button></div></article></div><div v-if="!loading && !visible.length" class="friend-lounge-empty"><span>☁</span><h2>{{ query ? '暂时没有匹配的好友' : '从一句你好开始' }}</h2><p>{{ query ? '试试其他关键词，或继续加载更多好友。' : '在首页选择喜欢的角色，开启你们的第一段对话。' }}</p><RouterLink v-if="!query" :to="{ name: 'homepage-index' }" class="btn btn-outline btn-sm">去发现角色</RouterLink></div><div class="friend-more"><button v-if="hasMore" type="button" class="btn btn-outline btn-sm" :disabled="loading" @click="loadMore">{{ loading ? '正在加载…' : '加载更多好友' }}</button><span v-else>这里是你的全部好友</span></div><ChatField ref="chat" :friend="selected" /></div>
</template>

<style scoped>
.friend-lounge { color: var(--ui-text); }
.friend-lounge-header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 1.5rem; padding: 1.6rem 2rem; background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); }
.friend-eyebrow { color: var(--ui-primary); font-size: .62rem; letter-spacing: .15em; } .friend-lounge-header h1 { font-size: clamp(1.6rem,3vw,2.1rem); font-weight: 700; margin: .55rem 0; } .friend-lounge-header div > p:last-child { color: var(--ui-muted); font-size: .8rem; }
.friend-lounge-bar { display: flex; align-items: center; justify-content: space-between; gap: 1rem; margin: 1.5rem 0; } .friend-lounge-bar label { display: flex; align-items: center; gap: .7rem; padding: .7rem 1rem; width: min(440px,80%); border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .7rem); background: var(--ui-surface); } .friend-lounge-bar input { flex: 1; min-width: 0; background: transparent; color: var(--ui-text); border: 0; outline: 0; font-size: .8rem; } .friend-lounge-bar input::placeholder { color: var(--ui-muted); } .friend-lounge-bar > span { color: var(--ui-muted); font-size: .7rem; white-space: nowrap; }
.friend-lounge-grid { display: grid; grid-template-columns: repeat(auto-fill,minmax(240px,1fr)); gap: 1.4rem; }
.friend-lounge-card { background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); overflow: hidden; min-width: 0; }
.friend-card-cover { position: relative; height: 130px; background: linear-gradient(135deg,var(--ui-control),color-mix(in srgb,var(--ui-primary) 20%,var(--ui-control))); background-size: cover; background-position: center; }
.friend-remove { position: absolute; right: .6rem; top: .6rem; width: 26px; height: 26px; border-radius: 50%; background: var(--ui-surface); color: var(--ui-text); border: 1px solid var(--ui-border); }
.friend-card-copy { padding: 0 1.3rem 1.3rem; position: relative; } .friend-card-copy > img { position: relative; margin-top: -24px; width: 52px; height: 52px; border-radius: 50%; border: 3px solid var(--ui-surface); object-fit: cover; } .friend-card-copy h2 { font-weight: 650; font-size: 1.1rem; margin: .7rem 0 .5rem; overflow-wrap: anywhere; } .friend-card-copy > p { color: var(--ui-muted); font-size: .75rem; line-height: 1.9; height: 4.3rem; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; margin-bottom: 1.1rem; } .friend-card-copy > button { width: 100%; justify-content: space-between; }
.friend-lounge-alert { display: flex; justify-content: space-between; gap: 1rem; padding: 1rem; color: var(--ui-text); background: var(--ui-control); border: 1px solid var(--ui-border); border-radius: .7rem; margin-bottom: 1rem; font-size: .8rem; } .friend-lounge-alert button { color: var(--ui-primary); }
.friend-more { display: flex; justify-content: center; padding: 2rem; color: var(--ui-muted); font-size: .7rem; }
.friend-lounge-empty { text-align: center; padding: 4rem 1rem; color: var(--ui-muted); } .friend-lounge-empty > span { font-size: 3rem; color: var(--ui-primary); } .friend-lounge-empty h2 { font-size: 1.4rem; color: var(--ui-text); margin: 1rem 0; } .friend-lounge-empty p { font-size: .8rem; margin-bottom: 1rem; }
.friend-lounge button:focus-visible, .friend-lounge a:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
@media(max-width:600px) { .friend-lounge-header { padding: 1.2rem; gap: .8rem; } .friend-lounge-grid { grid-template-columns: repeat(auto-fill,minmax(210px,1fr)); gap: 1rem; } .friend-lounge-bar label { padding: .6rem; } .friend-lounge-bar input { font-size: .7rem; } }
</style>
