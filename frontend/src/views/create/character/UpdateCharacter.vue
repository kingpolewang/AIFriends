<script setup>
import Photo from "@/views/create/character/components/Photo.vue";
import Name from "@/views/create/character/components/Name.vue";
import Profile from "@/views/create/character/components/Profile.vue";
import BackgroundImage from "@/views/create/character/components/BackgroundImage.vue";
import { computed, onMounted, ref, useTemplateRef } from 'vue'
import {base64ToFile} from "@/js/utils/base64_to_file.js";
import api from "@/js/http/api.js";
import {useRoute, useRouter} from "vue-router";
import {useUserStore} from "@/stores/user.js";
import Voice from "@/views/create/character/components/Voice.vue";

const user = useUserStore()
const router = useRouter()
const route = useRoute()
const characterId = route.params.character_id
const character = ref(null)
const voices=ref([])
const curVoiceId=ref(null)
const errorMessage = ref('')
const voiceNotice = ref('')
const voiceError = ref('')
const loading = ref(false)
const saving = ref(false)
const returnToCall = computed(() => {
  const id = route.query.friend_id
  return route.query.voice === 'call' && typeof id === 'string' && /^[1-9]\d*$/.test(id)
    ? { name: 'friend-voice-call', params: { friendId: id } }
    : null
})

const handleVoiceRefresh = (newVoice, synced) => {
  voiceError.value = ''
  voices.value = [newVoice, ...voices.value.filter(voice => voice.id !== newVoice.id)]
  curVoiceId.value = newVoice.id
  if (synced) {
    character.value.voice_id = newVoice.id
    voiceNotice.value = `已同步并应用「${newVoice.name}」`
  } else {
    voiceNotice.value = ''
  }
}

async function loadCharacter() {
  if (loading.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    const res = await api.get('/api/create/character/get_single/', {
      params: { character_id: characterId },
      timeout: 15000,
    })
    const data = res.data
    if (data.result !== 'success') throw new Error(data.result)
    character.value = data.character
    voices.value = data.voices
    curVoiceId.value = data.character.voice_id
  } catch (err) {
    errorMessage.value = err.response?.data?.result || (err.response?.status === 404
      ? '找不到可编辑的角色' : '角色资料加载失败，请重试')
  } finally {
    loading.value = false
  }
}
onMounted(loadCharacter)

const photoRef = useTemplateRef('photo-ref')
const nameRef = useTemplateRef('name-ref')
const profileRef = useTemplateRef('profile-ref')
const backgroundImageRef = useTemplateRef('background-image-ref')
const voiceRef=useTemplateRef('voice-ref')

async function applyVoice(voiceId) {
  if (saving.value || voiceRef.value?.cloning) return
  saving.value = true
  voiceError.value = ''
  voiceNotice.value = ''
  try {
    const { data } = await api.patch('/api/create/character/update/', {
      character_id: Number(characterId), voice_id: voiceId, expected_voice_id: character.value.voice_id,
    }, { timeout: 12000 })
    if (data.result !== 'success' || !data.voice) throw new Error('服务器未返回已保存的音色，请刷新后重试')
    character.value.voice_id = data.voice.id
    curVoiceId.value = data.voice.id
    voices.value = voices.value.map(voice => voice.id === data.voice.id ? data.voice : voice)
    voiceNotice.value = data.voice.has_realtime_voice
      ? `已应用「${data.voice.name}」，下次通话将使用此音色。`
      : `已应用「${data.voice.name}」，请先同步通话音色再发起通话。`
  } catch (err) {
    voiceError.value = err.response?.data?.result || err.message || '应用音色失败，请重试'
  } finally {
    saving.value = false
  }
}

