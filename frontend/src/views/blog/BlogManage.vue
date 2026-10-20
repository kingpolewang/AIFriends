<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick, useTemplateRef } from "vue"
import api from "@/js/http/api.js"
import Vditor from "vditor"
import "vditor/dist/index.css"
import { useUserStore } from "@/stores/user.js"

const blogs = ref([])
const user = useUserStore()
const itemsCount = ref(0)
const editingId = ref(null)
const submitting = ref(false)
const loading = ref(false)
const editingLoading = ref(false)
const errorMessage = ref('')
const sentinelRef = useTemplateRef('sentinel-ref')
let observer = null

const editTitle = ref("")
const editContent = ref("")
const editTags = ref("")
const editCover = ref(null)
const editCoverUrl = ref("")
const editPublic = ref(true), visibilitySaving = ref(null)

let vditor = null   // 只维护一个实例
const renderTerminalBlock = (element, editor) => {
  const code = element.querySelector('code')
  if (code) code.classList.replace('language-tmux', 'language-bash')
  Vditor.highlightRender({ enable: true, lineNumber: true, style: 'github-dark' }, element, editor.options.cdn)
}

function handleSelectFile(e) {
  const file = e.target.files[0]
  if (!file) return

  editCover.value = file

  // 本地预览（关键）
  editCoverUrl.value = URL.createObjectURL(file)
}




async function loadMore() {
  if (loading.value) return
  loading.value = true
  try {
    const res = await api.get('/api/blog/my_list/', { params: { items_count: itemsCount.value, page_size: 6 } })
    if (res.data.result === 'success') {
      blogs.value.push(...res.data.blogs)
      itemsCount.value += res.data.blogs.length
    } else errorMessage.value = res.data.result
  } catch { errorMessage.value = '博客加载失败，请稍后重试' }
  finally { loading.value = false }
}

// 🚀 进入编辑
async function startEdit(blog) {
  editingLoading.value = true
  let detail
  try {
    const res = await api.get(`/api/blog/detail/${blog.id}/`)
    if (res.data.result !== 'success') throw new Error(res.data.result)
    detail = res.data.blog
  } catch (error) {
    errorMessage.value = error?.response?.data?.result || error.message || '读取博客失败'
    editingLoading.value = false
    return
  }
  editingId.value = blog.id
  editTitle.value = detail.title
  editContent.value = detail.content
  editPublic.value = detail.is_public !== false
  editTags.value = detail.tags.join(",")
  editCover.value = null
  editCoverUrl.value = detail.cover_photo

  // 等 DOM 渲染出来
  await nextTick()

  // 销毁旧实例
  vditor?.destroy()

  // 创建新编辑器
  vditor = new Vditor(`vditor-${blog.id}`, {
    height: 400,
    mode: "sv",
    preview: {
      hljs: { enable: true, lineNumber: true, style: 'github-dark' },
      markdown: { toc: true, mathBlockPreview: true, codeBlockPreview: true, footnotes: true },
      math: { engine: 'KaTeX', inlineDigit: false },
    },
    customRenders: [
      { language: 'tmux', render: renderTerminalBlock },
      { language: 'terminal', render: renderTerminalBlock },
      { language: 'shell-session', render: renderTerminalBlock },
    ],
    placeholder: "编辑你的博客内容...",

    after: () => {
      vditor.setValue(editContent.value) // 回显内容
    },

    input: (value) => {
      editContent.value = value
    },

    upload: {
      url: "/api/blog/upload-image/",
      fieldName: "file",
      headers: {
        Authorization: "Bearer " + user.accessToken,
      },
    },
  })
  editingLoading.value = false
}
function cancelEdit() {
  editingId.value = null
  editCover.value = null
  vditor?.destroy()
  vditor = null
}
async function remove(id) {
  if (!confirm('确定删除这篇博客吗？删除后无法恢复。')) return
  try {
    const res = await api.post('/api/blog/remove/', { blog_id: id })
    if (res.data.result === 'success') blogs.value = blogs.value.filter(b => b.id !== id)
    else errorMessage.value = res.data.result || '删除失败'
  } catch (error) { errorMessage.value = error?.response?.data?.result || '删除失败，请稍后重试' }
}

// 🚀 提交
async function submitEdit(id) {
  submitting.value = true

  const markdown = vditor?.getValue() || ""

  const formData = new FormData()
  formData.append("blog_id", id)
  formData.append("title", editTitle.value)
  formData.append("content", markdown)
  formData.append('is_public', String(editPublic.value))

  editTags.value.split(",").forEach((t) => {
    if (t.trim()) formData.append("tags", t.trim())
  })

  if (editCover.value) formData.append("cover_photo", editCover.value)

  try {
    const res = await api.post('/api/blog/update/', formData)
    if (res.data.result === "success") {
    const index = blogs.value.findIndex((b) => b.id === id)

    blogs.value[index] = {
      ...blogs.value[index],
      title: editTitle.value,
      content: markdown,
      tags: editTags.value.split(",").map(t => t.trim()).filter(Boolean),
      cover_photo: res.data.cover_photo,  // 用后端真实url
      is_public: res.data.is_public,
    }
      cancelEdit()
    } else errorMessage.value = res.data.result || '保存失败'
  } catch (error) {
    errorMessage.value = error?.response?.data?.result || '保存失败，请稍后重试'
  } finally {
    submitting.value = false
  }
}

