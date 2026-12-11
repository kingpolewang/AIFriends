export const SEARCH_SCOPES = [
  { id: 'characters', label: '角色', route: 'homepage-index', placeholder: '搜索角色名、介绍或创作者' },
  { id: 'blogs', label: '博客', route: 'blog-index', placeholder: '搜索公开博客的标题、正文、标签或作者' },
  { id: 'music', label: '音乐', route: 'music-index', placeholder: '搜索歌曲、歌手、歌词或上传者' },
  { id: 'friends', label: '好友', route: 'friend-index', placeholder: '搜索全部好友的名字或介绍' },
]
export function normalizeSearch(value) {
  return (typeof value === 'string' ? value : '').normalize('NFKC').replace(/\s+/gu, ' ').trim()
}
export function scopeForRoute(name) {
  if (['blog-index', 'blog-detail', 'blog-create-index', 'blog-manage-index'].includes(name)) return 'blogs'
  return SEARCH_SCOPES.find(item => item.route === name)?.id || null
}
export function searchLocation(scope, text, route) {
  const target = SEARCH_SCOPES.find(item => item.id === scope) || SEARCH_SCOPES[0]
  const query = normalizeSearch(text)
  if (query.length > 80) throw new Error('搜索内容不能超过 80 个字符')
  if (query.split(' ').filter(Boolean).length > 8) throw new Error('最多输入 8 个关键词，用空格分隔')
  const params = route.name === target.route ? { ...route.query } : {}
  if (query) params.q = query
  else delete params.q
  return { name: target.route, query: params }
}
