<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import api from '@/js/http/api'
import { useUserStore } from '@/stores/user.js'
import { useUploadProgress } from '@/js/utils/upload_progress.js'

const user = useUserStore()
const emit = defineEmits(['success'])
const fileInput = ref(null)
const selectedFile = ref(null)
const previewUrl = ref('')
const recording = ref(false)
const elapsed = ref(0)
const uploading = ref(false)
const transfer = useUploadProgress()
const errorMessage = ref('')
const successVoice = ref(null)
const voiceName = ref((user.username || '我的') + '音色')

let mediaRecorder = null
let mediaStream = null
let chunks = []
let recordTimer = null
let disposed = false

const hasAudio = computed(() => Boolean(selectedFile.value))
const elapsedText = computed(() => '00:' + String(elapsed.value).padStart(2, '0'))
const fileSizeText = computed(() => {
  if (!selectedFile.value) return ''
  const size = selectedFile.value.size
  return size > 1024 * 1024 ? (size / 1024 / 1024).toFixed(1) + ' MB' : Math.max(1, Math.round(size / 1024)) + ' KB'
})

function clearPreviewUrl() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
}

function resetSelection() {
  clearPreviewUrl()
  selectedFile.value = null
  successVoice.value = null
  if (fileInput.value) fileInput.value.value = ''
}

function setAudioFile(file) {
  if (uploading.value || recording.value) return
  errorMessage.value = ''
  if (!file) return
  if (!file.type.startsWith('audio/') && !/\.(mp3|wav|ogg|oga|m4a|aac|flac|webm|mp4)$/i.test(file.name)) {
    errorMessage.value = '请选择音频文件（MP3、WAV、M4A、OGG、AAC、FLAC 或 WEBM）'
    return
  }
  if (file.size > 20 * 1024 * 1024) {
    errorMessage.value = '音频文件不能超过 20MB'
    return
  }
  clearPreviewUrl()
  selectedFile.value = file
  previewUrl.value = URL.createObjectURL(file)
  successVoice.value = null
}

function onFileChange(event) {
  setAudioFile(event.target.files?.[0])
}

function onDrop(event) {
  setAudioFile(event.dataTransfer?.files?.[0])
}

function chooseFile() {
  fileInput.value?.click()
}

function supportedMimeType() {
  const options = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4']
  return options.find((type) => window.MediaRecorder?.isTypeSupported?.(type)) || ''
}

async function startRecord() {
  errorMessage.value = ''
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    errorMessage.value = '当前浏览器不支持录音，请改用上传音频文件'
    return
  }
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
    const mimeType = supportedMimeType()
    mediaRecorder = new MediaRecorder(mediaStream, mimeType ? { mimeType } : undefined)
    chunks = []
    mediaRecorder.ondataavailable = (event) => {
      if (event.data?.size) chunks.push(event.data)
    }
    mediaRecorder.onstop = () => {
      if (disposed) { releaseRecorder(); return }
      const type = mediaRecorder?.mimeType || mimeType || 'audio/webm'
      const extension = type.includes('mp4') ? 'm4a' : 'webm'
      releaseRecorder()
      setAudioFile(new File([new Blob(chunks, { type })], 'recording.' + extension, { type }))
    }
    mediaRecorder.start(250)
    recording.value = true
    elapsed.value = 0
    recordTimer = window.setInterval(() => {
      elapsed.value += 1
      if (elapsed.value >= 30) stopRecord()
    }, 1000)
  } catch (error) {
    releaseRecorder()
    errorMessage.value = error?.name === 'NotAllowedError' ? '请允许浏览器使用麦克风后再试' : '无法打开麦克风，请检查设备设置'
  }
}

function releaseRecorder() {
  if (recordTimer) window.clearInterval(recordTimer)
  recordTimer = null
  mediaStream?.getTracks?.().forEach((track) => track.stop())
  mediaStream = null
  recording.value = false
}

function stopRecord() {
  if (recordTimer) window.clearInterval(recordTimer)
  recordTimer = null
  if (mediaRecorder && recording.value) mediaRecorder.stop()
  else releaseRecorder()
}

async function upload() {
  if (!selectedFile.value || uploading.value) return
  if (selectedFile.value.size < 32 * 1024) {
    errorMessage.value = '录音内容太短，请至少录制几秒清晰的人声'
    return
  }
  errorMessage.value = ''
  uploading.value = true
  transfer.reset(selectedFile.value.size)
  const formData = new FormData()
  formData.append('audio', selectedFile.value, selectedFile.value.name)
  formData.append('name', voiceName.value.trim() || ((user.username || '我的') + '音色'))
  try {
    const response = await api.post('/api/create/character/voice/clone_voice/', formData, {
      timeout: 210000,
      onUploadProgress: transfer.onProgress,
    })
    if (response.data?.result !== 'success') throw new Error(response.data?.result || '音色生成失败')
    successVoice.value = response.data.voice
    emit('success', response.data.voice)
  } catch (error) {
    errorMessage.value = error?.response?.data?.result || error?.message || '音色生成失败，请稍后重试'
  } finally {
    uploading.value = false
  }
}