async function toggleVisibility(blog) {
  if (visibilitySaving.value !== null) return
  visibilitySaving.value = blog.id
  try {
    const { data } = await api.post('/api/blog/visibility/', { blog_id: blog.id, is_public: blog.is_public === false })
    if (data.result !== 'success') throw new Error(data.result)
    blog.is_public = data.is_public
  } catch (problem) { errorMessage.value = problem?.response?.data?.result || problem.message || '可见范围更新失败' }
  finally { visibilitySaving.value = null }
}
onMounted(loadMore)
onMounted(() => {
  observer = new IntersectionObserver(entries => { if (entries[0]?.isIntersecting) loadMore() }, { rootMargin: '240px' })
  if (sentinelRef.value) observer.observe(sentinelRef.value)
})
onBeforeUnmount(() => { vditor?.destroy(); observer?.disconnect() })
</script>

<template>
  <div class="page-container blog-editor">
    <div class="flex flex-wrap items-end justify-between gap-4 mb-8"><div><h1 class="text-3xl font-bold handwritten-content">管理我的博客</h1><p class="opacity-60 mt-2">点击编辑后加载全文，列表只传输摘要，编辑更轻快。</p></div><span class="badge badge-primary">{{ blogs.length }} 篇</span></div>
    <div v-if="errorMessage" class="glass-card p-4 mb-5 text-error">{{ errorMessage }}</div>
    <div v-if="editingLoading" class="glass-card p-5 mb-5 flex items-center gap-3"><span class="loading loading-spinner text-primary"></span>正在读取文章内容...</div>
    <div class="grid grid-cols-1 md:grid-cols-2 gap-8">
      <div v-for="blog in blogs" :key="blog.id" class="glass-card flex flex-col overflow-hidden">

        <div v-if="editingId === blog.id" class="p-6 space-y-4">
          <label class="relative block h-48 group cursor-pointer">
            <img :src="editCoverUrl || '/placeholder.jpg'" class="w-full h-full object-cover rounded-xl border-2 border-dashed border-primary/20" />
            <div class="absolute inset-0 bg-black/40 opacity-0 group-hover:opacity-100 flex items-center justify-center transition rounded-xl">
              <span class="text-white">点击更换预览</span>
            </div>
            <input type="file" class="hidden" accept="image/*" @change="handleSelectFile" />
          </label>
          <input v-model="editTitle" class="input input-bordered w-full handwritten-content font-bold" />
          <label class="block text-sm">文章可见范围<select v-model="editPublic" class="select select-bordered w-full mt-2"><option :value="true">公开展示 · 进入博客大厅</option><option :value="false">仅自己可见 · 不进入大厅</option></select></label><p v-if="!editPublic" class="text-xs opacity-70">正文仅你和管理员可见；已分享的图片直链不会随文章权限收回。</p>
          <div :id="`vditor-${blog.id}`" class="w-full"></div>
          <input
            v-model="editTags"
            placeholder="标签（用逗号分隔，如：生活,旅行,随笔）"
            class="input input-bordered w-full handwritten-content"
          />
          <div class="flex justify-end gap-2">
            <button class="btn btn-ghost btn-sm" @click="cancelEdit">取消</button>
            <button class="btn btn-primary btn-sm" @click="submitEdit(blog.id)" :disabled="submitting">保存</button>
          </div>
        </div>

        <div v-else class="flex flex-col h-full">
          <img v-if="blog.cover_photo" :src="blog.cover_photo" class="h-48 w-full object-cover" />
          <div class="p-6 flex-1 flex flex-col">
            <h2 class="text-xl font-bold mb-2 handwritten-content">{{ blog.title }}</h2>
            <span class="blog-visibility-badge">{{ blog.is_public === false ? '🔒 仅自己可见' : '公开 · 博客大厅可见' }}</span>
            <p class="line-clamp-3 text-sm opacity-80 mb-4 flex-1 handwritten-content">{{ blog.excerpt }}</p>
            <div class="flex flex-wrap gap-2 mb-4">
              <span
                v-for="tag in blog.tags"
                :key="tag"
                class="px-2 py-1 text-xs bg-primary/10 text-primary rounded-full"
              >
                #{{ tag }}
              </span>
            </div>
            <div class="flex gap-2 justify-end mt-4">
              <button class="btn btn-ghost btn-sm" :disabled="visibilitySaving !== null" @click="toggleVisibility(blog)">{{ visibilitySaving === blog.id ? '更新中…' : blog.is_public === false ? '设为公开' : '设为私密' }}</button>
              <button class="btn btn-outline btn-primary btn-sm" @click="startEdit(blog)">编辑</button>
              <button class="btn btn-outline btn-error btn-sm" @click="remove(blog.id)">删除</button>
            </div>
          </div>
        </div>
      </div>
    </div>
    <div ref="sentinel-ref" class="h-10 flex justify-center"><span v-if="loading" class="loading loading-dots text-primary"></span></div>
  </div>
</template>

<style scoped>
.blog-visibility-badge { align-self: flex-start; color: var(--ui-text); background: var(--ui-control); border: 1px solid var(--ui-border); border-radius: .4rem; padding: .2rem .5rem; margin-bottom: .8rem; font-size: .7rem; }
</style>
