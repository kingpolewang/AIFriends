<script setup>
import {ref, watch} from "vue";
import VoiceRecorder from "@/views/create/character/components/voicerecorder/VoiceRecorder.vue";

const props = defineProps({
  voices: { type: Array, default: () => [] },
  curVoiceId: { type: [Number, String], default: null },
})
const emit = defineEmits(["refresh"])
const myVoice =ref(props.curVoiceId)
watch(()=>props.curVoiceId,newVal=>{
  myVoice.value=newVal
})

const handleNewVoice = (voice) => {
  myVoice.value = voice.id
  // 通知父组件刷新列表
  emit("refresh", voice)
}

defineExpose({
  myVoice
})
</script>

<template>
  <fieldset class="voice-fieldset">
    <div class="voice-fieldset__label">
      <div>
        <label for="character-voice">角色音色</label>
        <p>选择已有音色，或在下方创建一个新的专属声音</p>
      </div>
      <span v-if="voices?.length">{{ voices.length }} 个可用</span>
    </div>
    <select id="character-voice" v-model="myVoice" class="voice-select">
      <option v-if="!voices?.length" :value="null" disabled>暂无音色，请先创建</option>
      <option
          v-for="voice in voices"
          :id="voice.id"
          :value="voice.id"
      >{{voice.name}}</option>
    </select>
    <VoiceRecorder @success="handleNewVoice" />
  </fieldset>
</template>

<style scoped>
.voice-fieldset { display: grid; gap: .65rem; margin: 1rem 0 0; padding: 0; border: 0; }
.voice-fieldset__label { display: flex; align-items: flex-start; justify-content: space-between; gap: .75rem; }
.voice-fieldset__label label { color: var(--ui-text, #eef2ff); font-size: .92rem; font-weight: 700; }
.voice-fieldset__label p { margin: .2rem 0 0; color: var(--ui-muted, #aeb9d2); font-size: .75rem; }
.voice-fieldset__label span { white-space: nowrap; border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: 99px; padding: .22rem .5rem; color: var(--ui-muted, #aeb9d2); font-size: .68rem; }
.voice-select { width: 100%; border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: .65rem; padding: .65rem .75rem; outline: none; background: var(--ui-control, rgba(8,14,34,.72)); color: var(--ui-text, #eef2ff); }
.voice-select:focus { border-color: var(--ui-primary, #8da0ff); }

</style>
