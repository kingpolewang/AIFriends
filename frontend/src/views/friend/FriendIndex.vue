<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { normalizeSearch } from '@/js/utils/search.js'
import { usePagedSearch } from '@/js/utils/paged_search.js'
import { useMusicStore } from '@/stores/music.js'
import api from '@/js/http/api.js'
import ChatField from '@/components/character/chat_field/ChatField.vue'
import ChatIcon from '@/components/character/chat_field/ChatIcon.vue'

const route=useRoute(), router=useRouter(), music=useMusicStore()
const query=computed(()=>normalizeSearch(route.query.q)), searchDraft=ref(query.value)
const routeFriendId=computed(()=>String(route.query.friend_id || ''))
const {items:friends,loading,hasMore,error,loadMore,reload,remove:removeRow}=usePagedSearch({
  url:'/api/friend/get_list/', key:'friends', sources:[query], params:()=>({q:query.value}),
})
const selected=ref(null),chat=ref(null),removing=ref(null),listHidden=ref(false)
const linkedFriendLoading = ref(false)
const displayedFriends = computed(() => {
  const rows = friends.value
  if (!query.value && selected.value && !rows.some(row => row.id === selected.value.id)) return [selected.value, ...rows]
  return rows
})
let searchTimer, closedByUser = false, disposed = false, linkedRequest
watch(()=>route.query.q,value=>{searchDraft.value=normalizeSearch(value)})
watch([friends, () => friends.value.length], () => {
  if (selected.value) {
    const fresh = friends.value.find(row => row.id === selected.value.id)
    if (fresh) selected.value = fresh
  } else if (!closedByUser && !linkedFriendLoading.value && friends.value.length) {
    selected.value = friends.value[0]
  }
})
watch(routeFriendId, async value => {
  linkedRequest?.abort()
  if (!/^\d+$/.test(value)) {
    linkedFriendLoading.value = false
    return
  }
  closedByUser = false
  const controller = new AbortController()
  linkedRequest = controller
  linkedFriendLoading.value = true
  try {
    const { data } = await api.get('/api/friend/get_list/', {
      params: { friend_id: value }, signal: controller.signal, timeout: 15000,
    })
    if (controller.signal.aborted) return
    if (data.result !== 'success' || !data.friends?.length) throw new Error('找不到此好友')
    const linked = data.friends[0]
    selected.value = friends.value.find(row => row.id === linked.id) || linked
  } catch (problem) {
    if (!controller.signal.aborted) error.value = problem.response?.data?.result || problem.message
  } finally {
    if (!controller.signal.aborted) {
      linkedFriendLoading.value = false
      if (!selected.value && !closedByUser) selected.value = friends.value[0] || null
    }
  }
}, { immediate: true })
function open(friend) {
  linkedRequest?.abort()
  linkedFriendLoading.value = false
  closedByUser = false
  selected.value = friend
}
function closeConversation() {closedByUser=true;selected.value=null;listHidden.value=false}
function search() {
  clearTimeout(searchTimer)
  const q=normalizeSearch(searchDraft.value)
  if((q===query.value && !routeFriendId.value) || disposed) return
  const values={...route.query};delete values.friend_id;if(q)values.q=q;else delete values.q
  void router.replace({name:route.name,params:route.params,query:values}).catch(()=>{})
}
function queueSearch(event) {clearTimeout(searchTimer);if(!event.isComposing)searchTimer=setTimeout(search,300)}
function beginComposition() {clearTimeout(searchTimer)}
function preview(friend) {return friend.last_message || friend.character.profile || '从一句你好开始'}
const shanghaiDate = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'numeric',day:'numeric'})
const shanghaiTime = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit'})
const shanghaiMonthDay = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric'})
function lastTime(value) {
  if(!value)return ''
  const date=new Date(value);if(Number.isNaN(date.getTime()))return ''
  return shanghaiDate.format(date)===shanghaiDate.format(new Date()) ? shanghaiTime.format(date) : shanghaiMonthDay.format(date)
}
function onMessage({friendId,preview,updatedAt}) {
  const row = displayedFriends.value.find(item => item.id === friendId)
  if (row) { row.last_message = preview; row.updated_at = updatedAt }
}
async function remove(friend) {
  if(removing.value!==null)return
  if(!confirm(`移除「${friend.character.name}」并删除与此好友的对话记录？`))return
  removing.value=friend.id
  try {
    const {data}=await api.post('/api/friend/remove/',{friend_id:friend.id})
    if(data.result!=='success')throw new Error(data.result)
    if(disposed)return
    chat.value?.forgetConversation(friend.id)
    if(selected.value?.id===friend.id)closeConversation()
    removeRow(friend.id)
  } catch(problem) {if(!disposed)error.value=problem.response?.data?.result || problem.message || '移除失败，请重试'}
  finally {if(!disposed)removing.value=null}
}
onBeforeUnmount(()=>{disposed=true;clearTimeout(searchTimer);linkedRequest?.abort()})
</script>

