<script setup>
import { computed, ref, watch } from 'vue'
import { isNavigationFailure, NavigationFailureType, useRoute, useRouter } from 'vue-router'
import { normalizeSearch, SEARCH_SCOPES, scopeForRoute, searchLocation } from '@/js/utils/search.js'

const route = useRoute(), router = useRouter()
const scope = ref('characters'), text = ref(''), error = ref(''), composing = ref(false)
const selected = computed(() => SEARCH_SCOPES.find(item => item.id === scope.value))
watch(() => [route.name, route.query.q], () => {
  const context = scopeForRoute(route.name)
  if (context) scope.value = context
  text.value = context ? normalizeSearch(route.query.q) : ''
  error.value = ''
}, { immediate: true })
async function submit() {
  if (composing.value) return
  error.value = ''
  try {
    const target = searchLocation(scope.value, text.value, route)
    text.value = normalizeSearch(text.value)
    const failure = await router.push(target)
    if (isNavigationFailure(failure, NavigationFailureType.aborted)) error.value = '请先完成当前页面的操作，再切换搜索结果'
  }
  catch (problem) { error.value = problem.message || '搜索暂时无法打开，请重试' }
}
async function clear() {
  text.value = ''; error.value = ''
  if (route.name === selected.value.route && normalizeSearch(route.query.q)) await submit()
}
</script>

<template>
  <div class="site-search">
    <form role="search" aria-label="站内分类搜索" @submit.prevent="submit">
      <select v-model="scope" aria-label="搜索范围"><option v-for="item in SEARCH_SCOPES" :key="item.id" :value="item.id">{{ item.label }}</option></select>
      <input v-model="text" type="search" maxlength="80" :placeholder="selected.placeholder" :aria-label="selected.placeholder" @compositionstart="composing = true" @compositionend="composing = false" @keydown.esc="text = ''" />
      <button v-if="text" type="button" class="site-search-clear" aria-label="清除搜索条件" @click="clear">×</button>
      <button type="submit" class="site-search-submit" aria-label="搜索"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></svg><span>搜索</span></button>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.site-search { width: 100%; min-width: 0; position: relative; color: var(--ui-text); }
.site-search form { display: flex; align-items: center; border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm,.65rem); background: var(--ui-control); min-height: 42px; overflow: hidden; }
.site-search form:focus-within { border-color: var(--ui-primary); outline: 2px solid color-mix(in srgb,var(--ui-primary) 18%,transparent); }
.site-search select { padding: .55rem .6rem; max-width: 5rem; font: inherit; font-size: .75rem; background: var(--ui-control); color: var(--ui-text); border: 0; border-right: 1px solid var(--ui-border); cursor: pointer; }
.site-search input { flex: 1; min-width: 0; width: 0; padding: .6rem .75rem; border: 0; background: transparent; color: var(--ui-text); font: inherit; font-size: .78rem; outline: none; }
.site-search input::placeholder { color: var(--ui-muted); } .site-search input::-webkit-search-cancel-button { display: none; }
.site-search button { flex-shrink: 0; display: flex; align-items: center; justify-content: center; gap: .3rem; padding: .55rem .7rem; min-height: 40px; font-size: .75rem; }
.site-search-submit { background: var(--ui-primary); color: var(--ui-on-primary); } .site-search-submit svg { width: 17px; height: 17px; }
.site-search-clear { color: var(--ui-muted); font-size: 1rem !important; }
.site-search :is(select,button):focus-visible { outline: 2px solid var(--ui-primary); outline-offset: -3px; }
.site-search > p { position: absolute; top: calc(100% + 5px); width: 100%; padding: .55rem .75rem; border-radius: .5rem; border: 1px solid var(--ui-border); background: var(--ui-surface); color: var(--ui-text); font-size: .72rem; }
@media(max-width: 600px) { .site-search-submit span { display: none; } }
</style>
