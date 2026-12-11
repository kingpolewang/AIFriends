<script setup>
import {computed, nextTick, onBeforeUnmount, onMounted, ref} from 'vue'
import {useUserStore} from '@/stores/user.js'
import {useRoute, useRouter} from 'vue-router'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import {createCaptcha, captchaStatus} from '@/js/utils/captcha.js'
import {oauthProviders, oauthStartUrl, safeLoginDestination} from '@/js/utils/oauth_login.js'
import giteeIcon from '@/assets/oauth/gitee-login.png'
import qqIcon from '@/assets/oauth/qq-login.png'

const username = ref('')
const password = ref('')
const passwordConfirmed = ref('')
const captchaInput = ref('')
const captchaField = ref(null)
const challenge = ref(createCaptcha())
const errorMessage = ref('')
const captchaError = ref('')
const loading = ref(false)
const starting = ref(null)
const busy = computed(() => loading.value || !!starting.value)
const user = useUserStore()
const route = useRoute()
const router = useRouter()
const returnPath = computed(() => safeLoginDestination(route.query.redirect, window.location.origin))

function resetOAuthStart(event) {
  if (event.persisted) starting.value = null
}

onMounted(() => window.addEventListener('pageshow', resetOAuthStart))
onBeforeUnmount(() => window.removeEventListener('pageshow', resetOAuthStart))

function startRegistration(provider) {
  if (busy.value) return
  errorMessage.value = ''
  captchaError.value = ''
  starting.value = provider
  try {
    window.location.assign(oauthStartUrl(provider, CONFIG_API.HTTP_URL, window.location.origin, returnPath.value))
  } catch {
    starting.value = null
    errorMessage.value = `暂时无法打开 ${oauthProviders[provider].label} 注册，请重试`
  }
}

function refreshCaptcha(focus = false) {
  challenge.value = createCaptcha()
  captchaInput.value = ''
  captchaError.value = ''
  if (focus) nextTick(() => captchaField.value?.focus())
}

