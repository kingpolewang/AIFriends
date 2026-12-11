<script setup>
import ImageUrlInput from '@/components/common/ImageUrlInput.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { renderBlogMarkdown } from '@/js/utils/blog_markdown.js'
import { insertMarkdown, markdownImage } from '@/js/utils/blog_composer.js'

const props = defineProps({ modelValue: { type: String, default: '' }, disabled: Boolean, draftId: String })
const emit = defineEmits(['update:modelValue', 'outline', 'error', 'save', 'uploading'])
const source = ref(null), preview = ref(null), imageInput = ref(null)
const urlOpen = ref(false), urlBusy = ref(false)
const mode = ref('write'), html = ref(''), renderError = ref(''), uploading = ref(false), uploadProgress = ref(null)
watch([urlBusy, uploading], () => emit('uploading', urlBusy.value || uploading.value))
const tools = [ ['heading','H2','小节标题'], ['bold','B','加粗'], ['italic','I','斜体'], ['quote','引用','引用'],
  ['list','列表','无序列表'], ['link','链接','插入链接'], ['code','代码','代码块'], ['terminal','终端','tmux / Shell 代码'], ['math','公式','LaTeX 公式'] ]
const tabs = [ {id:'write',name:'编辑'}, {id:'split',name:'双栏'}, {id:'preview',name:'预览'} ]
let renderTimer, controller, disposed = false
const empty = computed(() => !props.modelValue.trim())
function render() {
  try {
    html.value = renderBlogMarkdown(props.modelValue)
    renderError.value = ''
    const document = new DOMParser().parseFromString(html.value, 'text/html')
    emit('outline', [...document.querySelectorAll('h1,h2,h3')].map(node => ({ id: node.id, title: node.textContent, level: Number(node.tagName.slice(1)) })))
  } catch { renderError.value = '预览排版失败，正文仍然保留在编辑区。'; emit('outline', []) }
}
watch(() => props.modelValue, () => { clearTimeout(renderTimer); renderTimer = setTimeout(render, 250) }, { immediate: true })
onMounted(() => { if (window.matchMedia('(min-width: 1050px)').matches) mode.value = 'split' })
async function insert(kind) {
  if (props.disabled) return
  if (mode.value === 'preview') { mode.value = 'write'; await nextTick() }
  const editor = source.value
  const result = insertMarkdown(props.modelValue, editor?.selectionStart ?? props.modelValue.length, editor?.selectionEnd ?? props.modelValue.length, kind)
  emit('update:modelValue', result.text)
  await nextTick(); editor?.focus(); editor?.setSelectionRange(result.start, result.end)
}
function keyboard(event) {
  if (!(event.ctrlKey || event.metaKey)) return
  const key = event.key.toLowerCase()
  const kind = { b:'bold', i:'italic', k:'link' }[key]
  if (kind) { event.preventDefault(); void insert(kind) }
  if (key === 's') { event.preventDefault(); emit('save') }
}
async function uploadImage(file) {
  if (!file || uploading.value || props.disabled) return
  if (typeof file === 'string') { await insert(`\n${markdownImage(file)}\n`); return }
  if (!file.type.startsWith('image/') || file.size > 8 * 1024 * 1024) { emit('error', '正文图片须为图片文件，且不超过 8MB'); return }
  uploading.value = true; uploadProgress.value = null
  controller = new AbortController()
  try {
    const form = new FormData(); form.append('file', file); if (props.draftId) form.append('draft_id', props.draftId)
    const { data } = await api.post('/api/blog/upload-image/', form, { signal: controller.signal,
      onUploadProgress: event => { if (event.total) uploadProgress.value = Math.min(100, Math.round(event.loaded / event.total * 100)) } })
    if (disposed) return
    const url = data?.code === 0 && Object.values(data.data?.succMap || {})[0]
    if (!url) throw new Error(data?.error || '图片上传失败')
    const absolute = new URL(url, CONFIG_API.HTTP_URL || window.location.origin).href
    await insert(`\n${markdownImage(absolute, file.name)}\n`)
  } catch (error) { if (!disposed && error.code !== 'ERR_CANCELED') emit('error', error?.response?.data?.error || error.message || '图片上传失败') }
  finally { uploading.value = false; if (imageInput.value) imageInput.value.value = '' }
}
function paste(event) {
  const image = [...(event.clipboardData?.files || [])].find(file => file.type.startsWith('image/'))
  if (image) { event.preventDefault(); void uploadImage(image) }
}
async function scrollToHeading(id) {
  if (mode.value === 'write') mode.value = 'preview'
  await nextTick()
  const heading = [...(preview.value?.querySelectorAll('[id]') || [])].find(node => node.id === id)
  if (heading && preview.value) preview.value.scrollTop += heading.getBoundingClientRect().top - preview.value.getBoundingClientRect().top - 18
}
function followAnchor(event) {
  const link = event.target.closest('a')
  if (link?.getAttribute('href')?.startsWith('#')) { event.preventDefault(); void scrollToHeading(link.getAttribute('href').slice(1)) }
}
defineExpose({ scrollToHeading })
onBeforeUnmount(() => { disposed = true; clearTimeout(renderTimer); controller?.abort(); emit('uploading', false) })
</script>

