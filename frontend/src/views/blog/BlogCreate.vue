<script setup>
import CollapsiblePanel from '@/components/common/CollapsiblePanel.vue'
import ImageUrlInput from '@/components/common/ImageUrlInput.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/js/http/api.js'
import { useUserStore } from '@/stores/user.js'
import MarkdownComposer from '@/components/blog/MarkdownComposer.vue'
import { addBlogTags, parseBlogDraft } from '@/js/utils/blog_composer.js'

const router = useRouter(), user = useUserStore()
const draftId = ref(crypto.randomUUID())
const title = ref(''), content = ref(''), tags = ref([]), tagInput = ref('')
const isPublic = ref(true), coverUrlBusy = ref(false)
const cover = ref(null), coverPreview = ref(''), coverInput = ref(null), restoredCoverName = ref('')
const submitting = ref(false), uploadProgress = ref(null), uploadingImage = ref(false)
const error = ref(''), draftStatus = ref('草稿仅保存在当前浏览器'), outline = ref([]), editor = ref(null), focused = ref(false)
let saveTimer, mounted = false, published = false, disposed = false
const draftKey = computed(() => Number(user.id) > 0 ? `blog-compose-draft:${user.id}` : '')
const characterCount = computed(() => content.value.replace(/\s/g, '').length)
const readingMinutes = computed(() => Math.max(1, Math.ceil(characterCount.value / 500)))
const hasDraft = computed(() => Boolean(title.value.trim() || content.value.trim() || tags.value.length || cover.value || !isPublic.value))
const ready = computed(() => title.value.trim() && content.value.trim() && !submitting.value && !uploadingImage.value && !coverUrlBusy.value)

