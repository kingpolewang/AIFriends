import { computed, ref } from 'vue'

// Browser progress measures transmission; it cannot measure server processing.
export function useUploadProgress() {
  const percent = ref(0)
  const loaded = ref(0)
  const total = ref(0)
  const rate = ref(0)
  const processing = ref(false)
  let started = 0
  const formatBytes = (value) => value >= 1024 * 1024
    ? `${(value / 1024 / 1024).toFixed(1)} MB` : `${Math.round(value / 1024)} KB`
  const summary = computed(() => processing.value ? '文件已传输，正在等待服务器保存…'
    : `${formatBytes(loaded.value)} / ${formatBytes(total.value)}${rate.value ? ` · ${formatBytes(rate.value)}/秒` : ''}`)
  const remaining = computed(() => {
    if (!rate.value || processing.value) return ''
    const seconds = Math.ceil(Math.max(0, total.value - loaded.value) / rate.value)
    return seconds > 60 ? `预计剩余 ${Math.ceil(seconds / 60)} 分钟` : `预计剩余 ${seconds} 秒`
  })
  function reset(size = 0) {
    percent.value = loaded.value = rate.value = 0
    total.value = size
    processing.value = false
    started = performance.now()
  }
  function onProgress(event) {
    loaded.value = event.loaded
    total.value = event.total || total.value
    if (total.value) percent.value = Math.min(100, Math.round(100 * loaded.value / total.value))
    rate.value = event.rate || event.loaded / Math.max(.1, (performance.now() - started) / 1000)
    processing.value = Boolean(total.value && loaded.value >= total.value)
  }
  return { percent, processing, summary, remaining, reset, onProgress }
}
