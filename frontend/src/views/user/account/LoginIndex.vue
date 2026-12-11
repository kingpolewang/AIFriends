<script setup lang="ts">
import api from "@/js/http/api";
import CONFIG_API from "@/js/config/config.js";
import giteeIcon from '@/assets/oauth/gitee-login.png';
import qqIcon from '@/assets/oauth/qq-login.png';
import { isOAuthSuccess, oauthCallback, oauthProviders, oauthStartUrl, safeLoginDestination } from '@/js/utils/oauth_login.js';
import { useUserStore } from "@/stores/user";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter, useRoute } from "vue-router";

const username = ref('')
const password = ref('')
const errorMessage = ref('')
const user = useUserStore()
const router = useRouter()
const route = useRoute()
const loading = ref(false)
const starting = ref<keyof typeof oauthProviders | null>(null)
const callback = computed(() => oauthCallback(route.query))
const oauthWaiting = computed(() => isOAuthSuccess(callback.value) && !user.hasPulledUserInfo)
const oauthStatus = computed(() => {
  if (oauthWaiting.value) return '正在恢复登录会话…'
  return starting.value ? `正在打开 ${oauthProviders[starting.value].label}…` : ''
})
const busy = computed(() => loading.value || !!starting.value || oauthWaiting.value)
const qqWelcome = ref(false)
const qqName = ref('')
const returnPath = computed(() => safeLoginDestination(route.query.redirect, window.location.origin))
const destination = computed(() => returnPath.value || {name: 'homepage-index'})

watch([callback, () => user.hasPulledUserInfo], async ([result, resolved]) => {
  if (!result || (isOAuthSuccess(result) && !resolved)) return
  const label = oauthProviders[result.provider].label
  if (isOAuthSuccess(result) && user.isLogin()) {
    if (result.status !== 'created') {
      await router.replace(destination.value)
      return
    }
    qqWelcome.value = true
    void loadQQName()
  } else {
    const messages = new Map([
      ['cancelled', `已取消 ${label} 授权`],
      ['expired', `${label} 登录已过期，请重新发起`],
      ['unavailable', `${label} 登录暂未开放，请使用用户名和密码登录`],
      ['conflict', `该 ${label} 账号已绑定其他账号`],
    ])
    errorMessage.value = isOAuthSuccess(result)
      ? `未能恢复 ${label} 登录状态，请重新登录`
      : messages.get(result.status) || `${label} 登录失败，请重试`
  }
  const {gitee, qq, ...query} = route.query
  await router.replace({query, hash: route.hash})
}, {immediate: true})

async function loadQQName() {
  try {
    const {data} = await api.get('/api/user/account/qq/binding/', {timeout: 8000})
    if (data.result === 'success' && data.bound && typeof data.login === 'string') qqName.value = data.login
  } catch { /* The local username stays visible if the nickname cannot be loaded. */ }
}

function resetOAuthStart(event: PageTransitionEvent) {
  if (event.persisted) starting.value = null
}

onMounted(() => window.addEventListener('pageshow', resetOAuthStart))
onBeforeUnmount(() => window.removeEventListener('pageshow', resetOAuthStart))

function handleOAuthLogin(provider: keyof typeof oauthProviders) {
  if (busy.value) return
  errorMessage.value = ''
  starting.value = provider
  try {
    window.location.assign(oauthStartUrl(provider, CONFIG_API.HTTP_URL, window.location.origin, returnPath.value))
  } catch {
    starting.value = null
    errorMessage.value = `暂时无法打开 ${oauthProviders[provider].label} 登录，请重试`
  }
}

async function handleLogin() {
  if (busy.value) return
  errorMessage.value = ''
  if (!username.value.trim()) {
    errorMessage.value = '用户名不能为空'
    return
  }
  if (!password.value.trim()) {
    errorMessage.value = '密码不能为空'
    return
  }
  try {
    loading.value = true
    const { data } = await api.post('/api/user/account/login/', {
      username: username.value,
      password: password.value,
    })
    if (data.result === 'success') {
      user.setAccessToken(data.access)
      user.setUserInfo(data)
      await router.push(destination.value)
    } else {
      errorMessage.value = data.result
    }
  } catch (err) {
    errorMessage.value = err?.response?.data?.result || '登录请求失败，请检查网络后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="flex justify-center mt-30 px-4">
    <section v-if="qqWelcome" class="fieldset bg-base-200 border-base-300 rounded-box w-xs max-w-full border p-4" aria-labelledby="qq-welcome-title">
      <h1 id="qq-welcome-title" class="text-lg font-bold">欢迎加入</h1>
      <p class="qq-welcome-copy text-sm">{{ qqName || user.username }}，你的账号已创建。</p>
      <RouterLink :to="destination" replace class="btn btn-primary mt-3" data-qq-continue>继续</RouterLink>
      <RouterLink :to="{name: 'user-profile-index'}" replace class="btn btn-ghost">编辑资料</RouterLink>
    </section>
    <form v-else @submit.prevent="handleLogin" class="fieldset bg-base-200 border-base-300 rounded-box w-xs max-w-full border p-4">
      <label for="login-username" class="label">用户名</label>
      <input id="login-username" v-model="username" type="text" class="input w-full" placeholder="用户名" autocomplete="username" :disabled="oauthWaiting" />
      <label for="login-password" class="label">密码</label>
      <input id="login-password" v-model="password" type="password" class="input w-full" placeholder="密码" autocomplete="current-password" :disabled="oauthWaiting" />
      <p v-if="errorMessage" class="text-sm text-error mt-1" role="alert">{{ errorMessage }}</p>
      <button type="submit" class="btn btn-neutral mt-4" :disabled="busy">{{ loading ? '登录中…' : '登录' }}</button>
      <div class="flex justify-center gap-3 mt-2" role="group" aria-label="第三方登录">
        <button type="button" class="btn oauth-login" data-gitee-login aria-label="使用 Gitee 登录" title="使用 Gitee 登录"
          :disabled="busy" @click="handleOAuthLogin('gitee')">
          <img :src="giteeIcon" width="32" height="32" alt="" />
        </button>
        <button type="button" class="btn oauth-login" data-qq-login aria-label="使用 QQ 登录" title="使用 QQ 登录"
          :disabled="busy" @click="handleOAuthLogin('qq')">
          <img :src="qqIcon" width="16" height="16" alt="" />
        </button>
      </div>
      <p v-if="oauthStatus" class="text-sm text-center qq-welcome-copy" role="status">{{ oauthStatus }}</p>
      <div class="flex justify-end">
        <RouterLink :to="{name:'user-account-register-index', query: returnPath ? {redirect: returnPath} : {}}" class="btn btn-sm btn-ghost">
          注册
        </RouterLink>
      </div>
    </form>
  </div>
</template>

<style scoped>
.qq-welcome-copy { color: var(--ui-muted); overflow-wrap: anywhere; }
</style>
