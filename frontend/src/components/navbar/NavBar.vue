<script setup>

import MenuIcon from "@/components/navbar/icons/MenuIcon.vue";
import HomepageIcon from "@/components/navbar/icons/HomepageIcon.vue";
import FriendIcon from "@/components/navbar/icons/FriendIcon.vue";
import CreateIcon from "@/components/navbar/icons/CreateIcon.vue";
import { useUserStore } from "@/stores/user";
import UserMenu from "@/components/navbar/UserMenu.vue";
import {ref, watch} from "vue";
import {useRoute, useRouter} from "vue-router";
import SearchIcon from "@/components/navbar/icons/SearchIcon.vue";
import BlogList from "@/views/blog/BlogList.vue";
import BlogListIcon from "@/views/blog/icon/BlogListIcon.vue";
import BlogCreateIcon from "@/views/blog/icon/BlogCreateIcon.vue";
import BlogManageIcon from "@/views/blog/icon/BlogManageIcon.vue";
import api from "@/js/http/api.js";
const user=useUserStore()
const themeOptions = [
  { id: 1, name: '简约现代', color: 'bg-slate-200' },
  { id: 2, name: '科技未来', color: 'bg-gradient-to-r from-cyan-300 to-blue-500' },
  { id: 3, name: '二次元动漫', color: 'bg-gradient-to-r from-sky-200 to-indigo-300' },
  { id: 4, name: '高级商务', color: 'bg-gradient-to-r from-slate-500 to-amber-300' },
  { id: 5, name: '自然治愈', color: 'bg-gradient-to-r from-emerald-300 to-lime-400' },
  { id: 6, name: '复古像素', color: 'bg-gradient-to-r from-indigo-500 to-fuchsia-500' },
]
async function changeTheme(style) {
  user.setThemeStyle(style)
  closeThemeMenu()
  if (user.isLogin() && user.username && user.profile) {
    try { await api.post('/api/user/profile/update/', { username: user.username, profile: user.profile, theme_style: style }) } catch { /* 本地主题仍然生效 */ }
  }
}
function closeThemeMenu() { document.activeElement?.blur?.() }

const searchQuery = ref('')
const router = useRouter()
const route = useRoute()
// 用于监听路由查询参数 q 的变化，并将变化同步到响应式变量 searchQuery 中
// 当 route.query.q 发生变化时执行回调
// route.query 是 Vue Router 中的一个响应式对象，用于获取当前 URL 的查询参数（即 URL 中 ? 后面的部分）。
watch(() => route.query.q, newQ => {
  searchQuery.value = newQ || ''
})


function handleSearch(){

  // Vue Router 的编程式导航，用于跳转到命名路由并携带查询参数
  router.push({
    name:'homepage-index',
    query:{                      // 查询参数（URL 中的 ?q= value）
      q:searchQuery.value.trim(),
    }
  })
}

</script>

