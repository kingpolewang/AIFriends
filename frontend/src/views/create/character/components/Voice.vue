<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import VoiceRecorder from "@/views/create/character/components/voicerecorder/VoiceRecorder.vue";

const props = defineProps({
  voices: { type: Array, default: () => [] },
  curVoiceId: { type: [Number, String], default: null },
  characterId: { type: Number, default: null },
  savedVoiceId: { type: Number, default: null },
  openCallVoice: Boolean,
  saving: Boolean,
})
const emit = defineEmits(['refresh', 'apply-voice'])
const myVoice =ref(props.curVoiceId)
const selectedVoice = computed(() => props.voices.find(voice => String(voice.id) === String(myVoice.value)))
const savedVoice = computed(() => props.voices.find(voice => voice.id === props.savedVoiceId))
const repeatedNames = computed(() => {
  const seen = new Set()
  const repeated = new Set()
  for (const voice of props.voices) {
    if (seen.has(voice.name)) repeated.add(voice.name)
    seen.add(voice.name)
  }
  return repeated
})
const changed = computed(() => !!selectedVoice.value && selectedVoice.value.id !== props.savedVoiceId)
const field = ref(null)
const cloning = ref(false)
const editor = ref(props.openCallVoice && selectedVoice.value && !selectedVoice.value.has_realtime_voice ? 'sync' : '')
const locked = computed(() => props.saving || cloning.value)
const syncTarget = computed(() => editor.value === 'sync' && selectedVoice.value
  ? { characterId: props.characterId, voiceId: selectedVoice.value.id, expectedVoiceId: props.savedVoiceId, name: selectedVoice.value.name }
  : null)
watch(()=>props.curVoiceId,newVal=>{
  myVoice.value=newVal
})
onMounted(() => {
  if (props.openCallVoice) field.value?.scrollIntoView({ block: 'start' })
})

function onSelectVoice() {
  if (editor.value === 'sync') editor.value = ''
}

const handleNewVoice = (voice, synced) => {
  myVoice.value = voice.id
  emit("refresh", voice, synced)
}

defineExpose({
  myVoice,
  cloning,
})
</script>

<template>
  <fieldset ref="field" class="voice-fieldset">
    <div class="voice-fieldset__label">
      <div>
        <label for="character-voice">角色音色</label>
        <p>支持通话的音色可同时用于聊天朗读和语音通话</p>
      </div>
      <span v-if="voices?.length">{{ voices.length }} 个可用</span>
    </div>
    <select id="character-voice" v-model="myVoice" class="voice-select" :disabled="locked" @change="onSelectVoice">
      <option :value="null" disabled>{{ voices?.length ? '请选择音色' : '暂无音色，请先创建' }}</option>
      <option
          v-for="voice in voices"
          :key="voice.id"
          :value="voice.id"
      >{{ voice.name }}{{ repeatedNames.has(voice.name) ? ` #${voice.id}` : '' }} · {{ voice.has_realtime_voice ? '支持通话' : '仅支持朗读' }}{{ voice.id === savedVoiceId ? ' · 当前已应用' : '' }}</option>
    </select>
    <p v-if="characterId && changed" class="voice-realtime-note">
      当前已应用：{{ savedVoice?.name || '未设置' }}。应用选中的音色后，下次通话会使用新设置。
    </p>
    <p v-if="selectedVoice && !selectedVoice.has_realtime_voice" class="voice-realtime-note">语音通话需要同步对应的实时音色。</p>
    <div class="voice-actions">
      <button v-if="characterId && changed" type="button" class="voice-apply" :disabled="locked"
        @click="emit('apply-voice', selectedVoice.id)">{{ saving ? '正在应用…' : '应用选中音色' }}</button>
      <button type="button" :disabled="locked" :aria-expanded="editor === 'clone'" @click="editor = editor === 'clone' ? '' : 'clone'">创建新音色</button>
      <button v-if="characterId && selectedVoice" type="button" :disabled="locked" :aria-expanded="editor === 'sync'"
        @click="editor = editor === 'sync' ? '' : 'sync'">同步选中音色到通话</button>
    </div>
    <VoiceRecorder v-if="editor === 'clone' || syncTarget" :key="editor" :sync-target="syncTarget"
      :disabled="saving" @busy-change="cloning = $event" @success="handleNewVoice" />
  </fieldset>
</template>

<style scoped>
.voice-fieldset { display: grid; gap: .65rem; margin: 1rem 0 0; padding: 0; border: 0; scroll-margin-top: 5rem; }
.voice-fieldset__label { display: flex; align-items: flex-start; justify-content: space-between; gap: .75rem; }
.voice-fieldset__label label { color: var(--ui-text, #eef2ff); font-size: .92rem; font-weight: 700; }
.voice-fieldset__label p { margin: .2rem 0 0; color: var(--ui-muted, #aeb9d2); font-size: .75rem; }
.voice-fieldset__label span { white-space: nowrap; border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: 99px; padding: .22rem .5rem; color: var(--ui-muted, #aeb9d2); font-size: .68rem; }
.voice-select { width: 100%; border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: .65rem; padding: .65rem .75rem; outline: none; background: var(--ui-control, rgba(8,14,34,.72)); color: var(--ui-text, #eef2ff); }
.voice-select:focus { border-color: var(--ui-primary, #8da0ff); }
.voice-realtime-note { margin: -.35rem 0 0; color: var(--ui-muted); font-size: .7rem; line-height: 1.6; }
.voice-actions { display: flex; flex-wrap: wrap; gap: .55rem; }
.voice-actions button { padding: .4rem .55rem; border: 1px solid var(--ui-border); border-radius: .5rem; font-size: .76rem; }
.voice-actions button:hover, .voice-actions button[aria-expanded="true"] { background: var(--ui-control); color: var(--ui-primary); }
.voice-actions .voice-apply { color: var(--ui-on-primary); background: var(--ui-primary); border-color: var(--ui-primary); }
.voice-actions button:disabled { opacity: .6; }

</style>
