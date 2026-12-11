<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import Character from '@/components/character/Character.vue'
import SearchResults from '@/components/common/SearchResults.vue'
import { normalizeSearch } from '@/js/utils/search.js'
import { usePagedSearch } from '@/js/utils/paged_search.js'

const route = useRoute(), query = computed(() => normalizeSearch(route.query.q))
const { items: characters, loading: isLoading, hasMore: hasCharacters, error, loadMore } = usePagedSearch({
  url: '/api/homepage/index/', key: 'characters', sources: [query], params: () => ({ q: query.value }),
})
const sentinelRef = useTemplateRef('sentinel-ref')
let observer
onMounted(() => { observer = new IntersectionObserver(entries => { if (entries[0]?.isIntersecting && !error.value) loadMore() }); if (sentinelRef.value) observer.observe(sentinelRef.value) })
watch(isLoading, async loading => { if (!loading && !error.value && hasCharacters.value) { await nextTick(); const rect = sentinelRef.value?.getBoundingClientRect(); if (rect && rect.top < window.innerHeight && rect.bottom > 0) loadMore() } })
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <div class="page-container mb-12">
    <header class="mb-6"><h1 class="text-3xl font-bold">发现角色</h1><p class="opacity-60 mt-2">在顶部选择「角色」，搜索名字、介绍或创作者。</p></header>
    <SearchResults :query="query" :count="characters.length" />
    <div v-if="error" class="glass-card p-4 mb-4" role="alert">{{ error }} <button class="btn btn-sm" @click="loadMore">重试</button></div>
    <p v-if="!isLoading && !error && !characters.length" class="py-12 text-center opacity-60">{{ query ? '没有找到匹配角色，试试更短的关键词。' : '暂时没有角色' }}</p>
    <div class="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-7 justify-items-center w-full">
      <Character
        v-for="character in characters"
        :key="character.id"
        :character="character"
      />
    </div>

    <div ref="sentinel-ref" class="h-2 mt-8"></div>
    <div class="flex justify-center mt-4"><button v-if="hasCharacters && !error" class="btn btn-outline btn-sm" :disabled="isLoading" @click="loadMore">{{ isLoading ? '加载中…' : '加载更多角色' }}</button><span v-else-if="characters.length && !error" class="opacity-60 text-sm">已经到底了</span></div>
  </div>
</template>

<style scoped>

</style>