<template>
  <section class="markdown-composer" aria-label="文章正文编辑器">
    <header class="markdown-tools"><div class="markdown-formatting"><button v-for="[id, text, label] in tools" :key="id" type="button" :title="label" :aria-label="label" :disabled="disabled" @mousedown.prevent @click="insert(id)">{{ text }}</button><button type="button" :disabled="disabled || uploading" @click="imageInput.click()">{{ uploading ? '上传中…' : '图片' }}</button><button type="button" :disabled="disabled || uploading" :aria-expanded="urlOpen" @click="urlOpen = !urlOpen">图片链接</button><input ref="imageInput" type="file" accept="image/*" hidden @change="uploadImage($event.target.files[0])" /></div><div class="markdown-modes" role="group" aria-label="编辑视图"><button v-for="tab in tabs" :key="tab.id" type="button" :aria-pressed="mode === tab.id" @click="mode = tab.id">{{ tab.name }}</button></div></header>
    <div v-if="urlOpen" class="markdown-url-source"><ImageUrlInput :allow-server-import="false" expanded :disabled="disabled || uploading" label="导入正文图片 URL" @busy="urlBusy = $event" @select="uploadImage" /></div>
    <div v-if="uploading" class="markdown-upload-status" role="status">{{ uploadProgress === 100 ? '图片已传输，正在保存…' : `正在上传图片${uploadProgress === null ? '…' : ` ${uploadProgress}%`}` }}<progress v-if="uploadProgress !== null" class="progress progress-primary" :value="uploadProgress" max="100"></progress></div>
    <div class="markdown-panes" :class="'mode-' + mode">
      <div v-show="mode !== 'preview'" class="markdown-source-pane"><div class="markdown-pane-label">MARKDOWN <span>支持 LaTeX · tmux · 表格</span></div><textarea ref="source" :value="modelValue" :disabled="disabled" spellcheck="false" aria-label="博客正文" placeholder="从一个标题、一段经历，或一个值得记录的想法开始…" @input="emit('update:modelValue', $event.target.value)" @keydown="keyboard" @paste="paste"></textarea></div>
      <div v-show="mode !== 'write'" class="markdown-preview-pane"><div class="markdown-pane-label">阅读预览 <span>与博客正文使用相同排版</span></div><div ref="preview" class="markdown-preview blog-markdown" @click="followAnchor"><p v-if="renderError" role="status">{{ renderError }}</p><p v-else-if="empty" class="markdown-empty">文字、公式与代码会在这里呈现。</p><div v-else v-html="html"></div></div></div>
    </div>
    <footer class="markdown-footer"><span>Ctrl / ⌘ + B 加粗 · Ctrl / ⌘ + S 保存草稿</span><span>图片可直接粘贴</span></footer>
  </section>
</template>

<style scoped>
.markdown-url-source { padding: .3rem 1rem; border-bottom: 1px solid var(--ui-border); }
.markdown-composer { border-top: 1px solid var(--ui-border); color: var(--ui-text); }
.markdown-tools { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .65rem; padding: .7rem 1rem; background: var(--ui-control); border-bottom: 1px solid var(--ui-border); }
.markdown-formatting, .markdown-modes { display: flex; align-items: center; flex-wrap: wrap; gap: .2rem; }
.markdown-tools button { min-width: 30px; min-height: 32px; padding: .35rem .55rem; border-radius: .4rem; color: var(--ui-text); font-size: .75rem; }
.markdown-tools button:hover { background: color-mix(in srgb, var(--ui-primary) 10%, var(--ui-surface)); }
.markdown-tools button:focus-visible { outline: 2px solid var(--ui-primary); }
.markdown-tools button:disabled { opacity: .5; cursor: default; }
.markdown-modes { padding: .15rem; border: 1px solid var(--ui-border); border-radius: .5rem; background: var(--ui-surface); }
.markdown-modes button[aria-pressed="true"] { background: var(--ui-primary); color: var(--ui-on-primary); }
.markdown-panes { display: grid; grid-template-columns: minmax(0,1fr); }
.markdown-panes.mode-split { grid-template-columns: minmax(0,1fr) minmax(0,1fr); }
.markdown-source-pane, .markdown-preview-pane { display: flex; flex-direction: column; height: clamp(500px, 66dvh, 850px); min-width: 0; }
.mode-split .markdown-preview-pane { border-left: 1px solid var(--ui-border); }
.markdown-pane-label { display: flex; justify-content: space-between; align-items: center; gap: .5rem; padding: .7rem 1rem; border-bottom: 1px solid var(--ui-border); font-size: .6rem; letter-spacing: .06em; color: var(--ui-muted); }
.markdown-pane-label span { letter-spacing: 0; }
.markdown-composer .markdown-source-pane textarea { flex: 1; width: 100%; min-height: 0; resize: none; border: 0; border-radius: 0; padding: 1.2rem; background: transparent; box-shadow: none; outline: 0; color: var(--ui-text); font: .85rem/1.95 ui-monospace, 'Cascadia Code', Consolas, monospace; tab-size: 2; }
.markdown-source-pane textarea::placeholder { color: var(--ui-muted); }
.markdown-preview { flex: 1; min-height: 0; overflow-y: auto; padding: 1.2rem 1.5rem; font-size: .9rem; }
.markdown-empty { color: var(--ui-muted); padding-top: 1rem; }
.markdown-footer { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .5rem; padding: .65rem 1rem; color: var(--ui-muted); font-size: .62rem; border-top: 1px solid var(--ui-border); }
.markdown-upload-status { display: grid; gap: .5rem; padding: .6rem 1rem; color: var(--ui-primary); font-size: .75rem; border-bottom: 1px solid var(--ui-border); }
@media(max-width: 720px) { .markdown-panes.mode-split { grid-template-columns: minmax(0,1fr); } .mode-split .markdown-preview-pane { border-left: 0; border-top: 1px solid var(--ui-border); } .markdown-tools { padding: .6rem; } .markdown-source-pane, .markdown-preview-pane { height: 480px; } .markdown-pane-label span { display: none; } .markdown-preview { padding: 1rem; } }
</style>
