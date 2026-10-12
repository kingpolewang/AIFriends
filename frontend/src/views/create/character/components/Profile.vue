<script setup >

import {ref, watch} from "vue";

const props = defineProps(['profile'])
const myProfile = ref(props.profile)
watch(()=>props.profile,newVal=>{
  myProfile.value=newVal
})
defineExpose({
  myProfile
})
</script>

<template>
<fieldset class="fieldset">
  <label class="label text-base">角色介绍</label>
  <textarea v-model="myProfile" rows="7" maxlength="100000" class="textarea w-full" placeholder="介绍角色的身份、性格与喜好，也可以写下你希望 TA 如何与你交流…"></textarea>
</fieldset>
</template>

<style scoped>

</style>
