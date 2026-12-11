export function addBlogTags(existing, input) {
  const values = [...new Set([...existing, ...String(input || '').split(/[,，;；\n]/)].map(value => value.trim().toLowerCase()).filter(Boolean))]
  if (values.some(value => value.length > 10)) throw new Error('每个标签最多 10 个字符')
  if (values.length > 8) throw new Error('最多添加 8 个标签')
  return values
}

export function parseBlogDraft(raw) {
  try {
    const value = JSON.parse(raw)
    if (!value || typeof value.title !== 'string' || typeof value.content !== 'string' || value.content.length > 2000000) return null
    return { title: value.title.slice(0, 100), content: value.content,
      tags: addBlogTags([], Array.isArray(value.tags) ? value.tags.filter(tag => typeof tag === 'string').join(',') : ''),
      draftId: /^[a-f0-9-]{36}$/i.test(value.draftId || '') ? value.draftId : '', coverUrl: /^https?:\/\//.test(value.coverUrl || '') ? value.coverUrl : '', updatedAt: Number(value.updatedAt) || 0, coverName: typeof value.coverName === 'string' ? value.coverName : '', isPublic: value.isPublic !== false }
  } catch { return null }
}

export function markdownImage(url, name = '图片') {
  const parsed = new URL(url)
  if (!['https:', 'http:'].includes(parsed.protocol)) throw new Error('图片地址无效')
  return `![${name.replace(/[\[\]\r\n]/g, '').slice(0, 100)}](${parsed.href.replace(/\(/g, '%28').replace(/\)/g, '%29')})`
}

export function insertMarkdown(value, start, end, kind) {
  const text = String(value || '')
  start = Math.max(0, Math.min(text.length, Number(start) || 0))
  end = Math.max(start, Math.min(text.length, Number(end) || start))
  const selected = text.slice(start, end)
  const formats = {
    bold: ['**', '**', '重点文字'], italic: ['*', '*', '强调文字'],
    heading: ['\n## ', '\n', '小节标题'], quote: ['\n> ', '\n', '引用内容'],
    list: ['\n- ', '\n', '列表项目'], link: ['[', '](https://example.com)', '链接文字'],
    code: ['\n```text\n', '\n```\n', '代码内容'], terminal: ['\n```tmux\n', '\n```\n', 'tmux new -s workspace'],
    math: ['\n$$\n', '\n$$\n', 'E = mc^2'],
  }
  const [prefix, suffix, fallback] = formats[kind] || ['', '', kind]
  const body = formats[kind] ? selected || fallback : String(kind)
  return { text: text.slice(0, start) + prefix + body + suffix + text.slice(end),
    start: start + prefix.length, end: start + prefix.length + body.length }
}
