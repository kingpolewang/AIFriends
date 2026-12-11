<script setup>
import KeyBoardIcon from "@/components/navbar/icons/KeyBoardIcon.vue";
import {onBeforeUnmount, onMounted, ref} from "vue";
import {MicVAD} from "@ricky0123/vad-web";
import api from "@/js/http/api.js";
import CONFIG_API from "@/js/config/config.js";

//接受来自父组件的
const emit =defineEmits(['close','send','stop','error'])
const isSpeaking=ref(false)
const recognizing = ref(false)
let disposed = false, recognitionRequest = null


//引入语音
let vadInstance = null;
const startRecording = async () => {
  const baseUrl = CONFIG_API.VAD_URL;
  try {
    vadInstance = await MicVAD.new({
      baseAssetPath: baseUrl,
      onSpeechStart: () => {
        isSpeaking.value = true;
        // 调用父组件中的事件，停止检测语音
        emit('stop')
      },
      onSpeechEnd: (audio) => {
        isSpeaking.value = false;
        const pcm16 = float32ToInt16(audio);
        sendToBackend(pcm16);
      },
      ortConfig: (ort) => {
        ort.env.wasm.wasmPaths = baseUrl;
        ort.env.logLevel = "error";
      },
      positiveSpeechThreshold: 0.8,
      negativeSpeechThreshold: 0.65,
      minSpeechFrames: 5,
      redemptionFrames: 5,
    });

    if (disposed) { await vadInstance.destroy(); vadInstance = null; return }
    await vadInstance.start();
  } catch (e) {
    if (!disposed) emit('error', '麦克风暂不可用，请检查录音权限或切换键盘输入')
  }
};
// 将 Float32 转 PCM 16-bit
const float32ToInt16 = (float32Array) => {
  const buffer = new Int16Array(float32Array.length);
  for (let i = 0; i < float32Array.length; i++) {
    let s = Math.max(-1, Math.min(1, float32Array[i]));
    buffer[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return buffer.buffer;
};

const sendToBackend = async (arrayBuffer) => {
  if (disposed) return
  recognitionRequest?.abort(); recognitionRequest = new AbortController(); recognizing.value = true
  // 将音频发送到后端
  const blob = new Blob([arrayBuffer],{type:"audio/pcm"})
  const formData=new FormData()
  formData.append("audio",blob,"voice.pcm")
  try{
    const res=await api.post('/api/friend/message/asr/asr/',formData, { signal: recognitionRequest.signal, timeout: 30000 })
    const data=res.data
    if (!disposed && data.result === 'success'){
      emit('send',null,data.text)
    } else if (!disposed) emit('error', data.result || '语音识别失败，请重试')
  }catch (err){
    if (!disposed && err.code !== 'ERR_CANCELED') emit('error', '语音识别失败，请重试或使用键盘输入')
  } finally { if (!disposed) recognizing.value = false }
};

onMounted(() => {
  startRecording()
})

onBeforeUnmount(() => {
  disposed = true; recognitionRequest?.abort()
  if (vadInstance) {
    vadInstance.destroy()
    vadInstance = null
  }
})

</script>

<template>
  <div class="friend-microphone">
    <div v-if="isSpeaking" class="flex items-center justify-center gap-1 h-6 flex-1">
      <div
        v-for="i in 32" :key="i"
        class="mic-wave-bar animate-wave"
        :style="{ animationDelay: `${i * 0.1}s` }">

      </div>
    </div>
    <div v-else class="w-full text-center">
      {{ recognizing ? '正在识别语音…' : '正在聆听，说出你想说的话' }}
    </div>
    <button type="button" aria-label="切换到键盘输入" @click="emit('close')" class="w-8 h-8 flex justify-center items-center cursor-pointer">
      <KeyBoardIcon/>
    </button>
  </div>
</template>

<style scoped>
.friend-microphone { display: flex; align-items: center; min-height: 90px; padding: 1rem; color: var(--ui-text); background: var(--ui-control); border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .7rem); font-size: .8rem; }
.mic-wave-bar {width:3px;border-radius:3px;background:var(--ui-primary)}
@media(prefers-reduced-motion:reduce){.friend-microphone .animate-wave {animation:none;height:12px}}
.animate-wave {
  height: 4px;
  animation: wave-animation 0.6s ease-in-out infinite alternate;
}

@keyframes wave-animation {
  0% { height: 4px; opacity: 0.3; }
  100% { height: 20px; opacity: 1; }
}
</style>