async function handleUpdate() {
  if (saving.value || voiceRef.value?.cloning || photoRef.value?.urlLoading || backgroundImageRef.value?.urlLoading) return
  const photo = photoRef.value.myPhoto
  const name = nameRef.value.myName?.trim()
  const profile = profileRef.value.myProfile?.trim()
  const backgroundImage = backgroundImageRef.value.myBackgroundImage
  const voice=voiceRef.value.myVoice

  errorMessage.value = ''
  if (!photo) {
    errorMessage.value = '头像不能为空'
  } else if (!name) {
    errorMessage.value = '名字不能为空'
  } else if (!profile) {
    errorMessage.value = '角色介绍不能为空'
  } else if (!backgroundImage) {
    errorMessage.value = '聊天背景不能为空'
  } else if (!voice){
    errorMessage.value='音色不能为空'
  }
  else {
    const formData = new FormData()
    formData.append('character_id', characterId)
    formData.append('name', name)
    formData.append('profile', profile)
    if (Number(voice) !== character.value.voice_id) {
      formData.append('voice_id', voice)
      formData.append('expected_voice_id', character.value.voice_id ?? '')
    }

    if (photo !== character.value.photo) {
      formData.append('photo', (base64ToFile(photo, 'photo.png') || photo))
    }

    if (backgroundImage !== character.value.background_image) {
      formData.append('background_image', (base64ToFile(backgroundImage, 'background_image.png') || backgroundImage))
    }

    saving.value = true
    try {
      const res = await api.post('/api/create/character/update/', formData, { timeout: 60000 })
      const data = res.data
      if (data.result === 'success') {
        await router.push(returnToCall.value || (user.isLogin() && user.id ? {
          name: 'user-space-index',
          params: {
            user_id: user.id,
          }
        } : { name: 'homepage-index' }))
      } else {
        errorMessage.value = data.result
      }
    } catch (err) {
      errorMessage.value = err.response?.data?.result || '保存角色失败，请检查网络后重试'
    } finally {
      saving.value = false
    }
  }
}
</script>

<template>
  <div v-if="character" class="flex justify-center">
    <div class="card w-120 bg-base-200 shadow-sm mt-16">
      <div class="card-body">
        <h3 class="text-lg font-bold my-4">更新角色</h3>
        <Photo ref="photo-ref" :photo="character.photo" :aspectRatio="1" />
        <Name ref="name-ref" :name="character.name" />
        <Voice ref="voice-ref" :voices="voices" :curVoiceId="curVoiceId" :character-id="character.id"
          :saved-voice-id="character.voice_id" :open-call-voice="route.query.voice === 'call'" :saving="saving"
          @apply-voice="applyVoice" @refresh="handleVoiceRefresh"/>
        <p v-if="voiceNotice" role="status" class="voice-notice">{{ voiceNotice }}</p>
        <p v-if="voiceError" role="alert" class="voice-error">{{ voiceError }}</p>
        <RouterLink v-if="returnToCall && !saving && !voiceRef?.cloning" :to="returnToCall" class="return-to-call">
          返回语音通话
        </RouterLink>
        <Profile ref="profile-ref" :profile="character.profile" />

        <BackgroundImage
            ref="background-image-ref"
            :backgroundImage="character.background_image"
            :viewportWidth="200"
            :aspectRatio="9/15"
        />
        <!--:viewportWidth="320"-->
        <!-- :aspectRatio="16/9"-->

        <p v-if="errorMessage" class="text-sm text-red-500">{{ errorMessage }}</p>

        <div class="flex justify-center">
          <button @click="handleUpdate" :disabled="saving || voiceRef?.cloning || photoRef?.urlLoading || backgroundImageRef?.urlLoading"
            class="btn btn-neutral w-60 mt-2">保存角色资料</button>
        </div>
      </div>
    </div>
  </div>
  <div v-else class="page-container" role="status">
    <p>{{ loading ? '正在加载角色…' : errorMessage }}</p>
    <button v-if="!loading && errorMessage" type="button" class="btn btn-sm" @click="loadCharacter">重试</button>
  </div>
</template>

<style scoped>
.voice-notice, .return-to-call { color: var(--ui-primary); font-size: .8rem; }
.voice-error { color: var(--ui-text); border-left: 2px solid var(--ui-primary); padding-left: .5rem; font-size: .8rem; }
</style>
