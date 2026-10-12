<script setup >
  import { useUserStore } from '@/stores/user';
  import UserSpaceIcon from "@/components/navbar/icons/UserSpaceIcon.vue";
  import UserProfileIcon from "@/components/navbar/icons/UserProfileIcon.vue";
  import UserLogoutIcon from "@/components/navbar/icons/UserLogoutIcon.vue";
  import api from '@/js/http/api';
  import {useRouter} from "vue-router";

  const user = useUserStore()
  const router=useRouter()
  const fontOptions = [
    { name: 'Noto Sans SC', label: '思源黑体', type: 'Modern Sans', css: "'Noto Sans SC', sans-serif" },
    { name: 'Noto Serif SC', label: '思源宋体', type: 'Editorial Serif', css: "'Noto Serif SC', serif" },
    { name: 'LXGW WenKai', label: '霞鹜文楷', type: 'Humanist Serif', css: "'LXGW WenKai', serif" },
    { name: 'ZCOOL XiaoWei', label: '站酷小薇', type: 'Display Sans', css: "'ZCOOL XiaoWei', sans-serif" },
    { name: 'ZCOOL KuaiLe', label: '站酷快乐体', type: 'Playful Display', css: "'ZCOOL KuaiLe', sans-serif" },
    { name: 'Ma Shan Zheng', label: '马善政', type: 'Calligraphy', css: "'Ma Shan Zheng', cursive" },
    { name: 'Long Cang', label: '龙藏体', type: 'Handwritten', css: "'Long Cang', cursive" },
    { name: 'Liu Jian Mao Cao', label: '刘建毛草', type: 'Brush Script', css: "'Liu Jian Mao Cao', cursive" },
  ]
  function closeMenu() {
    const element = document.activeElement
    if (element && element instanceof HTMLElement) element.blur()
  }
  async function handleLogout(){
    try{
      const res=await api.post('/api/user/account/logout/')
      if (res.data.result==='success'){
        user.logout()
        await router.push({
          name:'homepage-index'
        })
      }
    }catch (err){

    }
  }
  async function changeFont(font) {
    user.setFontFamily(font)
    closeMenu()
    try {
      await api.post('/api/user/profile/update/', { username: user.username, profile: user.profile, theme_style: user.themeStyle, font_family: font })
    } catch { /* 本地字体选择仍然保留 */ }
  }
</script>

<template>
  <div v-if="user.isLogin()" class="dropdown dropdown-end">
    <div tabindex="0" role="button" class="avatar btn btn-circle w-8 h-8 mr-6">
      <div class="w-8 rounded-full">
        <img :src="user.photo" alt="">
      </div>
    </div>
    <ul tabindex="-1" class="dropdown-content menu bg-base-100 rounded-box z-1 w-80 max-h-[78vh] overflow-y-auto p-2 shadow-lg">
      <li>
       <RouterLink @click="closeMenu" :to="{name: 'user-space-index',params: {user_id: user.id}}">
          <div class="avatar">
            <div class="w-10 rounded-full">
              <img :src="user.photo" alt="">
            </div>
          </div>
          <span class="text-base font-bold line-clamp-1 break-all">{{ user.username }}</span>
        </RouterLink>
      </li>
      <li>
        <RouterLink @click="closeMenu" :to="{name:'user-space-index',params: {user_id: user.id}}">
          <UserSpaceIcon/>
          个人空间
        </RouterLink>
      </li>
      <li>
        <RouterLink @click="closeMenu" :to="{name:'user-profile-index'}" class="text-sm font-bold py-3">
          <UserProfileIcon/>
          编辑资料
        </RouterLink>
      </li>
      <li>
        <details>
          <summary class="text-sm font-bold">Font Family / 字体 <span class="ml-auto text-xs opacity-50">当前：{{ user.fontFamily }}</span></summary>
          <ul class="mt-1 p-1 rounded-xl bg-black/10">
            <li v-for="font in fontOptions" :key="font.name">
              <a @click="changeFont(font.name)" class="font-option flex items-center justify-between text-sm" :style="{ fontFamily: font.css }">
                <span><span class="block">{{ font.label }} <small class="font-family-name">{{ font.name }}</small></span><span class="text-[10px] opacity-60">示例文字 Aa 123 · {{ font.type }}</span></span><span v-if="user.fontFamily === font.name" class="text-primary">✓</span>
              </a>
            </li>
          </ul>
        </details>
      </li>
      <li></li>
      <li>
        <a @click="handleLogout" class="text-sm font-bold py-3">
          <UserLogoutIcon/>
          退出登录
        </a>
      </li>
    </ul>
  </div>
</template>

<style scoped>

</style>