onBeforeUnmount(() => {
  disposed = true
  if (recording.value) stopRecord()
  clearPreviewUrl()
})
</script>

<template>
  <section class="voice-cloner" aria-labelledby="voice-cloner-title">
    <div class="voice-cloner__heading">
      <div>
        <p class="voice-cloner__eyebrow">VOICE LAB · COSYVOICE</p>
        <h4 id="voice-cloner-title">创建专属音色</h4>
        <p>上传或录制一段干净、连续的人声，建议 6–30 秒。</p>
      </div>
      <span class="voice-cloner__badge">{{ recording ? elapsedText : '≤ 20MB' }}</span>
    </div>

    <div class="voice-cloner__dropzone" :class="{ 'is-recording': recording, 'has-file': hasAudio }" @dragover.prevent @drop.prevent="onDrop">
      <input ref="fileInput" type="file" accept="audio/*,.m4a,.flac,.webm" hidden @change="onFileChange" />
      <template v-if="recording">
        <div class="voice-cloner__pulse"><span></span><span></span><span></span><span></span></div>
        <strong>正在录音 {{ elapsedText }}</strong>
        <small>请保持距离稳定，最多录制 30 秒</small>
        <button type="button" class="voice-cloner__button voice-cloner__button--danger" @click="stopRecord">结束录音</button>
      </template>
      <template v-else-if="hasAudio">
        <div class="voice-cloner__file-icon">♫</div>
        <strong>{{ selectedFile.name }}</strong>
        <small>{{ fileSizeText }} · 已准备好试听</small>
        <audio :src="previewUrl" controls preload="metadata" />
        <button type="button" class="voice-cloner__link" :disabled="uploading" @click="chooseFile">更换文件</button>
      </template>
      <template v-else>
        <div class="voice-cloner__upload-icon">↑</div>
        <strong>拖入声音文件，或点击选择</strong>
        <small>支持 MP3、WAV、M4A、OGG、AAC、FLAC、WEBM</small>
        <div class="voice-cloner__actions">
          <button type="button" class="voice-cloner__button voice-cloner__button--primary" @click="chooseFile">选择音频</button>
          <button type="button" class="voice-cloner__button" @click="startRecord">开始录音</button>
        </div>
      </template>
    </div>

    <div v-if="hasAudio && !successVoice" class="voice-cloner__form">
      <label for="voice-name">音色名称</label>
      <input id="voice-name" v-model="voiceName" maxlength="40" placeholder="例如：温柔旁白" />
      <button type="button" class="voice-cloner__submit" :disabled="uploading" @click="upload">
        <span v-if="uploading">{{ transfer.processing.value ? '音色生成中…' : '正在上传 ' + transfer.percent.value + '%' }}</span>
        <span v-else>上传并生成音色</span>
      </button>
      <div v-if="uploading" class="voice-cloner__progress"><span :style="{ width: transfer.percent.value + '%' }"></span></div>
      <small v-if="uploading" class="voice-cloner__transfer" role="status">{{ transfer.processing.value ? '录音已上传，正在等待音色服务生成结果…' : transfer.summary.value + ' · ' + transfer.remaining.value }}</small>
    </div>

    <div v-if="successVoice" class="voice-cloner__success">
      <span>✓</span>
      <div><strong>音色已生成</strong><small>{{ successVoice.name }} 已加入音色列表，可直接选择。</small></div>
      <button type="button" class="voice-cloner__link" @click="resetSelection">再创建一个</button>
    </div>
    <p v-if="errorMessage" class="voice-cloner__error" role="alert">{{ errorMessage }}</p>
  </section>
</template>

