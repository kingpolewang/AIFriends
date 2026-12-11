<script setup >
import ImageUrlInput from '@/components/common/ImageUrlInput.vue'
import Croppie from 'croppie'
import 'croppie/croppie.css'
import {nextTick, onBeforeUnmount, ref, useTemplateRef, watch} from "vue";
import CameraIcon from "@/views/user/profile/components/icon/CameraIcon.vue";



const props = defineProps(['photo'])
const myPhoto = ref(props.photo)
watch(()=>props.photo,newVal=>{
  myPhoto.value=newVal
})
const fileInputRef=useTemplateRef('file-input-ref')
const croppieRef=useTemplateRef('croppie-ref')
const modalRef=useTemplateRef('modal-ref')
let croppie=null
const urlLoading = ref(false)
function selectRemoteImage(file) { if (typeof file === 'string') { myPhoto.value = file; return } onFileChange({ target: { files: [file], value: '' } }) }
async function openModal(photo){
  modalRef.value.showModal()
  await nextTick()
  if (!croppie){
    croppie = new Croppie(croppieRef.value,{
      viewport:{width:200,height:200,type:'square'},
      boundary:{width:300,height:300},
      enableOrientation:true,
      enforceBoundary:true,
    })
  }
  croppie.bind({
    url:photo
  })
}

async function crop(){
  if (!croppie) return
  myPhoto.value=await croppie.result({
    type:'base64',
    size:'viewport',
  })
  modalRef.value.close()
}
function onFileChange(e){
  const file=e.target.files[0]
  e.target.value=''
  if(!file) return
  const reader=new FileReader()
  reader.onload = ()=>{
    openModal(reader.result)
  }
  reader.readAsDataURL(file)
}
onBeforeUnmount(()=>{
  croppie?.destroy()
})
defineExpose({
  myPhoto,
  urlLoading,
})
</script>

<template>
  <div class="flex justify-center">
    <div class="avatar relative">
      <div v-if="myPhoto" class="w-28 rounded-full">
        <img  :src="myPhoto" alt="">
      </div>
      <div v-else class="w-28 rounded-full bg-base-200"></div>
      <div @click="fileInputRef.click()" class="w-28 h-28 rounded-full bg-black/20 absolute left-0 top-0
        flex justify-center items-center cursor-pointer">
        <CameraIcon/>
      </div>
    </div>
  </div>
  <!-- 用于文件上传的隐藏 input元素    Vue 引用  文件类型 隐藏样式 文件类型限制  事件处理 -->
<input ref="file-input-ref" type="file" class="hidden" accept="image/*" @change="onFileChange">
  <ImageUrlInput @select="selectRemoteImage" @busy="urlLoading = $event" />
  <dialog ref="modal-ref" class="modal">
    <div class="modal-box transition-none">
      <button type="button" @click="modalRef.close()" class="btn btn-sm btn-circle btn-ghost absolute
        right-2 top-2">
        ✕
      </button>
      <div ref="croppie-ref" class="flex flex-col my-4">
      </div>
      <div class="modal-action">
        <button type="button" @click="modalRef.close()" class="btn">取消</button>
        <button type="button" @click="crop" class="btn">确定</button>
      </div>
    </div>
  </dialog>
</template>

<style scoped>

</style>
