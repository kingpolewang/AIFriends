<script setup>

import HomepageIcon from "@/components/navbar/icons/HomepageIcon.vue";
import FriendIcon from "@/components/navbar/icons/FriendIcon.vue";
import CreateIcon from "@/components/navbar/icons/CreateIcon.vue";
import { useUserStore } from "@/stores/user";
import UserMenu from "@/components/navbar/UserMenu.vue";
import SearchBar from "@/components/navbar/SearchBar.vue";
import BlogListIcon from "@/views/blog/icon/BlogListIcon.vue";
import BlogCreateIcon from "@/views/blog/icon/BlogCreateIcon.vue";
import BlogManageIcon from "@/views/blog/icon/BlogManageIcon.vue";
import api from "@/js/http/api.js";
import { computed, ref, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { useRoute } from 'vue-router'
const user = useUserStore(), route = useRoute()
const sidebarOpen = ref(false), isDesktop = ref(false)
const toggleButton = ref(null), navbar = ref(null), sidebar = ref(null), navHeight = ref(76)
const mobileDrawer = computed(() => sidebarOpen.value && !isDesktop.value)
let desktop, headerObserver
const navigationGroups = [
  { id: 'workspace', label: '工作台', items: [
    { route: 'homepage-index', label: '首页', icon: HomepageIcon },
    { route: 'friend-index', label: '好友', icon: FriendIcon, related: ['friend-voice-call'] },
    { route: 'create-index', label: '创作', icon: CreateIcon, related: ['update-character'] },
  ] },
  { id: 'blog', label: '博客', items: [
    { route: 'blog-index', label: '博客列表', icon: BlogListIcon, related: ['blog-detail'] },
    { route: 'blog-create-index', label: '博客创作', icon: BlogCreateIcon },
    { route: 'blog-manage-index', label: '博客管理', icon: BlogManageIcon },
  ] },
  { id: 'community', label: '互动', items: [
    { route: 'multi-agent-chat', label: '多 Agent 聊天', path: 'M8 4h8l4 4v8l-4 4H8l-4-4V8l4-4Z M9 11h.01 M15 11h.01 M9 15h6' },
    { route: 'online-chat', label: '在线聊天室', path: 'M7 18H5l-2 3V7a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H7Z M8 10h8 M8 14h5' },
    { route: 'music-index', label: '音乐空间', related: ['song-share'], path: 'M9 17V6l11-2v11 M9 17a3 2 0 1 1-6 0 3 2 0 0 1 6 0Z M20 15a3 2 0 1 1-6 0 3 2 0 0 1 6 0Z' },
    { route: 'cinema-index', label: '同步影院', path: 'M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Z M10 9l5 3-5 3Z' },
    { route: 'vocabulary-index', label: '词汇游乐场', path: 'M3 6c4-1.5 6.5-.5 9 1.5 2.5-2 5-3 9-1.5v12c-4-1.5-6.5-.5-9 1.5-2.5-2-5-3-9-1.5V6Z M12 7.5v12' },
  ] },
]

function currentLocation(item) {
  if (route.name === item.route) return 'page'
  return item.related?.includes(route.name) ? 'location' : undefined
}

function setSidebar(value) {
  if (value === sidebarOpen.value) return
  sidebarOpen.value = value
  if (isDesktop.value) {
    try { localStorage.setItem('site-sidebar-open', String(value)) } catch { /* private browsing */ }
  }
  void nextTick(() => {
    if (sidebarOpen.value !== value) return
    if (!value) {
      toggleButton.value?.focus?.()
    } else if (mobileDrawer.value) {
      // Prefer the current page, even when it is far down a short mobile drawer.
      const target = sidebar.value?.querySelector?.('[aria-current]') || sidebar.value?.querySelector?.('a[href]')
      target?.focus?.()
    }
  })
}
function restoreSidebar() {
  isDesktop.value = Boolean(desktop?.matches)
  let saved = true
  try { saved = localStorage.getItem('site-sidebar-open') !== 'false' } catch { /* private browsing */ }
  const open = isDesktop.value && saved
  if (!open && sidebarOpen.value && sidebar.value?.contains?.(document.activeElement)) {
    void nextTick(() => toggleButton.value?.focus?.())
  }
  sidebarOpen.value = open
}
function sidebarKey(event) {
  if (!sidebarOpen.value || event.defaultPrevented) return
  if (event.key === 'Escape' && (mobileDrawer.value || toggleButton.value === event.target || sidebar.value?.contains?.(event.target))) {
    event.preventDefault?.()
    setSidebar(false)
    return
  }
  if (event.key !== 'Tab' || !mobileDrawer.value) return
  const links = sidebar.value?.querySelectorAll?.('a[href]')
  const first = toggleButton.value, last = links?.[links.length - 1]
  if (!first || !last) return
  const active = document.activeElement
  if ((event.shiftKey && active === first) || (!event.shiftKey && active === last)) {
    event.preventDefault()
    const target = event.shiftKey ? last : first
    target.focus()
  }
}
function onSidebarLink(event) {
  if (isDesktop.value || event.button > 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
  setSidebar(false)
}
watch(() => route.fullPath, () => { if (mobileDrawer.value) setSidebar(false) })
function measureHeader() {
  navHeight.value = Math.ceil(navbar.value?.getBoundingClientRect?.().height || 76)
}
onMounted(() => {
  desktop = window.matchMedia('(min-width: 1024px)')
  restoreSidebar()
  measureHeader()
  desktop.addEventListener('change', restoreSidebar)
  window.addEventListener('keydown', sidebarKey)
  if (typeof ResizeObserver !== 'undefined' && navbar.value) {
    headerObserver = new ResizeObserver(measureHeader)
    headerObserver.observe(navbar.value)
  }
})
onBeforeUnmount(() => {
  headerObserver?.disconnect()
  desktop?.removeEventListener('change', restoreSidebar)
  window.removeEventListener('keydown', sidebarKey)
})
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

</script>

<template>
  <div class="app-navigation" :class="{ 'sidebar-visible': sidebarOpen }" :style="{ '--nav-height': `${navHeight}px` }">
    <div class="app-navigation-content">
      <nav ref="navbar" class="navbar site-navbar w-full backdrop-blur-xl sticky top-0 z-50">
        <div class="navbar-start">
          <button ref="toggleButton" type="button" aria-controls="site-sidebar" :aria-expanded="sidebarOpen"
            :aria-label="sidebarOpen ? '隐藏左侧导航' : '展开左侧导航'" :title="sidebarOpen ? '隐藏左侧导航' : '展开左侧导航'"
            class="btn btn-square btn-ghost sidebar-toggle" @click="setSidebar(!sidebarOpen)">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <rect x="3.5" y="4.5" width="17" height="15" rx="2" /><path d="M9.5 4.5v15" />
            </svg>
          </button>
          <RouterLink :to="{ name: 'homepage-index' }" class="site-brand" :inert="mobileDrawer" aria-label="AI Friends 首页">
            <span>AI</span>Friends
          </RouterLink>
        </div>
        <div class="navbar-center site-search-position" :inert="mobileDrawer"><SearchBar /></div>
        <div class="navbar-end" :inert="mobileDrawer">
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
      <div v-if="mobileDrawer" class="sidebar-scrim" aria-hidden="true" @click="setSidebar(false)"></div>
      <aside id="site-sidebar" ref="sidebar" class="app-sidebar" :inert="!sidebarOpen" :aria-hidden="!sidebarOpen">
        <nav aria-label="主导航" class="sidebar-nav">
          <div v-for="group in navigationGroups" :key="group.id" class="sidebar-group">
            <h2 :id="`site-nav-${group.id}`">{{ group.label }}</h2>
            <ul :aria-labelledby="`site-nav-${group.id}`" class="sidebar-links">
              <li v-for="item in group.items" :key="item.route">
                <RouterLink :to="route.name === item.route ? route.fullPath : { name: item.route }"
                  :class="{ 'is-current': currentLocation(item) }" :aria-current="currentLocation(item)" @click="onSidebarLink">
                  <component :is="item.icon" v-if="item.icon" class="sidebar-icon" aria-hidden="true" />
                  <svg v-else class="sidebar-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path :d="item.path" />
                  </svg>
                  <span>{{ item.label }}</span>
                </RouterLink>
              </li>
            </ul>
          </div>
        </nav>
      </aside>
      <div class="app-navigation-main" :inert="mobileDrawer"><slot></slot></div>
    </div>
  </div>
</template>



<style scoped>
.app-navigation { --sidebar-width: clamp(172px, 15.5vw, 198px); }
.app-navigation-content { min-width: 0; }
.site-navbar .navbar-start { gap: .45rem; }
.sidebar-toggle {
  flex: none;
  width: 40px;
  min-height: 40px;
  padding: 0;
  color: var(--ui-text);
  border-radius: min(var(--ui-radius, .65rem), .65rem);
}
.sidebar-toggle svg { width: 22px; height: 22px; }
.sidebar-toggle[aria-expanded="true"] { background: var(--ui-control); }
.sidebar-toggle:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
.site-brand {
  color: var(--ui-text);
  text-decoration: none;
  font-size: clamp(1rem, 1.7vw, 1.22rem);
  font-weight: 750;
  white-space: nowrap;
}
.site-brand span { color: var(--ui-primary); }
.site-brand:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 3px; }
.app-sidebar {
  position: fixed;
  inset: var(--nav-height, 76px) auto auto 0;
  width: var(--sidebar-width);
  max-height: max(0px, calc(100dvh - var(--nav-height, 76px) - var(--music-dock-height, 0px) - env(safe-area-inset-bottom, 0px)));
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  color: var(--ui-text);
  background: var(--ui-surface);
  border: 1px solid var(--ui-border);
  border-top: 0;
  border-inline-start: 0;
  border-radius: 0 0 var(--ui-radius, .65rem) 0;
  box-shadow: var(--ui-shadow);
  visibility: hidden;
  pointer-events: none;
  transform: translateX(-105%);
  transition: transform .18s ease, visibility .18s;
  z-index: 80;
}
.sidebar-visible .app-sidebar { visibility: visible; pointer-events: auto; transform: translateX(0); }
.sidebar-nav { display: grid; gap: .55rem; padding: .55rem .45rem; }
.sidebar-group h2 {
  margin: 0 0 .16rem;
  padding-inline: .55rem;
  color: var(--ui-muted);
  font-size: .69rem;
  font-weight: 650;
  line-height: 1.5;
}
.sidebar-links { display: grid; gap: 1px; list-style: none; margin: 0; padding: 0; }
.sidebar-links li { min-width: 0; }
.sidebar-links a {
  display: flex;
  align-items: center;
  gap: .6rem;
  min-height: 34px;
  padding: .3rem .55rem;
  border: 1px solid transparent;
  border-radius: min(var(--ui-radius, .55rem), .55rem);
  color: var(--ui-text);
  text-decoration: none;
  font-size: .81rem;
  line-height: 1.3;
}
.sidebar-links a > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sidebar-icon { width: 18px; height: 18px; flex: 0 0 18px; color: var(--ui-muted); }
.sidebar-links a:is(:hover, :focus-visible) { color: var(--ui-text); background: var(--ui-control); }
.sidebar-links a.is-current {
  font-weight: 700;
  background: color-mix(in srgb, var(--ui-primary) 12%, var(--ui-control));
  border-color: color-mix(in srgb, var(--ui-primary) 24%, var(--ui-border));
}
.sidebar-links a.is-current .sidebar-icon { color: var(--ui-primary); }
.sidebar-links a:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: -2px; }
.sidebar-scrim { display: none; }
@media (min-width: 1024px) {
  .sidebar-visible .app-navigation-main { margin-inline-start: var(--sidebar-width); }
}
@media (max-width: 1023px) {
  .app-navigation { --sidebar-width: clamp(174px, 50vw, 208px); }
  .sidebar-links a { min-height: 40px; }
  .sidebar-scrim {
    display: block;
    position: fixed;
    inset: var(--nav-height, 76px) 0 0;
    background: rgb(8 13 26 / 52%);
    touch-action: none;
    z-index: 79;
  }
  :global(html:has(.sidebar-scrim)) { overflow: hidden; }
}
@media (prefers-reduced-motion: reduce) { .app-sidebar { transition: none; } }

.site-navbar { z-index:90; flex-wrap: wrap; gap: .6rem 1rem; padding: .65rem 1rem; }
.site-navbar .navbar-start { width: auto; flex: 0 0 auto; }
.site-navbar .navbar-end { width: auto; flex: 0 0 auto; margin-left: auto; }
.site-search-position { display: flex; flex: 1 1 280px; width: auto; min-width: 180px; max-width: 620px; margin-inline: auto; }
@media(max-width: 1100px) { .site-search-position { order: 3; flex-basis: 100%; max-width: none; } .site-navbar .navbar-end { gap: .2rem; } .site-navbar .navbar-end > a { margin-right: 0; } .site-navbar::after { display: none !important; } }
@media(max-width: 600px) { .site-navbar { padding-inline: .6rem; gap: .5rem; } .site-navbar .navbar-end > a { padding-inline: .4rem; font-size: .75rem; gap: .25rem; } }
</style>