<template>
  <main class="page-container friend-lounge" :style="{ '--friend-player-offset': music.current ? '120px' : '0px' }">
    <section class="friend-workspace" :class="{ 'has-selection': selected, 'list-hidden': listHidden }" aria-label="好友聊天">
      <aside class="friend-sessions" aria-label="好友会话列表">
        <header class="friend-sessions-heading">
          <h1>消息</h1>
          <div class="friend-list-tools">
            <button type="button" class="friend-icon-button" :disabled="loading" title="刷新好友列表" aria-label="刷新好友列表" @click="reload">
              <ChatIcon name="refresh" />
            </button>
            <button v-if="selected" type="button" class="friend-icon-button friend-hide-list" title="隐藏会话列表" aria-label="隐藏会话列表" @click="listHidden = true">
              <ChatIcon name="back" />
            </button>
          </div>
        </header>
        <form class="friend-list-search" @submit.prevent="search">
          <input v-model="searchDraft" type="search" aria-label="搜索好友" placeholder="搜索好友"
            @input="queueSearch" @compositionstart="beginComposition" @compositionend="queueSearch" />
          <button v-if="searchDraft" type="button" aria-label="清除好友搜索" @click="searchDraft = ''; search()"><ChatIcon name="close" /></button>
        </form>
        <div v-if="error" class="friend-list-error" role="alert">
          <span>{{ error }}</span><button type="button" @click="reload">重试</button>
        </div>
        <div class="friend-session-scroll">
          <article v-for="friend in displayedFriends" :key="friend.id" class="friend-session-row" :class="{ 'is-active': selected?.id === friend.id }">
            <button type="button" class="friend-session-select" :aria-label="`与${friend.character.name}聊天`"
              :aria-current="selected?.id === friend.id ? 'true' : undefined" @click="open(friend)">
              <img v-if="friend.character.photo" :src="friend.character.photo" alt="" loading="lazy" />
              <span v-else class="friend-session-initial">{{ friend.character.name.slice(0, 1) }}</span>
              <span class="friend-session-copy">
                <span class="friend-session-title"><strong>{{ friend.character.name }}</strong><time>{{ lastTime(friend.updated_at) }}</time></span>
                <span class="friend-session-preview">{{ preview(friend) }}</span>
              </span>
            </button>
            <details class="friend-session-menu">
              <summary :aria-label="`${friend.character.name}的会话操作`"><ChatIcon name="more" /></summary>
              <div><button type="button" :disabled="removing !== null" @click="remove(friend)">移除好友</button></div>
            </details>
          </article>
          <p v-if="!loading && !displayedFriends.length" class="friend-list-empty">{{ query ? '没有找到匹配的好友' : '还没有会话' }}</p>
          <div v-if="hasMore" class="friend-list-more">
            <button type="button" :disabled="loading" @click="loadMore">{{ loading ? '加载中…' : '加载更多' }}</button>
          </div>
        </div>
        <RouterLink :to="{ name: 'homepage-index' }" class="friend-discover-link">＋ 发现好友</RouterLink>
      </aside>

      <div class="friend-conversation">
        <button v-if="listHidden" type="button" class="friend-show-list" @click="listHidden = false">显示会话列表</button>
        <ChatField ref="chat" :friend="selected" embedded @close="closeConversation" @message="onMessage" />
        <div v-if="!selected" class="friend-workspace-empty">
          {{ loading || linkedFriendLoading ? '正在加载会话…' : '选择一位好友开始聊天' }}
        </div>
      </div>
    </section>
  </main>
</template>

