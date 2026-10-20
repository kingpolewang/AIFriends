<script setup>
import { computed, ref } from 'vue'

const props = defineProps({ modelValue: { type: String, default: '' }, label: { type: String, default: '模型' },
  choices: { type: Array, default: () => [] }, allowInherit: Boolean, defaultModel: { type: String, default: '' } })
const emit = defineEmits(['update:modelValue'])
const presetNames = { 'deepseek-chat': 'DeepSeek Chat', 'deepseek-reasoner': 'DeepSeek Reasoner',
  'qwen-plus': 'Qwen Plus', 'gpt-4o-mini': 'GPT-4o mini', 'u2-flash': '云知声 U2 Flash', 'u2-med': '云知声 U2 Med' }
const presets = computed(() => [...new Set(props.choices.filter(id => typeof id === 'string' && id.trim()))])
const custom = ref(false)
const selection = computed(() => custom.value || (props.modelValue && !presets.value.includes(props.modelValue)) ? '__custom__' : props.modelValue || (props.allowInherit ? '' : '__custom__'))
function select(event) {
  const value = event.target.value
  custom.value = value === '__custom__'
  if (!custom.value) emit('update:modelValue', value)
}
</script>

<template>
  <div class="model-picker">
    <label><span>{{ label }}</span><select class="select select-bordered w-full" :value="selection" @change="select">
      <option v-if="allowInherit" value="">跟随房间默认模型</option>
      <optgroup label="快捷填写（以接口授权为准）"><option v-for="id in presets" :key="id" :value="id">{{ presetNames[id] || id }} · {{ id }}</option></optgroup>
      <option value="__custom__">自定义模型 ID…</option>
    </select></label>
    <label v-if="selection === '__custom__'" class="model-custom"><span>自定义模型 ID</span><input :value="modelValue" class="input input-bordered w-full" maxlength="80" autocomplete="off" spellcheck="false" placeholder="粘贴服务商控制台中的完整模型 ID" @input="emit('update:modelValue', $event.target.value)" /></label>
    <p v-if="allowInherit && !modelValue" class="model-hint">实际使用 <code>{{ defaultModel || '请先设置房间默认模型' }}</code>；只跟随模型 ID，不改变该 Agent 的 API 地址与密钥。</p>
    <p v-else class="model-hint">实际请求 ID：<code>{{ modelValue || '尚未填写' }}</code>。模型名称与 API 地址、密钥分别配置。</p>
  </div>
</template>

<style scoped>
.model-picker { display: grid; gap: .45rem; min-width: 0; }
.model-picker label { display: grid; gap: .4rem; font-size: .8rem; }
.model-picker :is(select,input) { min-width: 0; max-width: 100%; background: var(--ui-control); color: var(--ui-text); border-color: var(--ui-border); font-family: inherit; }
.model-custom { margin-top: .1rem; }
.model-hint { color: var(--ui-muted); font-size: .68rem; line-height: 1.7; overflow-wrap: anywhere; }
.model-hint code { color: var(--ui-text); font-family: ui-monospace, Consolas, monospace; }
</style>
