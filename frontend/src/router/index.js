import { createRouter, createWebHistory } from 'vue-router'
import HomepageIndex from "@/views/homepage/HomepageIndex.vue";
import FriendIndex from "@/views/friend/FriendIndex.vue";
import CreateIndex from "@/views/create/CreateIndex.vue";
import NotFoundIndex from "@/views/error/NotFoundIndex.vue";
import LoginIndex from "@/views/user/account/LoginIndex.vue";
import RegisterIndex from "@/views/user/account/RegisterIndex.vue";
import SpaceIndex from "@/views/user/space/SpaceIndex.vue";
import ProfileIndex from "@/views/user/profile/ProfileIndex.vue";
import {useUserStore} from "@/stores/user.js";
import UpdateCharacter from "@/views/create/character/UpdateCharacter.vue";
import { ref } from 'vue'
import { clearRouteRecovery, isRouteAssetError, recoverRouteAsset } from './recovery.js'

export const routeLoading = ref(false)
export const routeError = ref('')
export const failedRoute = ref(null)


// 静态资源位于 /static/frontend/，但网站页面路由仍然位于域名根路径。
// 不能直接使用 Vite 的 BASE_URL，否则会把 /user/... 拼成
// /static/frontend/user/...，生产环境会被静态文件服务器拦截。
const router = createRouter({
  history: createWebHistory('/'),
  routes: [
    { path: '/vocabulary', name: 'vocabulary-index', component: () => import('@/views/vocabulary/VocabularyIndex.vue'), meta: { needLogin: true, keepOnQueryChange: true } },
    { path: '/cinema', name: 'cinema-index', component: () => import('@/views/cinema/CinemaIndex.vue'), meta: { needLogin: true } },
    { path: '/music/share/:song_id', name: 'song-share', component: () => import('@/views/music/SongShare.vue'), meta: { needLogin: false } },
    {
      path: '/',
      component: HomepageIndex,
      name: 'homepage-index',
      meta: {
        needLogin: false
      },
    },
    {
      path: '/friend/',
      component: FriendIndex,
      name: 'friend-index',
      meta: {
        needLogin: true,
      },
    },
    {
      path: '/friend/voice/:friendId/',
      name: 'friend-voice-call',
      component: () => import('@/views/friend/FriendVoiceCall.vue'),
      meta: { needLogin: true },
    },
    {
      path: '/create/',
      component: CreateIndex,
      name: 'create-index',
      meta: {
        needLogin: true,
      },
    },
    {
      path: '/create/character/update/:character_id/',
      component: UpdateCharacter,
      name: 'update-character',
      meta: {
        needLogin: true,
      },
    },

    {
      path: '/404/',
      component: NotFoundIndex,
      name: '404',
      meta: {
        needLogin: false,
      },
    },
    {
      path: '/user/account/login/',
      component: LoginIndex,
      name: 'user-account-login-index',
      meta: {
        needLogin: false,
        keepOnQueryChange: true,
      },
    },
    {
      path: '/user/account/register/',
      component: RegisterIndex,
      name: 'user-account-register-index',
      meta: {
        needLogin: false,
      },
    },
    {
      path: '/user/space/:user_id/',
      component: SpaceIndex,
      name: 'user-space-index',
      meta: {
        needLogin: false,
      },
    },
    {
      path: '/user/profile/',
      component: ProfileIndex,
      name: 'user-profile-index',
      meta: {
        needLogin: true,
        keepOnQueryChange: true,
      },
    },
      // router/index.js    博客模块
    {
      path: '/blog',
      name: 'blog-index',
      component: () => import('@/views/blog/BlogList.vue')
    },
    {
      path: '/blog/create',
      name: 'blog-create-index',
      component: () => import('@/views/blog/BlogCreate.vue'),
      meta: { needLogin: true }
    },
    {
      path: '/blog/manage',
      name: 'blog-manage-index',
      component: () => import('@/views/blog/BlogManage.vue'),
      meta: { needLogin: true }
    },
    {
      path: '/blog/:blog_id',
      name: 'blog-detail',
      component: () => import('@/views/blog/BlogDetail.vue')
    },
    {
      path: '/music',
      name: 'music-index',
      component: () => import('@/views/music/MusicIndex.vue'),
      meta: { needLogin: true }
    },
    {
      path: '/multi-agent-chat',
      name: 'multi-agent-chat',
      component: () => import('@/views/music/MultiAgentChat3.vue'),
      meta: { needLogin: true }
    },
    {
      path: '/online-chat',
      name: 'online-chat',
      component: () => import('@/views/music/OnlineChat3.vue'),
      meta: { needLogin: true }
    },
    { path: '/:pathMatch(.*)*', component: NotFoundIndex },
  ],
})

router.beforeEach(to => {
  routeLoading.value = true
  routeError.value = ''
  failedRoute.value = null
  const user = useUserStore()
  if (to.meta.needLogin && user.hasPulledUserInfo && !user.isLogin()) {
    return {
      name: 'user-account-login-index', query: { redirect: to.fullPath }
    }
  }
  return true
})
router.afterEach((to, _from, failure) => {
  routeLoading.value = false
  if (!failure) clearRouteRecovery(to.fullPath)
})
router.onError((error, to) => {
  console.error('路由加载失败', error)
  routeLoading.value = false
  const target = to?.fullPath
  const asset = isRouteAssetError(error)
  if (import.meta.env.PROD && recoverRouteAsset(error, target)) return
  failedRoute.value = {target, asset}
  routeError.value = '页面加载失败，请重试'
})

export default router
