import { onScopeDispose, ref, watch } from 'vue'
import api from '@/js/http/api.js'

// An old response must never alter the new query, including loading/error state.
export function usePagedSearch({ url, key, sources, params, pageSize = 20 }) {
  const items = ref([]), loading = ref(false), hasMore = ref(true), error = ref('')
  let controller, version = 0, offset = 0, disposed = false
  async function loadMore() {
    if (disposed || loading.value || !hasMore.value) return
    loading.value = true; error.value = ''
    const currentVersion = version
    controller = new AbortController()
    try {
      const { data } = await api.get(url, { params: { ...params(), items_count: offset, page_size: pageSize }, signal: controller.signal, timeout: 15000 })
      if (disposed || currentVersion !== version) return
      if (data.result !== 'success' || !Array.isArray(data[key])) throw new Error(data.result || '查询结果格式有误')
      const rows = data[key], known = new Set(items.value.map(item => item.id))
      items.value.push(...rows.filter(item => !known.has(item.id)))
      offset += rows.length
      hasMore.value = typeof data.has_more === 'boolean' ? data.has_more : rows.length === pageSize
    } catch (problem) {
      if (!disposed && currentVersion === version && problem.code !== 'ERR_CANCELED') error.value = problem?.response?.data?.result || problem.message || '加载失败，请稍后重试'
    } finally { if (!disposed && currentVersion === version) loading.value = false }
  }
  function reload() {
    version++; controller?.abort(); items.value = []; offset = 0; loading.value = false; hasMore.value = true
    return loadMore()
  }
  function remove(id) {
    const previous = items.value.length
    items.value = items.value.filter(item => item.id !== id)
    offset = Math.max(0, offset - (previous - items.value.length))
  }
  watch(sources, reload, { immediate: true })
  onScopeDispose(() => { disposed = true; version++; controller?.abort() })
  return { items, loading, hasMore, error, loadMore, reload, remove }
}