<style scoped>
.friend-lounge { width: min(100%, 1360px); padding: .65rem clamp(.5rem, 2vw, 1.3rem) calc(.65rem + var(--friend-player-offset)) !important; color: var(--ui-text); }
.friend-workspace {
  display: grid; grid-template-columns: clamp(224px, 24vw, 286px) minmax(0, 1fr);
  height: calc(100dvh - 86px - var(--friend-player-offset)); min-height: 360px; overflow: hidden;
  background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius);
}
.friend-workspace.list-hidden { grid-template-columns: minmax(0, 1fr); }
.list-hidden .friend-sessions { display: none; }
.friend-sessions { display: flex; flex-direction: column; min-width: 0; min-height: 0; border-right: 1px solid var(--ui-border); }
.friend-sessions-heading { display: flex; align-items: center; justify-content: space-between; min-height: 55px; padding: .45rem .75rem; }
.friend-sessions-heading h1 { font-weight: 650; font-size: .96rem; }
.friend-list-tools { display: flex; gap: .2rem; }
.friend-icon-button, .friend-session-menu summary { display: grid; place-items: center; width: 30px; height: 30px; border-radius: .5rem; color: var(--ui-muted); }
.friend-icon-button:hover, .friend-session-menu summary:hover { color: var(--ui-text); background: var(--ui-control); }
.friend-list-search { display: flex; align-items: center; margin: 0 .65rem .6rem; padding: .4rem .55rem; border-radius: .65rem; background: var(--ui-control); }
.friend-list-search input { flex: 1; width: 100%; min-width: 0; border: 0; outline: none; color: var(--ui-text); background: transparent; font-size: .8rem; }
.friend-list-search input::placeholder { color: var(--ui-muted); }
.friend-list-search input::-webkit-search-cancel-button { display: none; }
.friend-list-search:focus-within { outline: 1px solid var(--ui-primary); }
.friend-list-search button { flex: none; color: var(--ui-muted); }
.friend-session-scroll { flex: 1; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 .4rem .5rem; scrollbar-width: thin; }
.friend-session-row { position: relative; margin-bottom: .15rem; border-radius: .7rem; }
.friend-session-row:hover { background: var(--ui-control); }
.friend-session-row.is-active { background: color-mix(in srgb, var(--ui-primary) 11%, var(--ui-surface)); }
.friend-session-select { display: flex; align-items: center; gap: .5rem; width: 100%; text-align: left; padding: .58rem .5rem; border-radius: .7rem; }
.friend-session-select img, .friend-session-initial { width: 37px; height: 37px; flex: 0 0 auto; object-fit: cover; border-radius: 50%; }
.friend-session-initial { display: grid; place-items: center; color: var(--ui-primary); background: var(--ui-control); }
.friend-session-copy { min-width: 0; flex: 1; }
.friend-session-title { display: flex; align-items: center; justify-content: space-between; gap: .25rem; }
.friend-session-title strong, .friend-session-preview { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.friend-session-title strong { font-size: .8rem; font-weight: 650; }
.friend-session-title time { flex: none; font-size: .65rem; color: var(--ui-muted); }
.friend-session-preview { display: block; padding-right: 1.45rem; color: var(--ui-muted); font-size: .72rem; }
.friend-session-menu { position: absolute; right: .4rem; bottom: .22rem; }
.friend-session-menu summary { width: 22px; height: 24px; list-style: none; cursor: pointer; }
.friend-session-menu summary::-webkit-details-marker { display: none; }
.friend-session-menu[open] { z-index: 2; }
.friend-session-menu > div { position: absolute; right: 0; top: 100%; width: max-content; padding: .25rem; background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: .5rem; box-shadow: var(--ui-shadow); }
.friend-session-menu button { padding: .4rem .55rem; font-size: .75rem; }
.friend-session-menu button:hover { background: var(--ui-control); }
.friend-list-empty, .friend-list-more, .friend-list-error { padding: .75rem; color: var(--ui-muted); font-size: .76rem; text-align: center; }
.friend-list-error button { margin-left: .4rem; }
.friend-discover-link, .friend-list-more button, .friend-list-error button { color: var(--ui-primary); }
.friend-discover-link { padding: .65rem .75rem; border-top: 1px solid var(--ui-border); font-size: .8rem; }
.friend-conversation { position: relative; display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }
.friend-workspace-empty { position: absolute; inset: 0; display: grid; place-items: center; padding: .5rem; text-align: center; color: var(--ui-muted); font-size: .85rem; }
.friend-show-list { align-self: flex-start; z-index: 1; padding: .45rem .75rem; color: var(--ui-primary); font-size: .75rem; }
.friend-lounge :is(button, a, summary):focus-visible { outline: 2px solid var(--ui-primary); outline-offset: -2px; }
@media (max-width: 720px) {
  .friend-workspace, .friend-workspace.list-hidden { grid-template-columns: minmax(0, 1fr); min-height: 320px; }
  .friend-workspace.has-selection .friend-sessions { display: none; }
  .friend-workspace:not(.has-selection) .friend-sessions { display: flex; }
  .friend-workspace:not(.has-selection) .friend-conversation { display: none; }
  .friend-hide-list, .friend-show-list { display: none; }
}
</style>
