<script setup lang="ts">

import Photo from "@/views/create/character/components/Photo.vue";
import Name from "@/views/create/character/components/Name.vue";
import Profile from "@/views/create/character/components/Profile.vue";
import BackgroundImage from "@/views/create/character/components/BackgroundImage.vue";
import {onMounted, ref, useTemplateRef} from "vue";
import { useUploadProgress } from '@/js/utils/upload_progress.js'
import {base64ToFile} from "@/js/utils/base64_to_file.js";

import {useUserStore} from '@/stores/user'
import {useRouter, onBeforeRouteLeave} from "vue-router";
import api from "@/js/http/api"
import Voice from "@/views/create/character/components/Voice.vue";

const photoRef = useTemplateRef('photo-ref')
const nameRef = useTemplateRef('name-ref')
const profileRef = useTemplateRef('profile-ref')
const backgroundImageRef = useTemplateRef('background-image-ref')
const voiceRef=useTemplateRef('voice-ref')
const errorMessage = ref('')
const submitting = ref(false)
const loadingVoices = ref(true)
const transfer = useUploadProgress()
const user= useUserStore()
const router = useRouter()

const voices = ref([])
const curVoiceId=ref(null)
onBeforeRouteLeave(() => {
  if (submitting.value) { errorMessage.value = '正在保存角色，请稍候再切换页面'; return false }
})

const handleVoiceRefresh = (newVoice) => {
  voices.value.unshift(newVoice)
  curVoiceId.value = newVoice.id
}

onMounted(async ()=>{
  try{
    const res=await api.get('/api/create/character/voice/get_list/',{})
    const data=res.data
    if (data.result==='success'){
      voices.value=data.voices
      curVoiceId.value = (data.voices.find(voice => voice.has_realtime_voice) || data.voices[0])?.id ?? null
    }
  }catch (err){
    errorMessage.value = '音色列表加载失败，请刷新页面重试'
  } finally { loadingVoices.value = false }
})

async function handleCreate(){
  if (submitting.value || voiceRef.value?.cloning || photoRef.value?.urlLoading || backgroundImageRef.value?.urlLoading) return
  const photo =photoRef.value.myPhoto
  const name = nameRef.value.myName
  const profile =profileRef.value.myProfile
  const backgroundImage = backgroundImageRef.value.myBackgroundImage
  const voice=voiceRef.value.myVoice
  errorMessage.value=''
  if (!photo){
    errorMessage.value='头像不能为空'
  }else if (!name){
    errorMessage.value='名字不能为空'
  }else if (!voice){
    errorMessage.value='音色不能为空'
  }else if (!profile){
    errorMessage.value='角色介绍不能为空'
  }else if (!backgroundImage){
    errorMessage.value='聊天背景不能为空'
  }else {
    submitting.value = true
    transfer.reset()
    try {
    const formData = new FormData()
    formData.append('name',name)
    formData.append('profile',profile)
    formData.append('photo',(base64ToFile(photo, 'photo.png') || photo))
    formData.append('voice_id', voice)
    formData.append('background_image',(base64ToFile(backgroundImage, 'background_image.png') || backgroundImage))
      const res = await api.post('/api/create/character/create/',formData, {
        timeout: 600000,
        onUploadProgress: transfer.onProgress,
      })
      const data = res.data
      if (data.result === 'success'){
        submitting.value = false
        await router.push(user.isLogin() ? {
          name:'user-space-index',
          params:{
            user_id:user.id
          }
        } : { name: 'homepage-index' })
      }else {
        errorMessage.value=data.result
      }
    }catch (err){
      errorMessage.value = err?.response?.data?.result || '创建失败，请检查网络并重试'
    } finally { submitting.value = false }
  }
}
</script>

