<script setup>
import NavBar from "@/components/navbar/NavBar.vue";
import { onMounted, onBeforeUnmount, onErrorCaptured, watch } from "vue";
import { useUserStore } from "@/stores/user.js";
import api from "@/js/http/api.js";
import { useRoute, useRouter } from "vue-router";
import { routeError, routeLoading } from "@/router/index.js";
import MusicPlayer from "@/components/music/MusicPlayer.vue";

const user = useUserStore()
const route = useRoute()
const router = useRouter()
const fontCss = (font) => ({
  'Noto Sans SC': "'Noto Sans SC', sans-serif",
  'Noto Serif SC': "'Noto Serif SC', serif",
  'LXGW WenKai': "'LXGW WenKai', serif",
  'ZCOOL XiaoWei': "'ZCOOL XiaoWei', sans-serif",
  'ZCOOL KuaiLe': "'ZCOOL KuaiLe', sans-serif",
  'Ma Shan Zheng': "'Ma Shan Zheng', cursive",
  'Long Cang': "'Long Cang', cursive",
  'Liu Jian Mao Cao': "'Liu Jian Mao Cao', cursive",
  // 兼容旧资料；新的字体选择统一保存为 Google Fonts family 名称。
  '思源黑体': "'Noto Sans SC', sans-serif", 'HarmonyOS Sans SC': "'Noto Sans SC', sans-serif",
  '微软雅黑': "'Noto Sans SC', sans-serif", '宋体': "'Noto Serif SC', serif", '黑体': "'Noto Sans SC', sans-serif",
  '楷体': "'LXGW WenKai', serif", '仿宋': "'Noto Serif SC', serif", '等线': "'Noto Sans SC', sans-serif",
  '阿里巴巴普惠体': "'Noto Sans SC', sans-serif", '霞鹜文楷': "'LXGW WenKai', serif", '站酷快乐体': "'ZCOOL KuaiLe', sans-serif",
  '优设标题黑': "'ZCOOL XiaoWei', sans-serif", '庞门正道标题体': "'ZCOOL XiaoWei', sans-serif",
  'Inter': 'Inter, sans-serif', 'Roboto': 'Roboto, sans-serif', 'Open Sans': 'Open Sans, sans-serif', 'Noto Sans': "'Noto Sans SC', sans-serif",
  'Poppins': 'Poppins, sans-serif', 'Montserrat': 'Montserrat, sans-serif', 'Playfair Display': 'Playfair Display, serif', 'Pacifico': 'Pacifico, cursive'
}[font] || "'Noto Sans SC', sans-serif")
function showClickEffect(event) {
  const target = event.target.closest('button, a, [role="button"]')
  if (!target) return
  const ripple = document.createElement('span')
  ripple.className = 'click-ripple'
  ripple.style.setProperty('--ripple-color', getComputedStyle(document.querySelector('.site-shell')).getPropertyValue('--cyan').trim())
  ripple.style.left = `${event.clientX}px`
  ripple.style.top = `${event.clientY}px`
  document.body.appendChild(ripple)
  window.setTimeout(() => ripple.remove(), 600)
}

watch(() => route.fullPath, () => { routeError.value = '' })
onErrorCaptured((error, instance, info) => {
  console.error('页面渲染失败', error, info)
  routeError.value = '页面加载失败，请重试'
  return false
})

onMounted(async () => {
  document.addEventListener('pointerdown', showClickEffect)
  try {
    const res = await api.get('/api/user/account/get_user_info/')
    if (res.data.result === 'success') {
      user.setUserInfo(res.data)
    }
  } catch (err) {
    // 未登录用户首次打开页面时，获取用户信息返回 401 是正常状态。
    if (err?.response?.status !== 401) console.error("Auth failed", err)
  } finally {
    user.setHasPulledUserInfo(true)
    if (route.meta.needLogin && !user.isLogin()) {
      router.replace({ name: 'user-account-login-index' })
    }
  }
})
onBeforeUnmount(() => document.removeEventListener('pointerdown', showClickEffect))
</script>