<style scoped>
.voice-cloner { margin-top: 1rem; padding: 1rem; border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: var(--ui-radius, 1rem); background: color-mix(in srgb, var(--ui-surface, #121c3e) 78%, transparent); color: var(--ui-text, #eef2ff); }
.voice-cloner__heading { display: flex; align-items: flex-start; justify-content: space-between; gap: .75rem; margin-bottom: .9rem; }
.voice-cloner__eyebrow { margin: 0 0 .2rem; color: var(--ui-primary, #8da0ff); font-size: .65rem; font-weight: 800; letter-spacing: .14em; }
.voice-cloner h4 { margin: 0; font-size: 1rem; }
.voice-cloner__heading p:last-child { margin: .25rem 0 0; color: var(--ui-muted, #aeb9d2); font-size: .78rem; }
.voice-cloner__badge { white-space: nowrap; border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: 99px; padding: .25rem .55rem; color: var(--ui-muted, #aeb9d2); font-size: .7rem; }
.voice-cloner__dropzone { display: flex; min-height: 12rem; flex-direction: column; align-items: center; justify-content: center; gap: .45rem; border: 1px dashed color-mix(in srgb, var(--ui-primary, #8da0ff) 55%, transparent); border-radius: calc(var(--ui-radius, 1rem) - .25rem); padding: 1.2rem; text-align: center; background: color-mix(in srgb, var(--ui-control, #080e22) 55%, transparent); transition: border-color .2s, background .2s, transform .2s; }
.voice-cloner__dropzone:hover, .voice-cloner__dropzone.has-file { border-color: var(--ui-primary, #8da0ff); background: color-mix(in srgb, var(--ui-primary, #8da0ff) 9%, transparent); }
.voice-cloner__dropzone.is-recording { border-color: #fb7185; background: rgba(251,113,133,.08); }
.voice-cloner__dropzone strong { max-width: 100%; overflow: hidden; text-overflow: ellipsis; font-size: .86rem; }
.voice-cloner__dropzone small { color: var(--ui-muted, #aeb9d2); font-size: .72rem; }
.voice-cloner__dropzone audio { width: min(100%, 19rem); height: 2rem; margin: .35rem 0; }
.voice-cloner__upload-icon, .voice-cloner__file-icon { display: grid; width: 2.8rem; height: 2.8rem; place-items: center; border-radius: 50%; background: color-mix(in srgb, var(--ui-primary, #8da0ff) 18%, transparent); color: var(--ui-primary, #8da0ff); font-size: 1.5rem; font-weight: 800; }
.voice-cloner__file-icon { font-size: 1.3rem; }
.voice-cloner__actions { display: flex; flex-wrap: wrap; justify-content: center; gap: .5rem; margin-top: .35rem; }
.voice-cloner__button, .voice-cloner__submit { border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: .65rem; padding: .5rem .8rem; background: var(--ui-control, rgba(8,14,34,.72)); color: var(--ui-text, #eef2ff); cursor: pointer; font-size: .78rem; transition: transform .2s, border-color .2s, background .2s; }
.voice-cloner__button:hover, .voice-cloner__submit:hover { transform: translateY(-1px); border-color: var(--ui-primary, #8da0ff); }
.voice-cloner__button--primary, .voice-cloner__submit { border-color: transparent; background: var(--ui-primary, #6475d8); color: var(--ui-on-primary, #fff); }
.voice-cloner__button--danger { margin-top: .3rem; border-color: transparent; background: #be123c; color: #fff; }
.voice-cloner__form { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: .55rem; margin-top: .85rem; }
.voice-cloner__form label { color: var(--ui-muted, #aeb9d2); font-size: .75rem; }
.voice-cloner__form input { min-width: 0; border: 1px solid var(--ui-border, rgba(153,172,255,.2)); border-radius: .55rem; padding: .52rem .65rem; outline: none; background: var(--ui-control, rgba(8,14,34,.72)); color: var(--ui-text, #eef2ff); }
.voice-cloner__form input:focus { border-color: var(--ui-primary, #8da0ff); }
.voice-cloner__progress { grid-column: 1 / -1; height: .25rem; overflow: hidden; border-radius: 99px; background: color-mix(in srgb, var(--ui-primary, #8da0ff) 16%, transparent); }
.voice-cloner__progress span { display: block; height: 100%; border-radius: inherit; background: var(--ui-primary, #8da0ff); transition: width .2s; }
.voice-cloner__transfer { grid-column: 1 / -1; color: var(--ui-muted); }
.voice-cloner__link { border: 0; background: transparent; color: var(--ui-primary, #8da0ff); cursor: pointer; font-size: .75rem; }
.voice-cloner__error { margin: .7rem 0 0; color: #fb7185; font-size: .78rem; }
.voice-cloner__success { display: flex; align-items: center; gap: .65rem; margin-top: .8rem; border-radius: .7rem; padding: .7rem; background: rgba(34,197,94,.1); color: #86efac; }
.voice-cloner__success > span { font-size: 1.15rem; }
.voice-cloner__success div { display: grid; flex: 1; gap: .1rem; }
.voice-cloner__success small { color: var(--ui-muted, #aeb9d2); font-size: .72rem; }
.voice-cloner__pulse { display: flex; align-items: center; gap: .2rem; height: 2.8rem; }
.voice-cloner__pulse span { width: .28rem; height: 1rem; border-radius: 99px; background: #fb7185; animation: voice-wave .8s ease-in-out infinite alternate; }
.voice-cloner__pulse span:nth-child(2) { animation-delay: .15s; height: 1.8rem; }
.voice-cloner__pulse span:nth-child(3) { animation-delay: .3s; height: 2.4rem; }
.voice-cloner__pulse span:nth-child(4) { animation-delay: .45s; height: 1.4rem; }
@keyframes voice-wave { to { transform: scaleY(.45); opacity: .55; } }
@media (max-width: 520px) { .voice-cloner__form { grid-template-columns: 1fr; } .voice-cloner__submit { width: 100%; } }
</style>