<template>
  <main class="page-container creator-page">
    <header class="creator-hero">
      <div class="creator-hero-copy"><span class="creator-eyebrow">角色创作工坊</span><h1>让想象，拥有自己的声音。</h1><p>为你的 AI 好友设计形象、性格与音色，开启一段新的故事。</p><div class="creator-tags"><span>形象设计</span><span>个性设定</span><span>专属声音</span></div></div>
      <svg class="creator-art" viewBox="0 0 320 220" aria-hidden="true"><circle cx="160" cy="105" r="82" fill="currentColor" opacity=".08"/><path d="M78 181 Q160 220 242 181 L230 151 Q216 128 189 124 L131 124 Q104 128 90 151Z" fill="currentColor" opacity=".25"/><path d="M111 58 Q154 10 207 58 L215 108 Q210 149 178 153 L137 144 Q105 132 103 99Z" fill="currentColor" opacity=".65"/><ellipse cx="160" cy="96" rx="43" ry="48" fill="var(--ui-control)"/><path d="M111 87 L139 40 Q193 28 210 82 L186 75 L173 52 L160 79 L130 76Z" fill="currentColor"/><path d="M138 103 q7 -6 13 0 M172 103 q7 -6 13 0 M153 124 q7 5 14 0" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/><path d="M41 39 l5 13 13 5 -13 5 -5 13 -5 -13 -13 -5 13 -5Z M263 92 l4 10 10 4 -10 4 -4 10 -4 -10 -10 -4 10 -4Z" fill="currentColor" opacity=".6"/></svg>
    </header>
    <div class="creator-layout">
      <form class="creator-form" @submit.prevent="handleCreate">
        <fieldset :disabled="submitting" class="creator-fields">
          <section class="creator-section"><div class="creator-section-heading"><span>01</span><div><h2>形象与名字</h2><p>选择一张头像，为角色起一个好记的名字。</p></div></div><div class="creator-identity"><Photo ref="photo-ref" :aspectRatio="1"/><Name ref="name-ref"/></div></section>
          <section class="creator-section"><div class="creator-section-heading"><span>02</span><div><h2>性格与故事</h2><p>描述角色的性格、经历、说话方式和相处习惯。</p></div></div><Profile ref="profile-ref"/></section>
          <section class="creator-section"><div class="creator-section-heading"><span>03</span><div><h2>声音与氛围</h2><p>选择音色，上传喜欢的聊天背景。</p></div></div><p v-if="loadingVoices" class="creator-loading" role="status"><span class="loading loading-spinner loading-xs"></span>正在加载音色…</p><Voice ref="voice-ref" :voices="voices" :curVoiceId="curVoiceId" :saving="submitting" @refresh="handleVoiceRefresh"/><BackgroundImage ref="background-image-ref" :viewportWidth="200" :aspectRatio="9/15"/></section>
        </fieldset>
        <div class="creator-submit"><p v-if="errorMessage" class="creator-error" role="alert">{{ errorMessage }}</p><div v-if="submitting" class="transfer-status" role="status" aria-live="polite"><strong>{{ transfer.processing.value ? '正在保存角色…' : '正在上传角色图片…' }} {{ transfer.percent.value }}%</strong><progress class="progress progress-primary w-full" :value="transfer.percent.value" max="100"></progress><small>{{ transfer.summary.value }} {{ transfer.remaining.value }}</small></div><button type="submit" class="btn btn-primary" :disabled="submitting || loadingVoices || voiceRef?.cloning || photoRef?.urlLoading || backgroundImageRef?.urlLoading"><span v-if="submitting" class="loading loading-spinner loading-sm"></span>{{ submitting ? '创建中…' : '创建我的 AI 好友 →' }}</button></div>
      </form>
      <aside class="creator-guide"><div class="creator-guide-card"><span class="creator-eyebrow">灵感笔记</span><h2>一个鲜活的角色，<br/>从细节开始。</h2><p>比起“温柔”，试着描述“耐心听完你的话，再轻轻给出建议”。具体的设定能让对话更自然。</p><div class="creator-tip"><span>✦</span><div><strong>写出独特性格</strong><p>补充语气、爱好和常用表达。</p></div></div><div class="creator-tip"><span>♫</span><div><strong>试听再选择声音</strong><p>克隆前试听录音，清晰的人声效果更好。</p></div></div><div class="creator-tip"><span>▧</span><div><strong>营造聊天氛围</strong><p>竖版图片适合移动端的聊天背景。</p></div></div></div></aside>
    </div>
  </main>
</template>

<style scoped>

</style>
