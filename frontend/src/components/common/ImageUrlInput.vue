<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { imageFileFromUrl } from '@/js/utils/image_file.js'

const props = defineProps({ disabled: Boolean, expanded: Boolean, allowServerImport: { type: Boolean, default: true }, label: { type: String, default: '使用图片链接' } })
const emit = defineEmits(['select', 'busy'])
const url = ref(''), busy = ref(false), error = ref(''), preview = ref(''), filename = ref('')
const storageMode = ref(props.allowServerImport ? 'server' : 'external')
function releasePreview() { if (preview.value.startsWith('blob:')) URL.revokeObjectURL(preview.value) }
let controller, disposed = false
async function importImage() {
  if (props.disabled || busy.value || !url.value.trim()) return
  busy.value = true; error.value = ''; emit('busy', true); controller = new AbortController()
  try {
    if (!props.allowServerImport || storageMode.value === 'external') {
      const parsed = new URL(url.value.trim())
      if (!['https:', 'http:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error('请输入有效 HTTP/HTTPS 图片链接')
      releasePreview(); preview.value = parsed.href; filename.value = '外部链接，不保存图片文件'; emit('select', parsed.href)
      return
    }
    const file = await imageFileFromUrl(url.value, { signal: controller.signal })
    if (disposed) return
    releasePreview()
    preview.value = URL.createObjectURL(file); filename.value = file.name
    emit('select', file)
  } catch (problem) {
    if (!disposed && problem.code !== 'ERR_CANCELED') error.value = problem.message || '图片导入失败，请检查链接'
  } finally { if (!disposed) { busy.value = false; emit('busy', false) } }
}
onBeforeUnmount(() => { disposed = true; controller?.abort(); if (busy.value) emit('busy', false); releasePreview() })
</script>

<template>
  <details class="image-url-input" :open="expanded"><summary>{{ label }}</summary><label v-if="allowServerImport" class="image-storage-choice">图片保存方式<select v-model="storageMode" :disabled="disabled || busy"><option value="server">下载图片到本站服务器</option><option value="external">仅保存 URL，浏览器直接加载</option></select></label><div class="image-url-fields"><label><span>图片 URL</span><input v-model="url" type="url" inputmode="url" :disabled="disabled || busy" placeholder="https://example.com/image.jpg" @keydown.enter.prevent="importImage" /></label><button type="button" :disabled="disabled || busy || !url.trim()" @click="importImage">{{ busy ? '导入图片中…' : '导入图片' }}</button></div><p>{{ storageMode === 'server' ? '支持 JPG、PNG、WEBP、GIF，最大 8MB。导入后保存。' : '不占本站图片存储；外站失效或防盗链时可能无法显示。' }}</p><div v-if="preview" class="image-url-preview"><img :src="preview" alt="链接图片预览" referrerpolicy="no-referrer" /><span>{{ filename }} · 等待保存</span></div><div v-if="error" class="image-url-error" role="alert">{{ error }}</div></details>
</template>

<style scoped>
.image-url-input { width: 100%; margin-block: .6rem; color: var(--ui-text); font-family: var(--site-font, sans-serif); }
.image-url-input summary { color: var(--ui-primary); cursor: pointer; font-size: .75rem; padding-block: .3rem; }
.image-storage-choice { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem; font-size: .7rem; margin-top: .5rem; } .image-storage-choice select { background: var(--ui-control); color: var(--ui-text); border: 1px solid var(--ui-border); border-radius: .4rem; padding: .4rem; }
.image-url-fields { display: flex; align-items: flex-end; flex-wrap: wrap; gap: .5rem; padding-top: .5rem; }
.image-url-fields label { flex: 1; min-width: min(100%,180px); display: grid; gap: .35rem; font-size: .65rem; color: var(--ui-muted); }
.image-url-fields input { width: 100%; min-width: 0; border: 1px solid var(--ui-border); border-radius: .5rem; background: var(--ui-control); color: var(--ui-text); padding: .6rem .7rem; font-size: .75rem; outline: 0; }
.image-url-fields button { color: var(--ui-on-primary); background: var(--ui-primary); padding: .6rem .75rem; border-radius: .5rem; font-size: .7rem; }
.image-url-fields button:disabled { opacity: .55; cursor: default; }
.image-url-input p { font-size: .62rem; line-height: 1.8; color: var(--ui-muted); margin-top: .4rem; }
.image-url-error { color: var(--ui-text); border-left: 2px solid var(--ui-primary); padding: .4rem .6rem; background: var(--ui-control); font-size: .7rem; margin-top: .5rem; }
.image-url-preview { display: flex; align-items: center; gap: .6rem; margin-top: .5rem; color: var(--ui-muted); font-size: .65rem; overflow-wrap: anywhere; }
.image-url-preview img { width: 48px; height: 40px; object-fit: contain; border: 1px solid var(--ui-border); border-radius: .35rem; }
.image-url-input :is(input,button):focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
</style>