async function handleRegister() {
  if (busy.value) return
  errorMessage.value = ''
  captchaError.value = ''
  if (!username.value.trim()) {
    errorMessage.value = '用户名不能为空'
    return
  }
  if (!password.value.trim()) {
    errorMessage.value = '密码不能为空'
    return
  }
  if (!passwordConfirmed.value.trim()) {
    errorMessage.value = '确认密码不能为空'
    return
  }
  if (password.value.trim() !== passwordConfirmed.value.trim()) {
    errorMessage.value = '两次输入的密码不一致'
    return
  }

  const status = captchaStatus(challenge.value, captchaInput.value)
  if (status !== 'valid') {
    if (status === 'expired') refreshCaptcha()
    captchaError.value = {
      empty: '请输入图形验证码',
      expired: '验证码已过期，已为你刷新，请重新输入',
      mismatch: '验证码不正确，请重试或点击图片换一张',
    }[status]
    captchaField.value?.focus()
    return
  }

  loading.value = true
  try {
    const {data} = await api.post('/api/user/account/register/', {
      username: username.value,
      password: password.value,
    })
    if (data.result === 'success') {
      user.setAccessToken(data.access)
      user.setUserInfo(data)
      await router.push({name: 'homepage-index'})
    } else {
      errorMessage.value = data.result || '注册失败，请稍后重试'
      refreshCaptcha(true)
    }
  } catch (err) {
    errorMessage.value = err?.response?.data?.result || '注册请求失败，请检查网络后重试'
    refreshCaptcha(true)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="register-page">
    <form class="register-card fieldset" :aria-busy="busy" @submit.prevent="handleRegister">
      <header>
        <h1>创建账号</h1>
        <p>欢迎加入，开启你的探索之旅。</p>
      </header>
      <label for="register-username" class="label">用户名</label>
      <input id="register-username" v-model="username" name="username" type="text" class="input" placeholder="请输入用户名" autocomplete="username" maxlength="150" :disabled="loading" />
      <label for="register-password" class="label">密码</label>
      <input id="register-password" v-model="password" name="password" type="password" class="input" placeholder="请输入密码" autocomplete="new-password" :disabled="loading" />
      <label for="register-password-confirmed" class="label">确认密码</label>
      <input id="register-password-confirmed" v-model="passwordConfirmed" name="password_confirmed" type="password" class="input" placeholder="再次输入密码" autocomplete="new-password" :disabled="loading" />
      <label for="register-captcha" class="label">图形验证码</label>
      <div class="register-captcha-row">
        <input id="register-captcha" ref="captchaField" v-model="captchaInput" name="captcha" type="text" class="input" placeholder="输入右侧字符" maxlength="4" autocomplete="off" autocapitalize="characters" :spellcheck="false" :disabled="loading" :aria-invalid="!!captchaError" :aria-describedby="captchaError ? 'register-captcha-error register-captcha-help' : 'register-captcha-help'" @input="captchaError = ''" />
        <button type="button" class="register-captcha" aria-label="刷新图形验证码" title="看不清？点击换一张" :disabled="loading" @click="refreshCaptcha(true)">
          <svg viewBox="0 0 132 48" width="132" height="48" aria-hidden="true" focusable="false">
            <path v-for="(line, index) in challenge.lines" :key="`line-${index}`" :d="line" class="captcha-line" />
            <circle v-for="(dot, index) in challenge.dots" :key="`dot-${index}`" :cx="dot.x" :cy="dot.y" r="1" class="captcha-dot" />
            <text v-for="(glyph, index) in challenge.glyphs" :key="index" :x="glyph.x" :y="glyph.y" :transform="`rotate(${glyph.angle} ${glyph.x} ${glyph.y})`" class="captcha-glyph">{{ glyph.char }}</text>
          </svg>
        </button>
      </div>
      <div id="register-captcha-help" class="register-captcha-help">
        <span>不区分大小写 · 5分钟内有效</span>
        <button type="button" :disabled="loading" @click="refreshCaptcha(true)">换一张</button>
      </div>
      <p v-if="captchaError" id="register-captcha-error" class="register-error" role="alert">{{ captchaError }}</p>
      <p v-if="errorMessage" class="register-error" role="alert">{{ errorMessage }}</p>
      <button type="submit" class="btn btn-primary register-submit" :disabled="busy">{{ loading ? '注册中…' : '注册' }}</button>
      <div class="flex justify-center gap-3 mt-2" role="group" aria-label="第三方注册">
        <button type="button" class="btn oauth-login" data-gitee-register aria-label="使用 Gitee 注册" title="使用 Gitee 注册"
          :disabled="busy" @click="startRegistration('gitee')">
          <img :src="giteeIcon" width="32" height="32" alt="" />
        </button>
        <button type="button" class="btn oauth-login" data-qq-register aria-label="使用 QQ 注册" title="使用 QQ 注册"
          :disabled="busy" @click="startRegistration('qq')">
          <img :src="qqIcon" width="16" height="16" alt="" />
        </button>
      </div>
      <p v-if="starting" class="register-login" role="status">正在打开 {{ oauthProviders[starting].label }}…</p>
      <p class="register-login">已有账号？<RouterLink :to="{name: 'user-account-login-index', query: returnPath ? {redirect: returnPath} : {}}">前往登录</RouterLink></p>
    </form>
  </div>
</template>

<style scoped>
.register-page { display: flex; justify-content: center; padding: clamp(1.5rem, 6vh, 4rem) 1rem 2rem; }
.register-card { width: 100%; max-width: 25rem; min-width: 0; padding: clamp(1.25rem, 4vw, 2rem); border: 1px solid var(--ui-border); gap: .5rem; }
.register-card header { margin-bottom: .65rem; }
.register-card h1 { color: var(--ui-text); font-size: 1.5rem; font-weight: 700; line-height: 1.4; }
.register-card header p { color: var(--ui-muted); margin-top: .4rem; font-size: .875rem; }
.register-card .label { color: var(--ui-text); margin-top: .4rem; }
.register-card .input { width: 100%; min-width: 0; }
.register-captcha-row { display: grid; grid-template-columns: minmax(0, 1fr) 8.25rem; gap: .65rem; align-items: center; }
.register-captcha-row .input { height: 3rem; }
.register-captcha { display: block; overflow: hidden; width: 100%; height: 3rem; padding: 0; border: 1px solid var(--ui-border); border-radius: .5rem; background: var(--ui-control); cursor: pointer; }
.register-captcha svg { display: block; width: 100%; height: 100%; user-select: none; }
.captcha-glyph { fill: var(--ui-text); font: 700 25px ui-monospace, Consolas, monospace; }
.captcha-line { stroke: var(--ui-primary); stroke-width: 1.2; fill: none; opacity: .35; }
.captcha-dot { fill: var(--ui-muted); opacity: .4; }
.register-captcha-help { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .35rem; color: var(--ui-muted); font-size: .75rem; line-height: 1.6; }
.register-captcha-help button, .register-login a { color: var(--ui-text); text-decoration: underline; text-underline-offset: .2em; cursor: pointer; }
.register-card :is(button, a):focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 3px; }
.register-card button:disabled { opacity: .55; cursor: wait; }
.register-error { color: var(--color-error, #dc5265); font-size: .8rem; overflow-wrap: anywhere; }
.register-submit { width: 100%; margin-top: .65rem; }
.register-login { text-align: center; color: var(--ui-muted); margin-top: .6rem; font-size: .8rem; }
</style>
