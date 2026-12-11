<script setup>
import { useRoute, useRouter } from 'vue-router'
defineProps({ query: String, count: Number })
const route = useRoute(), router = useRouter()
function clear() { const query = { ...route.query }; delete query.q; router.push({ name: route.name, params: route.params, query }) }
</script>
<template><div v-if="query" class="search-result-summary" role="status"><span>“<strong>{{ query }}</strong>”的搜索结果 · 已显示 {{ count }} 条</span><button type="button" @click="clear">清除条件 ×</button></div></template>
<style scoped>
.search-result-summary { display: flex; align-items: center; flex-wrap: wrap; gap: .6rem 1rem; padding: .7rem 1rem; margin-bottom: 1.25rem; border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm,.6rem); color: var(--ui-muted); background: var(--ui-surface); font-size: .78rem; overflow-wrap: anywhere; }
.search-result-summary strong { font-weight: 550; color: var(--ui-text); } .search-result-summary button { color: var(--ui-primary); margin-left: auto; white-space: nowrap; }
.search-result-summary button:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 3px; }
</style>
