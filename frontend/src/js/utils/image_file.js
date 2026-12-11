import api from '@/js/http/api.js'

export async function imageFileFromUrl(url, { signal, onDownloadProgress } = {}) {
  let parsed
  try { parsed = new URL(String(url || '').trim()) } catch { throw new Error('请输入完整的图片链接') }
  if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error('只支持 HTTP/HTTPS 图片链接')
  try {
    const { data, headers } = await api.post('/api/media/image-from-url/', { url: parsed.href }, { responseType: 'blob', signal, timeout: 60000, onDownloadProgress })
    const type = String(headers['content-type'] || data.type || '').split(';')[0].trim()
    const extensions = { 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif' }
    if (!extensions[type]) throw new Error('图片导入接口未返回图片，请检查链接或服务部署')
    if (data.size > 8 * 1024 * 1024) throw new Error('图片不能超过 8MB')
    return new File([data], `remote-image.${extensions[type]}`, { type })
  } catch (error) {
    const blob = error?.response?.data
    if (blob && typeof blob.text === 'function') {
      try { const value = JSON.parse(await blob.text()); if (value.result || value.detail) error.message = value.result || value.detail } catch { /* non-JSON server error */ }
    }
    throw error
  }
}
