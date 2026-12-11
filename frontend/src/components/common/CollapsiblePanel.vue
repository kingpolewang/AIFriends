<script setup>
import { onMounted, ref } from 'vue'
const props = defineProps({ id: { type: String, required: true }, title: String, defaultOpen: Boolean })
const expanded = ref(props.defaultOpen)
const key = `site-panel:${props.id}`
onMounted(() => { try { const saved = localStorage.getItem(key); if (saved !== null) expanded.value = saved === 'open' } catch {} })
function toggle(event) { expanded.value = event.target.open; try { localStorage.setItem(key, expanded.value ? 'open' : 'closed') } catch {} }
defineExpose({ open: () => { expanded.value = true }, close: () => { expanded.value = false } })
</script>
<template><details class="collapsible-panel" :open="expanded" @toggle="toggle"><summary><span>{{ title }}</span><span class="panel-state">{{ expanded ? '收起 −' : '展开 +' }}</span></summary><div class="collapsible-panel-body"><slot /></div></details></template>
<style scoped>
.collapsible-panel { color: var(--ui-text); border: 1px solid var(--ui-border); background: var(--ui-surface); border-radius: var(--ui-radius); margin-bottom: 1rem; }
summary { display: flex; align-items: center; justify-content: space-between; gap: 1rem; cursor: pointer; padding: .8rem 1rem; font-size: .86rem; font-weight: 600; list-style: none; } summary::-webkit-details-marker { display: none; } .panel-state { font-size: .7rem; color: var(--ui-muted); font-weight: 400; } .collapsible-panel-body { padding: 0 1rem 1rem; } summary:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
</style>
