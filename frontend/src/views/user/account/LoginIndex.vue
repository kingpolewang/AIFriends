<script setup lang="ts">

import api from "@/js/http/api";
import { useUserStore } from "@/stores/user";
import {ref} from "vue";
import { useRouter } from "vue-router";

const username=ref('')
const password=ref('')
const errorMessage=ref('')
const user=useUserStore()
const router=useRouter()
const loading=ref(false)

async function handleLogin(){
  if (loading.value) return
  errorMessage.value=''
  if (!username.value.trim()){
    errorMessage.value='用户名不能为空'
  }
  else if (!password.value.trim()){
    errorMessage.value='密码不能为空'
  }else {
    try{
      loading.value=true
      const res=await api.post('/api/user/account/login/',{
        username:username.value,
        password:password.value,
      })
      const data=res.data
      if (data.result==='success'){//赋值

        user.setAccessToken(data.access)
        user.setUserInfo(data)
        await router.push({
          name:'homepage-index'
        })
      }else {
        errorMessage.value=data.result
      }
    }catch (err){
      errorMessage.value=err?.response?.data?.result || '登录请求失败，请检查网络后重试'
    } finally { loading.value=false }
  }
}
</script>

<template>
  <div class="flex justify-center mt-30">
    <form @submit.prevent="handleLogin" class="fieldset bg-base-200 border-base-300 rounded-box w-xs border p-4">
      <label class="label">用户名</label>
      <input v-model="username" type="text" class="input" placeholder="用户名" autocomplete="username" @keyup.enter="handleLogin" />
      <label class="label">密码</label>
      <input v-model="password" type="password" class="input" placeholder="密码" autocomplete="current-password" @keyup.enter="handleLogin" />
      <p v-if="errorMessage" class="text-sm text-red-600 mt-1">{{errorMessage}}</p>
      <button type="submit" class="btn btn-neutral mt-4" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
      <div class="flex justify-end">
        <RouterLink :to="{name:'user-account-register-index'}" class="btn btn-sm btn-ghost text-gray-500">
          注册
        </RouterLink>
      </div>
    </form>
  </div>
</template>

<style scoped>

</style>
