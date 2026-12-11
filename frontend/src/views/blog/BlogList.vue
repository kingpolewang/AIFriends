<script setup>
import { computed, onMounted, onBeforeUnmount, useTemplateRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import SearchResults from '@/components/common/SearchResults.vue'
import { normalizeSearch } from '@/js/utils/search.js'
import { usePagedSearch } from '@/js/utils/paged_search.js'

const router = useRouter(), route = useRoute()
const query = computed(() => normalizeSearch(route.query.q))
const { items: blogs, loading, hasMore, error: errorMessage, loadMore } = usePagedSearch({
  url: '/api/blog/list/', key: 'blogs', sources: [query], params: () => ({ q: query.value }), pageSize: 6,
})
const openDetail = id => router.push({ name: 'blog-detail', params: { blog_id: id } })
const sentinelRef = useTemplateRef('sentinel-ref')
let observer
onMounted(() => { observer = new IntersectionObserver(entries => { if (entries[0]?.isIntersecting && !errorMessage.value) loadMore() }); if (sentinelRef.value) observer.observe(sentinelRef.value) })
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <div class="page-container">
    <header class="mb-6"><h1 class="text-3xl font-bold">博客广场</h1><p class="opacity-60 mt-2">在顶部选择「博客」，搜索标题、正文、标签或作者。多个关键词用空格分隔。</p></header>
    <SearchResults :query="query" :count="blogs.length" />
    <p v-if="!loading && !errorMessage && !blogs.length" class="py-12 text-center opacity-60">{{ query ? '没有找到匹配文章，试试其他关键词。' : '暂时没有公开文章' }}</p>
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
            <span v-for="tag in blog.tags" :key="tag" class="badge badge-outline badge-primary badge-sm">#{{ tag }}</span>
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
      <button v-else-if="hasMore && !errorMessage" type="button" class="btn btn-outline btn-sm" @click="loadMore">加载更多文章</button>
      <span v-else-if="!hasMore && blogs.length" class="text-sm opacity-50">已经到底了</span>
    </div>
  </div>
</template>