<template>
  <div class="drawer lg:drawer-open">
    <input id="my-drawer-4" type="checkbox" class="drawer-toggle" />
    <div class="drawer-content">
      <nav class="navbar w-full backdrop-blur-xl sticky top-0 z-50">
        <div class="navbar-start">
          <label for="my-drawer-4" aria-label="open sidebar" class="btn btn-square btn-ghost">
            <MenuIcon />
          </label>
          <div class="px-2 font-bold text-xl tracking-wide"><span class="text-cyan-300">AI</span><span class="text-violet-300">Friends</span><span class="ml-2 text-xs opacity-50">// Space</span></div>
        </div>
        <div class="navbar-center w-4/5 max-w-180 flex justify-center">
          <form @submit.prevent="handleSearch" class="join w-4/5 flex justify-center">
            <input v-model="searchQuery" class="input join-item rounded-l-full w-4/5" placeholder="搜索你感兴趣的内容" />
            <button class="btn join-item rounded-r-full gap-0">
              <SearchIcon/>
              搜索
            </button>
          </form>
        </div>
        <div class="navbar-end">
          <div class="dropdown dropdown-end mr-2">
            <button tabindex="0" class="btn btn-ghost btn-sm gap-2" title="切换主题"><span class="text-lg">✦</span><span class="hidden md:inline">外观</span></button>
            <div tabindex="0" class="dropdown-content z-50 mt-3 w-64 rounded-2xl p-3 shadow-2xl">
              <div class="text-xs opacity-60 px-2 pb-2">选择视觉主题</div>
              <button v-for="theme in themeOptions" :key="theme.id" @click="changeTheme(theme.id)" class="w-full flex items-center gap-3 rounded-xl p-2 text-left hover:bg-white/10 transition" :class="user.themeStyle === theme.id && 'bg-cyan-300/10 ring-1 ring-cyan-300/40'">
                <span class="w-8 h-8 rounded-lg shadow-inner" :class="theme.color"></span><span class="flex-1 text-sm">{{ theme.name }}</span><span v-if="user.themeStyle === theme.id" class="text-cyan-300">✓</span>
              </button>
            </div>
          </div>
           <RouterLink v-if="user.isLogin()" :to="{name: 'create-index'}"
                       active-class="btn-active" class="btn btn-ghost text-base mr-6">
            <CreateIcon/>
            创作
           </RouterLink>
          <!--   没有登录展示     -->
          <RouterLink v-if="user.hasPulledUserInfo && !user.isLogin()" :to="{name: 'user-account-login-index'}"
                      active-class="btn-active" class="btn btn-ghost text-lg">
            登录/注册
          </RouterLink>
          <UserMenu v-else-if="user.isLogin()"/>
          <span v-else class="loading loading-spinner loading-sm mr-6" role="status" aria-label="正在加载用户资料"></span>
        </div>
      </nav>
      <slot></slot>
    </div>

    <div class="drawer-side is-drawer-close:overflow-visible">
      <label for="my-drawer-4" aria-label="close sidebar" class="drawer-overlay"></label>
      <div class="flex min-h-full flex-col items-start is-drawer-close:w-16 is-drawer-open:w-54">
        <ul class="menu w-full grow">
          <li>
            <RouterLink :to="{name:'homepage-index'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="首页">
              <HomepageIcon />
              <span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">首页</span>
            </RouterLink>
          </li>
          <li>
            <RouterLink :to="{name:'friend-index'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="好友">
              <FriendIcon />
              <span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">好友</span>
            </RouterLink>
          </li>
          <li>
            <RouterLink :to="{name:'create-index'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="创作">
              <CreateIcon />
              <span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">创作</span>
            </RouterLink>
          </li>
           <li>
            <RouterLink :to="{name:'blog-index'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="博客">
              <BlogListIcon />
              <span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">博客列表</span>
            </RouterLink>
          </li>
          <li>
            <RouterLink :to="{name:'blog-create-index'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="博客创作">
              <BlogCreateIcon />
              <span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">博客创作</span>
            </RouterLink>
          </li>
          <li>
            <RouterLink :to="{name:'blog-manage-index'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="博客管理">
              <BlogManageIcon />
              <span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">博客管理</span>
            </RouterLink>
          </li>
          <li>
            <RouterLink :to="{name:'multi-agent-chat'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="多 Agent 聊天">
              <span class="text-xl">◎</span><span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">多 Agent 聊天</span>
            </RouterLink>
          </li>
          <li>
            <RouterLink :to="{name:'music-index'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="音乐">
              <span class="text-xl">♫</span><span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">音乐空间</span>
            </RouterLink>
          </li>
          <li>
            <RouterLink :to="{name:'online-chat'}" active-class="menu-focus" class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3" data-tip="在线聊天室">
              <span class="text-xl">☵</span><span class="is-drawer-close:hidden text-base ml-2 whitespace-nowrap">在线聊天室</span>
            </RouterLink>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>



<style scoped>

</style>
