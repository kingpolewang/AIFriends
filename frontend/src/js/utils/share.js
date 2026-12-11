export async function shareLink(path, title = '') {
  const url = new URL(path, window.location.origin).href
  try { await navigator.clipboard.writeText(url); return '分享链接已复制' }
  catch { return `分享链接：${url}` }
}
