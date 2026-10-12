<script setup>
import { ref, onMounted, onBeforeUnmount, useTemplateRef, watch } from "vue"
import api from "@/js/http/api.js"
import { useRoute, useRouter } from "vue-router"

const router = useRouter()
const route = useRoute()
const blogs = ref([])
const itemsCount = ref(0)
const loading = ref(false)
const hasMore = ref(true)
const errorMessage = ref('')
const searchQuery = ref(route.query.q || '')

const sentinelRef = useTemplateRef('sentinel-ref')
let observer = null

async function loadMore() {
  if (loading.value || !hasMore.value) return
  loading.value = true
  try {
    const res = await api.get('/api/blog/list/', { params: { items_count: itemsCount.value, page_size: 6, q: searchQuery.value.trim() } })
    if (res.data.result === 'success') {
      blogs.value.push(...res.data.blogs)
      itemsCount.value += res.data.blogs.length
      hasMore.value = res.data.has_more
    } else errorMessage.value = res.data.result
  } catch { errorMessage.value = '博客加载失败，请稍后重试' }
  finally { loading.value = false }
}

const openDetail = (id) => router.push({ name: 'blog-detail', params: { blog_id: id } })
function searchBlogs() { router.push({ name: 'blog-index', query: searchQuery.value.trim() ? { q: searchQuery.value.trim() } : {} }) }
function resetSearch() { searchQuery.value = ''; searchBlogs() }

onMounted(async () => {
  await loadMore()
  observer = new IntersectionObserver(entries => {
    if (entries[0].isIntersecting) loadMore()
  })
  observer.observe(sentinelRef.value)
})

onBeforeUnmount(() => observer?.disconnect())
watch(() => route.query.q, (value) => {
  searchQuery.value = value || ''
  blogs.value = []; itemsCount.value = 0; hasMore.value = true; loadMore()
})
</script>

<template>
  <div class="page-container">
    <div class="flex flex-wrap items-end justify-between gap-4 mb-8"><div><h1 class="text-3xl font-bold">博客广场</h1><p class="opacity-60 mt-2">搜索标题、正文关键词或标签，发现值得阅读的内容。</p></div><form class="join" @submit.prevent="searchBlogs"><input v-model="searchQuery" class="input join-item w-56" placeholder="搜索博客..." /><button class="btn btn-primary join-item">搜索</button><button v-if="searchQuery" type="button" class="btn join-item" @click="resetSearch">清除</button></form></div>
    <div v-if="searchQuery" class="text-sm opacity-60 mb-4">正在搜索：{{ searchQuery }}</div>
    <div v-if="errorMessage" class="glass-card p-5 mb-6 text-error">{{ errorMessage }} <button class="btn btn-ghost btn-sm ml-2" @click="errorMessage=''; loadMore()">重试</button></div>
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
      <div v-for="blog in blogs" :key="blog.id"
        @click="openDetail(blog.id)"
        class="glass-card group overflow-hidden cursor-pointer flex flex-col">

        <div v-if="blog.cover_photo" class="h-48 overflow-hidden">
          <img :src="blog.cover_photo" class="w-full h-full object-cover group-hover:scale-110 transition duration-500" />
        </div>

        <div class="p-6 flex-1 flex flex-col">
          <h2 class="text-2xl font-bold mb-2 group-hover:text-primary transition-colors handwritten-content">
            {{ blog.title }}
          </h2>
          <p class="line-clamp-3 opacity-80 mb-4 flex-1 handwritten-content">
            {{ blog.excerpt }}
          </p>

          <div class="flex flex-wrap gap-2 mb-4">
            <span v-for="tag in blog.tags" class="badge badge-outline badge-primary badge-sm">#{{ tag }}</span>
          </div>

          <div class="flex items-center gap-2 border-t pt-4 border-black/5">
            <img v-if="blog.author?.photo" :src="blog.author.photo" class="w-8 h-8 rounded-full shadow-sm" />
            <span class="text-sm font-medium opacity-70">{{ blog.author?.username || '未知作者' }}</span>
          </div>
        </div>
      </div>
    </div>

    <div ref="sentinel-ref" class="h-20 flex items-center justify-center">
      <span v-if="loading" class="loading loading-dots loading-lg text-primary"></span>
      <span v-else-if="!hasMore && blogs.length" class="text-sm opacity-50">已经到底了</span>
    </div>
  </div>
</template>
