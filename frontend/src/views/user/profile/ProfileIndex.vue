<script setup>
import ImageUrlInput from '@/components/common/ImageUrlInput.vue'
import Photo from "@/views/user/profile/components/Photo.vue";
import Username from "@/views/user/profile/components/Username.vue";
import Profile from "@/views/user/profile/components/Profile.vue";
import OAuthBinding from "@/views/user/profile/components/OAuthBinding.vue";
import {useUserStore} from "@/stores/user.js";
import {onBeforeUnmount, ref, useTemplateRef, watch} from "vue";
import {base64ToFile} from "@/js/utils/base64_to_file.js";
import api from "@/js/http/api.js";

const user = useUserStore()

const photoRef = useTemplateRef('photo-ref')
const usernameRef = useTemplateRef('username-ref')
const profileRef = useTemplateRef('profile-ref')
const errorMessage = ref('')
const updating = ref(false)
const backgroundUrlBusy = ref(false)
const themeStyle = ref(user.themeStyle)
const backgroundImage = ref(null)
const backgroundPreview = ref(user.backgroundImage)
const backgroundOpacity = ref(user.backgroundOpacity)
const themes = [
  { id: 1, name: '简约现代', colors: 'from-slate-100 to-slate-300', desc: '干净留白' },
  { id: 2, name: '科技未来', colors: 'from-cyan-300 to-violet-500', desc: '深空霓虹' },
  { id: 3, name: '二次元动漫', colors: 'from-pink-200 to-indigo-300', desc: '樱花梦境' },
  { id: 4, name: '高级商务', colors: 'from-slate-600 to-amber-300', desc: '沉稳质感' },
  { id: 5, name: '自然治愈', colors: 'from-emerald-200 to-lime-400', desc: '温柔自然' },
  { id: 6, name: '复古像素', colors: 'from-lime-300 to-fuchsia-500', desc: '街机时代' },
]
watch(() => user.themeStyle, value => { themeStyle.value = value })
function releaseBackgroundPreview() { if (backgroundPreview.value?.startsWith('blob:')) URL.revokeObjectURL(backgroundPreview.value) }
watch(() => user.backgroundImage, value => { releaseBackgroundPreview(); backgroundPreview.value = value })
watch(() => user.backgroundOpacity, value => { backgroundOpacity.value = value })

function chooseBackground(event) {
  const file = event.target.files?.[0]
  if (!file) return
  if (typeof file === 'string') { releaseBackgroundPreview(); backgroundImage.value = file; backgroundPreview.value = file; return }
  if (!file.type.startsWith('image/') || file.size > 10 * 1024 * 1024) { errorMessage.value = '请选择不超过 10MB 的图片'; return }
  releaseBackgroundPreview()
  backgroundImage.value = file
  backgroundPreview.value = URL.createObjectURL(file)
}
onBeforeUnmount(releaseBackgroundPreview)