function saveDraft() {
  clearTimeout(saveTimer)
  if (published || !draftKey.value || disposed) return false
  if (content.value.length > 2000000) { draftStatus.value = '正文过长，请导出 Markdown 备份'; return false }
  try {
    if (!hasDraft.value) { localStorage.removeItem(draftKey.value); draftStatus.value = '草稿仅保存在当前浏览器'; return true }
    const updatedAt = Date.now()
    localStorage.setItem(draftKey.value, JSON.stringify({ title: title.value, content: content.value, tags: tags.value,
      updatedAt, draftId: draftId.value, coverUrl: typeof cover.value === 'string' ? cover.value : '', coverName: cover.value?.name || restoredCoverName.value, isPublic: isPublic.value }))
    draftStatus.value = `已保存至本机 · ${new Date(updatedAt).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}`
    return true
  } catch { draftStatus.value = '本地保存失败，请导出 Markdown 备份'; return false }
}
function restoreDraft() {
  if (!draftKey.value) return
  try {
    const draft = parseBlogDraft(localStorage.getItem(draftKey.value))
    if (!draft || hasDraft.value) return
    title.value = draft.title; content.value = draft.content; tags.value = draft.tags; restoredCoverName.value = draft.coverName
    isPublic.value = draft.isPublic
    if (draft.draftId) draftId.value = draft.draftId
    if (draft.coverUrl) { cover.value = draft.coverUrl; coverPreview.value = draft.coverUrl }
    draftStatus.value = '已恢复本机草稿'
  } catch { draftStatus.value = '无法读取本机草稿，可正常继续写作' }
}
watch([title, content, tags, cover, isPublic], () => {
  if (!mounted || published) return
  draftStatus.value = '正在保存…'; clearTimeout(saveTimer); saveTimer = setTimeout(saveDraft, 800)
}, { deep: true })
watch(draftKey, () => { if (mounted && !hasDraft.value) restoreDraft() })
function addTags() {
  try { tags.value = addBlogTags(tags.value, tagInput.value); tagInput.value = ''; error.value = '' }
  catch (problem) { error.value = problem.message }
}
function tagKey(event) {
  if (['Enter', ',', '，', ';', '；'].includes(event.key)) { event.preventDefault(); addTags() }
}
function selectCover(event) {
  const file = event.target.files?.[0]
  if (!file) return
  if (typeof file === 'string') { removeCover(); cover.value = file; coverPreview.value = file; return }
  if (!file.type.startsWith('image/') || file.size > 10 * 1024 * 1024) { error.value = '封面须为图片文件，且不超过 10MB'; event.target.value = ''; return }
  if (coverPreview.value?.startsWith('blob:')) URL.revokeObjectURL(coverPreview.value)
  cover.value = file; coverPreview.value = URL.createObjectURL(file); restoredCoverName.value = ''; error.value = ''
}
function removeCover() {
  if (coverPreview.value?.startsWith('blob:')) URL.revokeObjectURL(coverPreview.value)
  cover.value = null; coverPreview.value = ''; restoredCoverName.value = ''
  if (coverInput.value) coverInput.value.value = ''
  saveDraft()
}
function exportMarkdown() {
  const blob = new Blob([`${title.value.trim() ? `# ${title.value.trim()}\n\n` : ''}${content.value}`], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob), anchor = document.createElement('a')
  anchor.href = url; anchor.download = `${(title.value.trim() || '未命名文章').replace(/[\\/:*?"<>|]/g, '_').slice(0, 70)}.md`
  anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
}
function beforeUnload(event) {
  if (hasDraft.value && !published && !saveDraft()) { event.preventDefault(); event.returnValue = '' }
}
async function submit() {
  if (submitting.value || uploadingImage.value || coverUrlBusy.value) return
  if (!title.value.trim() || !content.value.trim()) { error.value = '请填写文章标题和正文后再发布'; return }
  if (tagInput.value.trim()) { addTags(); if (tagInput.value.trim()) return }
  error.value = ''; submitting.value = true; uploadProgress.value = null; saveDraft()
  const form = new FormData()
  form.append('title', title.value.trim()); form.append('content', content.value)
  form.append('draft_id', draftId.value)
  form.append('is_public', String(isPublic.value))
  tags.value.forEach(tag => form.append('tags', tag))
  if (cover.value) form.append('cover_photo', cover.value)
  try {
    const { data } = await api.post('/api/blog/create/', form, { onUploadProgress: event => {
      if (event.total) uploadProgress.value = Math.min(100, Math.round(event.loaded / event.total * 100))
    } })
    if (data?.result !== 'success') throw new Error(data?.result || '发布失败，请重试')
    published = true; clearTimeout(saveTimer)
    try { if (draftKey.value) localStorage.removeItem(draftKey.value) } catch { /* successful publication remains successful */ }
    await router.push(data.blog_id ? { name: 'blog-detail', params: { blog_id: data.blog_id } } : { name: 'blog-index' })
  } catch (problem) { error.value = problem?.response?.data?.result || problem.message || '发布失败，正文与草稿已保留' }
  finally { submitting.value = false }
}
onMounted(() => { restoreDraft(); mounted = true; window.addEventListener('beforeunload', beforeUnload) })
onBeforeUnmount(() => {
  clearTimeout(saveTimer); if (!published) saveDraft(); disposed = true
  window.removeEventListener('beforeunload', beforeUnload)
  if (coverPreview.value?.startsWith('blob:')) URL.revokeObjectURL(coverPreview.value)
})
</script>

<template>
  <div class="page-container blog-compose-page" :class="{ 'is-focused': focused }">
    <header class="blog-compose-header"><div><RouterLink :to="{ name: 'blog-index' }" class="blog-compose-back">← 博客广场</RouterLink><h1>创作一篇好文章</h1><p>记录想法，整理知识，让内容自己说话。</p></div><div class="blog-compose-actions"><span class="blog-draft-state" role="status">{{ draftStatus }}</span><button type="button" class="btn btn-primary btn-sm" :disabled="submitting || uploadingImage || coverUrlBusy" @click="submit">{{ submitting ? '正在发布…' : '发布文章' }}</button></div></header>
    <div v-if="error" class="blog-compose-error" role="alert"><span>{{ error }}</span><button type="button" aria-label="关闭提示" @click="error = ''">✕</button></div>
    <div class="blog-compose-grid">
      <main class="blog-writing-card"><div class="blog-title-area"><div class="blog-writing-label"><span>文章标题</span><span>{{ title.length }} / 100</span></div><textarea v-model="title" :disabled="submitting" maxlength="100" rows="2" class="blog-title-input" placeholder="给你的想法一个标题" aria-label="文章标题"></textarea><div class="blog-writing-subtitle"><span>让表达清晰，让思考留下痕迹。</span><button type="button" :aria-pressed="focused" @click="focused = !focused">{{ focused ? '显示发布设置' : '专注写作 ↗' }}</button></div></div>
        <MarkdownComposer :draft-id="draftId" ref="editor" v-model="content" :disabled="submitting" @outline="outline = $event" @error="error = $event" @save="saveDraft" @uploading="uploadingImage = $event" />
      </main>
      <CollapsiblePanel v-show="!focused" id="blog-compose-options" title="发布设置与大纲" default-open><aside class="blog-publish-sidebar" aria-label="文章发布设置">
        <section class="blog-setting-card"><div class="blog-setting-heading"><h2>发布设置</h2><span>{{ isPublic ? '公开文章' : '仅自己可见' }}</span></div><label class="blog-setting-label" for="blog-visibility">文章可见范围</label><select id="blog-visibility" v-model="isPublic" :disabled="submitting" class="select select-bordered w-full"><option :value="true">公开展示 · 进入博客大厅</option><option :value="false">仅自己可见 · 不进入大厅</option></select><p class="blog-setting-help">{{ isPublic ? '其他用户可在大厅、搜索和文章链接中阅读。' : '文章不进入大厅或搜索，正文仅你和管理员可见；已分享的图片直链不会随文章权限收回。' }}</p><div class="blog-cover-setting"><div class="blog-setting-label">文章封面 <span>可选</span></div><div v-if="coverPreview" class="blog-cover-preview"><img :src="coverPreview" alt="文章封面预览" /><button type="button" class="btn btn-sm" :disabled="submitting" @click="removeCover">移除封面</button></div><button v-else type="button" class="blog-cover-drop" :disabled="submitting" @click="coverInput.click()"><span aria-hidden="true">＋</span><b>为文章添加一张封面</b><small>图片文件 · 最大 10MB</small></button><input ref="coverInput" type="file" accept="image/*" hidden @change="selectCover" /><button v-if="coverPreview" class="blog-text-button" type="button" :disabled="submitting" @click="coverInput.click()">更换封面</button><ImageUrlInput :allow-server-import="false" :disabled="submitting" label="从链接导入文章封面" @busy="coverUrlBusy = $event" @select="selectCover({ target: { files: [$event] } })" /><p v-if="restoredCoverName" class="blog-setting-help">草稿曾选择「{{ restoredCoverName }}」，请重新选择封面文件。</p></div>
          <div class="blog-tag-setting"><label for="blog-new-tag" class="blog-setting-label">文章标签 <span>{{ tags.length }} / 8</span></label><div class="blog-tag-list"><span v-for="tag in tags" :key="tag"># {{ tag }}<button type="button" :disabled="submitting" :aria-label="`移除标签 ${tag}`" @click="tags = tags.filter(value => value !== tag)">×</button></span></div><div class="blog-tag-entry"><input id="blog-new-tag" v-model="tagInput" :disabled="submitting || tags.length >= 8" placeholder="输入标签，回车添加" @keydown="tagKey" /><button type="button" :disabled="submitting || !tagInput.trim() || tags.length >= 8" @click="addTags">添加</button></div><p class="blog-setting-help">每个标签最多 10 个字符，也可用中英文逗号分隔。</p></div>
          <div class="blog-writing-statistics"><div><strong>{{ characterCount.toLocaleString() }}</strong><span>正文字符</span></div><div><strong>{{ readingMinutes }} <small>分钟</small></strong><span title="按每 500 个非空白字符约一分钟估算">预计阅读</span></div></div>
          <p class="blog-setting-help">{{ uploadingImage ? '正在上传正文图片，请稍候发布。' : isPublic ? '草稿保存在当前浏览器，发布后对社区可见。' : '保存后仅自己可见，可在博客管理中修改可见范围。' }}</p><div v-if="submitting" role="status" class="blog-publish-progress"><progress v-if="uploadProgress !== null" class="progress progress-primary" :value="uploadProgress" max="100"></progress><span>{{ uploadProgress === 100 ? '内容已传输，正在发布…' : uploadProgress === null ? '正在准备发布…' : `上传进度 ${uploadProgress}%` }}</span></div>
        </section>
        <section class="blog-setting-card blog-outline"><div class="blog-setting-heading"><h2>文章大纲</h2><span>{{ outline.length }} 个小节</span></div><nav v-if="outline.length" aria-label="文章大纲"><button v-for="heading in outline" :key="heading.id" type="button" :style="{ paddingLeft: `${(heading.level - 1) * .7 + .2}rem` }" :title="heading.title" @click="editor.scrollToHeading(heading.id)">{{ heading.title }}</button></nav><p v-else class="blog-setting-help">使用 H2 或 H3 添加小节后，大纲会自动整理在这里。</p></section>
        <section class="blog-setting-card blog-writing-tips"><h2>写作工具</h2><p>支持 Markdown、LaTeX 公式、tmux / Shell 代码和图片粘贴。预览沿用网站主题与正文排版。</p><button type="button" class="blog-text-button" :disabled="!hasDraft" @click="exportMarkdown">导出 Markdown 备份 ↓</button></section>
      </aside></CollapsiblePanel>
    </div>
  </div>
</template>

<style scoped>
.blog-compose-page { color: var(--ui-text); }
.site-shell .blog-compose-page.page-container { padding-top: 1.5rem; padding-bottom: 3rem; }
.blog-compose-header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 1rem; margin-bottom: 1.25rem; padding: 1rem 1.2rem; background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); }
.blog-compose-back { color: var(--ui-muted); font-size: .75rem; }
.blog-compose-back:hover { color: var(--ui-primary); }
.blog-compose-header h1 { font-size: 1.65rem; font-weight: 700; margin: .45rem 0 .3rem; }
.blog-compose-header p { color: var(--ui-muted); font-size: .8rem; }
.blog-compose-actions { display: flex; align-items: center; flex-wrap: wrap; justify-content: flex-end; gap: .6rem; }
.blog-draft-state { color: var(--ui-muted); font-size: .7rem; }
.blog-compose-page .btn:not(.btn-primary) { background: var(--ui-control); color: var(--ui-text); border-color: var(--ui-border); }
.blog-compose-page .btn:not(.btn-primary):hover { background: var(--ui-surface); }
.blog-compose-grid { display: grid; grid-template-columns: minmax(0,1fr) 284px; gap: 1.25rem; align-items: start; }
.blog-compose-page.is-focused .blog-compose-grid { grid-template-columns: minmax(0,1fr); }
.is-focused .blog-publish-sidebar { display: none; }
.blog-writing-card, .blog-setting-card { background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); box-shadow: var(--ui-shadow); min-width: 0; }
.blog-writing-card { overflow: hidden; }
.blog-title-area { padding: 1.4rem 1.5rem 1rem; }
.blog-writing-label { display: flex; justify-content: space-between; color: var(--ui-muted); font-size: .68rem; }
.blog-compose-page .blog-title-input { width: 100%; height: 90px; padding: .6rem 0; resize: none; border: 0; background: transparent; color: var(--ui-text); font: 650 clamp(1.4rem,2.2vw,2rem)/1.5 var(--site-font, 'Noto Sans SC', sans-serif); box-shadow: none; outline: 0; }
.blog-title-input::placeholder { color: var(--ui-muted); opacity: .8; }
.blog-writing-subtitle { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .5rem; color: var(--ui-muted); font-size: .7rem; }
.blog-writing-subtitle button { color: var(--ui-primary); min-height: 28px; }
.blog-publish-sidebar { display: grid; gap: 1rem; }
.blog-setting-card { padding: 1.15rem; }
.blog-setting-heading { display: flex; justify-content: space-between; align-items: center; gap: .5rem; margin-bottom: 1.2rem; }
.blog-setting-heading h2, .blog-writing-tips h2 { font-size: .9rem; font-weight: 650; }
.blog-setting-heading > span { font-size: .64rem; color: var(--ui-muted); }
.blog-setting-label { display: flex; align-items: center; justify-content: space-between; gap: .5rem; font-size: .75rem; margin-bottom: .6rem; }
.blog-setting-label span { font-size: .65rem; color: var(--ui-muted); }
.blog-cover-drop { width: 100%; min-height: 150px; display: flex; flex-direction: column; justify-content: center; align-items: center; gap: .5rem; padding: 1rem; border: 1px dashed var(--ui-border); border-radius: .7rem; background: var(--ui-control); color: var(--ui-text); }
.blog-cover-drop:hover { border-color: var(--ui-primary); }
.blog-cover-drop > span { font-size: 1.5rem; color: var(--ui-primary); }
.blog-cover-drop b { font-size: .75rem; font-weight: 500; }
.blog-cover-drop small { font-size: .65rem; color: var(--ui-muted); }
.blog-cover-preview { position: relative; height: 160px; overflow: hidden; border-radius: .7rem; background: var(--ui-control); }
.blog-cover-preview img { width: 100%; height: 100%; object-fit: cover; }
.blog-cover-preview button { position: absolute; bottom: .5rem; right: .5rem; }
.blog-setting-help { color: var(--ui-muted); font-size: .65rem; line-height: 1.8; margin-top: .55rem; overflow-wrap: anywhere; }
.blog-tag-setting { padding-top: 1.2rem; margin-top: 1.2rem; border-top: 1px solid var(--ui-border); }
.blog-tag-list { display: flex; flex-wrap: wrap; gap: .4rem; }
.blog-tag-list > span { display: inline-flex; align-items: center; gap: .35rem; color: var(--ui-primary); background: var(--ui-control); border: 1px solid var(--ui-border); padding: .2rem .45rem; border-radius: .4rem; font-size: .7rem; margin-bottom: .5rem; }
.blog-tag-list button { color: var(--ui-text); min-width: 20px; min-height: 22px; }
.blog-tag-entry { display: flex; align-items: center; border: 1px solid var(--ui-border); border-radius: .5rem; background: var(--ui-control); overflow: hidden; }
.blog-tag-entry input { min-width: 0; flex: 1; padding: .6rem; background: transparent; color: var(--ui-text); outline: 0; font-size: .7rem; }
.blog-tag-entry input::placeholder { color: var(--ui-muted); }
.blog-tag-entry button { padding: .6rem; font-size: .7rem; color: var(--ui-primary); }
.blog-tag-entry button:disabled { color: var(--ui-muted); }
.blog-writing-statistics { display: grid; grid-template-columns: 1fr 1fr; gap: .7rem; padding-block: 1.1rem; margin-top: .8rem; border-top: 1px solid var(--ui-border); }
.blog-writing-statistics > div { display: grid; gap: .2rem; }
.blog-writing-statistics strong { font-size: 1.2rem; font-weight: 600; font-variant-numeric: tabular-nums; }
.blog-writing-statistics small { font-size: .65rem; font-weight: 400; }
.blog-writing-statistics span { color: var(--ui-muted); font-size: .65rem; }
.blog-publish-button { width: 100%; }
.blog-publish-progress { display: grid; gap: .5rem; color: var(--ui-muted); font-size: .7rem; padding-top: .7rem; }
.blog-outline nav { display: grid; gap: .2rem; max-height: 230px; overflow-y: auto; }
.blog-outline nav button { text-align: left; color: var(--ui-muted); font-size: .72rem; padding-block: .4rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.blog-outline nav button:hover { color: var(--ui-primary); background: var(--ui-control); }
.blog-writing-tips p { color: var(--ui-muted); font-size: .7rem; line-height: 1.9; margin-top: .6rem; }
.blog-text-button { color: var(--ui-primary); font-size: .7rem; padding-top: .6rem; min-height: 28px; }
.blog-compose-error { display: flex; justify-content: space-between; align-items: center; gap: 1rem; padding: .8rem 1rem; border: 1px solid var(--ui-border); border-left: 3px solid var(--ui-primary); background: var(--ui-control); color: var(--ui-text); margin-bottom: 1rem; border-radius: .6rem; font-size: .8rem; }
.blog-compose-error button { min-width: 28px; min-height: 28px; }
@media(max-width: 1000px) { .blog-compose-grid { grid-template-columns: minmax(0,1fr); } .blog-publish-sidebar { grid-template-columns: 1fr 1fr; } .blog-publish-sidebar > :first-child { grid-column: 1 / -1; } .blog-draft-state { width: 100%; } }
@media(max-width: 600px) { .blog-compose-header h1 { font-size: 1.4rem; } .blog-compose-actions { justify-content: flex-start; width: 100%; } .blog-title-area { padding: 1rem; } .blog-publish-sidebar { grid-template-columns: minmax(0,1fr); } .blog-title-input { font-size: 1.5rem; } .blog-compose-header p { font-size: .74rem; } }
</style>