<template>
  <div class="site-shell min-h-screen" :class="`theme-${user.themeStyle}`" :style="{ '--site-font': fontCss(user.fontFamily) }">
    <div class="site-background fixed inset-0 pointer-events-none" aria-hidden="true">
      <img v-if="user.backgroundImage" :src="user.backgroundImage"
        class="site-background__image" :style="{ opacity: user.backgroundOpacity / 100 }" />
      <img v-else src="@/assets/static/background.jpg" class="site-background__image site-background__image--default" />
      <div class="site-background__scrim"></div>
      <div class="site-background__vignette"></div>
      <svg v-if="user.themeStyle === 3 || user.themeStyle === 5" class="theme-landscape" :class="{ 'theme-landscape--custom': user.backgroundImage }" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <g class="theme-sky"><circle cx="1140" cy="140" r="78" fill="currentColor" opacity=".18"/><path d="M90 165c0-29 42-46 62-19 12-44 85-48 103-10 28-7 61 10 61 29z M890 280c0-25 35-37 57-17 15-40 65-34 75-7 35-13 59 0 66 24z M340 80c0-20 31-28 46-9 16-35 65-28 70-5 22-7 48 2 48 14z" fill="var(--ui-control)" opacity=".85"/><path d="M130 375l6 20 20 6-20 6-6 20-6-20-20-6 20-6z M1240 320l5 15 15 5-15 5-5 15-5-15-15-5 15-5z M750 110l4 12 12 4-12 4-4 12-4-12-12-4 12-4z" fill="currentColor" opacity=".32"/></g>
        <g class="theme-hills"><path d="M-40 790Q220 410 530 740T1500 650V950H-40Z" fill="currentColor" opacity=".07"/><path d="M-40 835Q310 630 670 820T1500 730V950H-40Z" fill="currentColor" opacity=".1"/><path d="M-40 900Q480 755 850 890T1500 840V950H-40Z" fill="currentColor" opacity=".08"/></g>
        <g class="theme-leaves" fill="currentColor" opacity=".16"><path d="M90 710Q8 611 50 520Q132 606 90 710M88 715Q165 599 235 628Q215 712 88 715M90 710Q71 757 70 824"/><path d="M1350 684Q1262 581 1308 485Q1392 582 1350 684M1350 687Q1400 552 1475 600Q1448 689 1350 687M1350 684Q1325 751 1336 816"/></g>
      </svg>
    </div>

    <div v-if="routeLoading" class="route-loading-bar"></div>
    <div class="site-content">
      <NavBar>
        <div class="min-h-[calc(100vh-64px)] overflow-x-hidden">
          <RouterView v-slot="{ Component, route: viewRoute }">
            <transition name="fade" mode="out-in">
              <Suspense timeout="0">
                <component v-if="!viewRoute.meta.needLogin || (user.hasPulledUserInfo && user.isLogin())" :is="Component" :key="viewRoute.fullPath" />
                <div v-else class="route-skeleton" role="status"><span class="loading loading-spinner"></span><span>正在验证登录状态…</span></div>
                <template #fallback>
                  <div class="route-skeleton" role="status"><span class="loading loading-spinner"></span><span>正在加载页面…</span></div>
                </template>
              </Suspense>
            </transition>
          </RouterView>
          <div v-if="routeError" class="route-error-card" role="alert">
            <strong>{{ routeError }}</strong>
            <button class="btn btn-sm btn-primary" @click="router.go(0)">重新加载</button>
          </div>
        </div>
      </NavBar>
    </div>
    <MusicPlayer />
  </div>
</template>

<style>
.fade-enter-active, .fade-leave-active {
  transition: opacity 0.3s ease;
}
.fade-enter-from, .fade-leave-to {
  opacity: 0;
}
</style>
