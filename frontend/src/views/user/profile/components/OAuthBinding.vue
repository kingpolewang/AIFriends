<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import api from '@/js/http/api.js';
import { oauthProviders } from '@/js/utils/oauth_login.js';

const props = defineProps({provider: {type: String, required: true}});
const {label, origin, authorizationPath} = oauthProviders[props.provider];
const endpoint = `/api/user/account/${props.provider}/binding/`;
const messages = new Map([
  ['bound', `${label} 账号已绑定`],
  ['cancelled', `已取消 ${label} 授权`],
  ['expired', '授权已过期，请重新发起绑定'],
  ['unavailable', `${label} 绑定暂未开放`],
  ['conflict', `当前网站账号或该 ${label} 账号已有绑定`],
  ['failed', `${label} 绑定失败，请重试`],
]);
const route = useRoute();
const router = useRouter();
const enabled = ref(false);
const bound = ref(false);
const login = ref('');
const loading = ref(false);
const navigating = ref(false);
const confirming = ref(false);
const notice = ref('');
const statusError = ref('');
const error = ref('');

watch(() => route.query[props.provider], status => {
  if (status === undefined) return;
  if (status === 'bound') {
    confirming.value = true;
    void loadBinding();
  } else {
    notice.value = messages.get(String(status)) || messages.get('failed');
  }
  const query = {...route.query};
  delete query[props.provider];
  void router.replace({query, hash: route.hash});
}, {immediate: true});

async function loadBinding() {
  if (loading.value) return;
  loading.value = true;
  statusError.value = '';
  try {
    const { data } = await api.get(endpoint, {timeout: 8000});
    if (data.result !== 'success') {
      statusError.value = `暂时无法读取 ${label} 绑定状态`;
      return;
    }
    enabled.value = data.enabled === true;
    bound.value = data.bound === true;
    login.value = typeof data.login === 'string' ? data.login : '';
    if (confirming.value) {
      notice.value = messages.get(bound.value ? 'bound' : 'failed');
      confirming.value = false;
    }
  } catch (err) {
    if (confirming.value || ![401, 404].includes(err?.response?.status)) statusError.value = `暂时无法读取 ${label} 绑定状态`;
  } finally {
    loading.value = false;
  }
}

function resetNavigation(event) {
  if (event.persisted) navigating.value = false;
}

onMounted(() => {
  void loadBinding();
  window.addEventListener('pageshow', resetNavigation);
});
onBeforeUnmount(() => window.removeEventListener('pageshow', resetNavigation));

async function handleBind() {
  if (!enabled.value || bound.value || navigating.value || loading.value) return;
  navigating.value = true;
  notice.value = '';
  error.value = '';
  try {
    const { data } = await api.post(endpoint, {}, {timeout: 8000});
    if (data.result !== 'success') {
      error.value = typeof data.result === 'string' ? data.result : `暂时无法发起 ${label} 绑定`;
    } else {
      const authorization = new URL(data.authorization_url);
      if (authorization.origin !== origin || authorization.pathname !== authorizationPath ||
          authorization.username || authorization.password) throw new Error('Invalid authorization URL');
      window.location.assign(authorization.href);
      return;
    }
  } catch (err) {
    const message = err?.response?.data?.result;
    error.value = typeof message === 'string' ? message : `暂时无法发起 ${label} 绑定，请重试`;
  }
  navigating.value = false;
}
</script>

<template>
  <section v-if="enabled || bound || confirming || notice || statusError" class="oauth-binding mt-4 pt-4" :aria-labelledby="`${provider}-binding-title`">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="min-w-0">
        <h4 :id="`${provider}-binding-title`" class="font-bold">{{ label }} 账号</h4>
        <p v-if="bound" class="oauth-binding-caption text-sm break-all">{{ login ? `已绑定 ${provider === 'gitee' ? '@' : ''}${login}` : '已绑定' }}</p>
        <p v-else-if="enabled" class="oauth-binding-caption text-sm">绑定后可用 {{ label }} 登录这个账号。</p>
      </div>
      <button v-if="enabled && !bound" type="button" class="btn btn-sm btn-outline"
        :data-gitee-bind="provider === 'gitee' ? '' : undefined" :data-qq-bind="provider === 'qq' ? '' : undefined"
        :disabled="loading || navigating" @click="handleBind">{{ navigating ? `正在打开 ${label}…` : `绑定 ${label}` }}</button>
      <button v-if="statusError" type="button" class="btn btn-sm btn-ghost" :disabled="loading" @click="loadBinding">重试</button>
    </div>
    <p v-if="confirming && loading" class="mt-2 text-sm" role="status">正在确认绑定结果…</p>
    <p v-else-if="notice" class="mt-2 text-sm" role="status">{{ notice }}</p>
    <p v-if="error || statusError" class="mt-2 text-sm text-error" role="alert">{{ error || statusError }}</p>
  </section>
</template>

<style scoped>
.oauth-binding { border-top: 1px solid var(--ui-border); }
.oauth-binding-caption { color: var(--ui-muted); }
.oauth-binding .btn-outline { border-color: var(--ui-border); color: var(--ui-text); }
.oauth-binding .btn-outline:not(:disabled):hover {
  border-color: var(--ui-primary);
  background: color-mix(in srgb, var(--ui-primary) 12%, var(--ui-control));
}
</style>