async function handleUpdate() {
  if (updating.value || backgroundUrlBusy.value || photoRef.value?.urlLoading) return
  const photo = photoRef.value?.myPhoto
  const username = String(usernameRef.value?.myUsername || '').trim()
  const profile = String(profileRef.value?.myProfile || '').trim()
  const existingPhoto = user.photo?.value ?? user.photo

  errorMessage.value = ''
  if (!photo) {
    errorMessage.value = '头像不能为空'
  } else if (!username) {
    errorMessage.value = '用户名不能为空'
  } else if (!profile) {
    errorMessage.value = '简介不能为空'
  } else {
    updating.value = true
    const formData = new FormData()
    formData.append('username', username)
    formData.append('profile', profile)
    formData.append('theme_style', String(themeStyle.value))
    formData.append('background_opacity', String(backgroundOpacity.value))
    if (backgroundImage.value) formData.append('background_image', backgroundImage.value)
    if (photo !== existingPhoto && typeof photo === 'string' && photo.startsWith('data:')) {
      const photoFile = base64ToFile(photo, 'photo.png')
      if (photoFile) formData.append('photo', photoFile)
    }
    if (photo !== existingPhoto && /^https?:\/\//.test(photo)) formData.append('photo', photo)
    try {
      const res = await api.post('/api/user/profile/update/', formData)
      const data = res.data
      if (data.result === 'success') {
        user.setUserInfo(data)
        backgroundImage.value = null
        errorMessage.value = '资料已更新'
      } else {
        errorMessage.value = data.result
      }
    } catch (err) {
      errorMessage.value = err?.response?.data?.result || '更新失败，请稍后重试'
    } finally {
      updating.value = false
    }
  }
}
</script>

<template>
  <div class="flex justify-center">
    <div class="card w-120 bg-base-200 shadow-sm mt-16">
      <div class="card-body">
        <h3 class="text-lg font-bold my-4">编辑资料</h3>
        <Photo ref="photo-ref" :photo="user.photo" :aspectRatio="1"/>
        <Username ref="username-ref" :username="user.username" />
        <Profile ref="profile-ref" :profile="user.profile" />

        <section class="mt-6">
          <div class="flex items-end justify-between mb-3"><div><h4 class="font-bold">选择个人风格</h4><p class="text-xs opacity-60">主题会应用到整个网站</p></div><span class="badge badge-primary">{{ themes[themeStyle - 1].name }}</span></div>
          <div class="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <button v-for="theme in themes" :key="theme.id" type="button" @click="themeStyle = theme.id" class="rounded-xl p-2 text-left border transition-all" :class="themeStyle === theme.id ? 'border-cyan-300 ring-2 ring-cyan-300/30 bg-cyan-300/10' : 'border-white/10 hover:border-white/30'">
              <span class="block h-10 rounded-lg bg-gradient-to-br" :class="theme.colors"></span><span class="block text-sm font-semibold mt-2">{{ theme.name }}</span><span class="block text-xs opacity-50">{{ theme.desc }}</span>
            </button>
          </div>
        </section>
        <section class="mt-6">
          <h4 class="font-bold mb-1">网站背景图片</h4><p class="text-xs opacity-60 mb-3">可选，支持 JPG、PNG、WEBP，最大 10MB</p>
          <label class="relative block h-32 overflow-hidden rounded-xl border border-dashed border-cyan-300/40 cursor-pointer group">
            <img v-if="backgroundPreview" :src="backgroundPreview" class="w-full h-full object-cover opacity-70 group-hover:opacity-100 transition" /><div v-else class="h-full grid place-items-center opacity-60">点击上传背景图片</div>
            <span class="absolute inset-0 grid place-items-center bg-black/35 opacity-0 group-hover:opacity-100 transition">更换背景</span><input type="file" accept="image/*" class="hidden" @change="chooseBackground" />
          </label>
          <ImageUrlInput :disabled="updating" label="从图片链接导入网站背景" @busy="backgroundUrlBusy = $event" @select="chooseBackground({ target: { files: [$event] } })" />
          <div class="flex items-center gap-3 mt-3"><span class="text-xs opacity-60 whitespace-nowrap">背景透明度</span><input v-model.number="backgroundOpacity" type="range" min="10" max="90" step="5" class="range range-primary range-xs" /><span class="text-xs w-10 text-right">{{ backgroundOpacity }}%</span></div>
        </section>

        <p v-if="errorMessage" class="text-sm text-red-400 mt-4">{{ errorMessage }}</p>

        <div class="flex justify-center">
          <button @click="handleUpdate" :disabled="updating || backgroundUrlBusy || photoRef?.urlLoading" class="btn btn-primary w-60 mt-2"><span v-if="updating" class="loading loading-spinner loading-sm"></span>{{ updating ? '保存中...' : '保存资料' }}</button>
        </div>
        <OAuthBinding provider="gitee" />
        <OAuthBinding provider="qq" />
      </div>
    </div>
  </div>
</template>

<style scoped>

</style>
