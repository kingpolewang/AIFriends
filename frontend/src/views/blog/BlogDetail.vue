<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { useRoute } from "vue-router"
import api from "@/js/http/api.js"

import CONFIG_API from '@/js/config/config.js'
import { renderBlogMarkdown } from '@/js/utils/blog_markdown.js'

const route = useRoute()
const blog = ref(null)
const loading = ref(true)
const errorMessage = ref('')
const renderError = ref('')
const contentHtml = ref('')
let controller = null
let requestId = 0
const apiBase = CONFIG_API.HTTP_URL.replace(/\/+$/, '')
const mediaUrl = url => url && (/^https?:\/\//i.test(url) ? url : `${apiBase}${url.startsWith('/') ? '' : '/'}${url}`)
const updatedAt = computed(() => {
  const date = new Date(blog.value?.update_time || blog.value?.create_time)
  return Number.isNaN(date.getTime()) ? '时间未知' : date.toLocaleString('zh-CN')
})

async function load() {
  controller?.abort()
  controller = new AbortController()
  const currentRequest = ++requestId
  loading.value = true
  errorMessage.value = renderError.value = contentHtml.value = ''
  blog.value = null
  try {
    const { data } = await api.get(`/api/blog/detail/${route.params.blog_id}/`, {
      signal: controller.signal, timeout: 15000,
    })
    if (currentRequest !== requestId) return
    if (data?.result !== 'success' || !data.blog || typeof data.blog !== 'object') {
      throw new Error(data?.result || '博客详情数据不完整')
    }
    blog.value = {
      ...data.blog,
      title: data.blog.title || '未命名文章',
      content: typeof data.blog.content === 'string' ? data.blog.content : '',
      tags: Array.isArray(data.blog.tags) ? data.blog.tags.filter(tag => typeof tag === 'string') : [],
    }
    try {
      contentHtml.value = renderBlogMarkdown(blog.value.content)
    } catch {
      renderError.value = '正文排版失败，已显示原文。'
    }
  } catch (error) {
    if (currentRequest !== requestId || error.code === 'ERR_CANCELED') return
    errorMessage.value = error?.response?.status === 404 ? '这篇博客不存在或已被删除'
      : error?.response?.data?.result || (error.code === 'ECONNABORTED' ? '博客加载超时，请重试' : error.message || '博客加载失败，请重试')
  } finally {
    if (currentRequest === requestId) loading.value = false
  }
}
watch(() => route.params.blog_id, load, { immediate: true })
onBeforeUnmount(() => { requestId++; controller?.abort() })
function followContentAnchor(event) {
  const link = event.target.closest('a[href^="#"]')
  if (!link) return
  const target = document.getElementById(link.getAttribute('href').slice(1))
  if (target) {
    event.preventDefault()
    target.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })
  }
}
</script>

<template>
  <div class="page-container blog-reader max-w-3xl mx-auto px-4 py-8">
    <RouterLink :to="{ name: 'blog-index' }" class="blog-back-link">← 返回博客广场</RouterLink>
    <div v-if="loading" class="blog-reader-status" role="status"><span class="loading loading-spinner loading-lg"></span><span>正在加载文章…</span></div>
    <div v-else-if="errorMessage" class="glass-card blog-reader-error" role="alert"><h1>暂时无法打开这篇博客</h1><p>{{ errorMessage }}</p><button class="btn btn-primary" @click="load">重新加载</button></div>
    <article v-else-if="blog" class="glass-card blog-article overflow-hidden">

      <!-- 封面背景 -->
      <div v-if="blog.cover_photo" class="blog-cover"><img :src="mediaUrl(blog.cover_photo)" :alt="blog.title" /></div>

      <div class="p-5 md:p-8">

        <!-- 标题 -->
        <h1 class="blog-article-title">
          {{ blog.title }}
        </h1>
        <div class="blog-date">更新于 {{ updatedAt }}</div>

        <!-- 作者 + 标签 -->
        <div class="blog-byline">
          <img v-if="blog.author?.photo" :src="mediaUrl(blog.author.photo)" class="w-8 h-8 rounded-full" alt="作者头像" />
          <span class="blog-author">{{ blog.author?.username || '未知作者' }}</span>

          <div class="blog-tags">
            <span v-for="tag in blog.tags" :key="tag" class="badge badge-sm badge-outline">
              #{{ tag }}
            </span>
          </div>
        </div>

        <template v-if="renderError"><p role="alert" class="blog-render-notice">{{ renderError }}</p><pre class="blog-markdown-fallback">{{ blog.content }}</pre></template>
        <div v-else-if="blog.content.trim()" class="blog-markdown" @click="followContentAnchor" v-html="contentHtml"></div>
        <p v-else class="blog-empty">这篇博客暂无正文。</p>

      </div>
    </article>
  </div>
</template>
