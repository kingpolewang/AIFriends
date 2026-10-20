<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useUserStore } from '@/stores/user.js'
import { renderBlogMarkdown } from '@/js/utils/blog_markdown.js'
import { blogReadingProgress, blogReaderPreferences, blogReadingStats } from '@/js/utils/blog_reader.js'

const route = useRoute(), user = useUserStore()
const blog = ref(null), loading = ref(true), errorMessage = ref(''), renderError = ref(''), contentHtml = ref('')
const article = ref(null), body = ref(null), outline = ref([]), currentHeading = ref(''), progress = ref(0)
const reader = ref({ size: 18, wide: false }), notice = ref(''), coverFailed = ref(false), compact = ref(false)
let controller, requestId = 0, frame = null, noticeTimer, resizeObserver, headings = [], disposed = false
const apiBase = CONFIG_API.HTTP_URL.replace(/\/+$/, '')
const mediaUrl = url => url && (/^https?:\/\//i.test(url) ? url : `${apiBase}${url.startsWith('/') ? '' : '/'}${url}`)
const stats = computed(() => blogReadingStats(blog.value?.content))
const isAuthor = computed(() => Number(user.id) > 0 && Number(blog.value?.author?.user_id) === Number(user.id))
const dateLabel = value => { const date = new Date(value); return Number.isNaN(date.getTime()) ? '时间未知' : date.toLocaleDateString('zh-CN', { year: 'numeric', month: 'long', day: 'numeric' }) }
const updated = computed(() => blog.value?.update_time && blog.value.update_time !== blog.value.create_time)
const smooth = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'

function showNotice(message) { notice.value = message; clearTimeout(noticeTimer); noticeTimer = setTimeout(() => { notice.value = '' }, 2500) }
watch(reader, () => { try { localStorage.setItem('blog-reader-preferences', JSON.stringify(reader.value)) } catch { /* usable for this visit */ } }, { deep: true })
function updateReading() {
  if (frame !== null || disposed) return
  frame = requestAnimationFrame(() => {
    frame = null
    if (!body.value) return
    const rect = body.value.getBoundingClientRect()
    progress.value = blogReadingProgress(rect.top, rect.height, window.innerHeight)
    let active = ''
    for (const heading of headings) { if (heading.getBoundingClientRect().top > 150) break; active = heading.id }
    currentHeading.value = active || headings[0]?.id || ''
  })
}
async function setupReading() {
  await nextTick()
  if (disposed || !body.value) return
  headings = [...body.value.querySelectorAll('h1[id],h2[id],h3[id]')]
  outline.value = headings.map(node => ({ id: node.id, title: node.textContent, level: Number(node.tagName.slice(1)) }))
  for (const pre of body.value.querySelectorAll('pre')) {
    if (!pre.querySelector('code')) continue
    const button = document.createElement('button')
    button.type = 'button'; button.className = 'reader-copy-code'; button.textContent = '复制代码'; button.setAttribute('aria-label', '复制此代码块')
    pre.appendChild(button)
  }
  resizeObserver?.disconnect()
  if (typeof ResizeObserver !== 'undefined') { resizeObserver = new ResizeObserver(updateReading); resizeObserver.observe(body.value) }
  updateReading()
}
async function load() {
  controller?.abort(); resizeObserver?.disconnect()
  controller = new AbortController()
  const currentRequest = ++requestId
  loading.value = true; blog.value = null; headings = []; outline.value = []; progress.value = 0; coverFailed.value = false
  errorMessage.value = renderError.value = contentHtml.value = ''
  try {
    const { data } = await api.get(`/api/blog/detail/${route.params.blog_id}/`, { signal: controller.signal, timeout: 15000 })
    if (currentRequest !== requestId || disposed) return
    if (data?.result !== 'success' || !data.blog || typeof data.blog !== 'object') throw new Error(data?.result || '博客详情数据不完整')
    blog.value = { ...data.blog, title: data.blog.title || '未命名文章', content: typeof data.blog.content === 'string' ? data.blog.content : '', tags: Array.isArray(data.blog.tags) ? data.blog.tags.filter(tag => typeof tag === 'string') : [] }
    try { contentHtml.value = renderBlogMarkdown(blog.value.content) }
    catch { renderError.value = '正文排版失败，已显示原文。' }
  } catch (error) {
    if (currentRequest !== requestId || error.code === 'ERR_CANCELED' || disposed) return
    errorMessage.value = error?.response?.status === 404 ? '这篇博客不存在或已被删除' : error?.response?.data?.result || (error.code === 'ECONNABORTED' ? '博客加载超时，请重试' : error.message || '博客加载失败，请重试')
  } finally {
    if (currentRequest === requestId && !disposed) { loading.value = false; if (blog.value) await setupReading() }
  }
}
function jump(id) {
  const target = [...(body.value?.querySelectorAll('[id]') || [])].find(node => node.id === id)
  if (target) { target.scrollIntoView({ behavior: smooth(), block: 'start' }); currentHeading.value = id }
}
async function contentClick(event) {
  const button = event.target.closest('.reader-copy-code')
  if (button) {
    try { await navigator.clipboard.writeText(button.parentElement.querySelector('code')?.textContent || ''); showNotice('代码已复制') }
    catch { showNotice('复制失败，请选中代码手动复制') }
    return
  }
  const link = event.target.closest('a[href^="#"]')
  if (!link) return
  event.preventDefault()
  try { jump(decodeURIComponent(link.getAttribute('href').slice(1))) } catch { /* malformed author anchor */ }
}
async function copyLink() {
  try { await navigator.clipboard.writeText(window.location.href); showNotice('文章链接已复制') }
  catch { showNotice('复制失败，请从浏览器地址栏复制链接') }
}
function top() { article.value?.scrollIntoView({ behavior: smooth(), block: 'start' }) }
watch(() => route.params.blog_id, load, { immediate: true })
onMounted(() => {
  compact.value = window.matchMedia('(max-width: 1000px)').matches
  try { reader.value = blogReaderPreferences(localStorage.getItem('blog-reader-preferences')) } catch { /* default reading style */ }
  window.addEventListener('scroll', updateReading, { passive: true, capture: true }); window.addEventListener('resize', updateReading, { passive: true })
})
onBeforeUnmount(() => {
  disposed = true; requestId++; controller?.abort(); resizeObserver?.disconnect(); clearTimeout(noticeTimer)
  if (frame !== null) cancelAnimationFrame(frame)
  window.removeEventListener('scroll', updateReading, true); window.removeEventListener('resize', updateReading)
})
</script>

<template>
  <div class="page-container blog-detail-page" :class="{ 'reader-wide': reader.wide }" :style="{ '--reader-size': `${reader.size}px` }">
    <div v-if="blog && !loading" class="reader-progress" role="progressbar" :aria-valuenow="progress" aria-valuemin="0" aria-valuemax="100" aria-label="文章阅读进度"><span :style="{ transform: `scaleX(${progress / 100})` }"></span></div>
    <nav class="reader-navigation" aria-label="博客导航"><RouterLink :to="{ name: 'blog-index' }">← 博客广场</RouterLink><span> / </span><span>文章详情</span><RouterLink v-if="isAuthor" :to="{ name: 'blog-manage-index' }" class="reader-manage">管理我的文章 ↗</RouterLink></nav>
    <div v-if="loading" class="reader-state" role="status"><span class="loading loading-spinner"></span><span>正在准备阅读…</span></div>
    <section v-else-if="errorMessage" class="reader-state reader-error" role="alert"><h1>暂时无法打开这篇文章</h1><p>{{ errorMessage }}</p><button type="button" class="btn btn-primary" @click="load">重新加载</button></section>
    <div v-else-if="blog" class="reader-layout">
      <article ref="article" class="reader-article">
        <header class="reader-article-header"><div class="reader-kicker">{{ blog.is_public === false ? '🔒 仅自己可见 · 私密文章' : '社区 · 文字与灵感' }}</div><div v-if="blog.tags.length" class="reader-tags"><span v-for="tag in blog.tags" :key="tag"># {{ tag }}</span></div><h1>{{ blog.title }}</h1><div class="reader-byline"><RouterLink v-if="Number(blog.author?.user_id) > 0" :to="{ name: 'user-space-index', params: { user_id: blog.author.user_id } }" class="reader-author"><img v-if="blog.author.photo" :src="mediaUrl(blog.author.photo)" alt="" /><span v-else class="reader-avatar">{{ (blog.author.username || '作').slice(0, 1) }}</span><span>{{ blog.author.username || '未知作者' }}</span></RouterLink><span v-else class="reader-author">{{ blog.author?.username || '未知作者' }}</span><span class="reader-meta"><time :datetime="blog.create_time">{{ dateLabel(blog.create_time) }}</time><span>约 {{ stats.minutes }} 分钟</span><span>{{ stats.characters.toLocaleString() }} 字符</span></span></div><p v-if="updated" class="reader-updated">最后更新于 {{ dateLabel(blog.update_time) }}</p></header>
        <figure v-if="blog.cover_photo && !coverFailed" class="reader-cover"><img :src="mediaUrl(blog.cover_photo)" :alt="blog.title" decoding="async" @error="coverFailed = true" /></figure>
        <div ref="body" class="reader-body" @click="contentClick" @load.capture="updateReading"><template v-if="renderError"><p role="alert" class="blog-render-notice">{{ renderError }}</p><pre class="blog-markdown-fallback">{{ blog.content }}</pre></template><div v-else-if="blog.content.trim()" class="blog-markdown" v-html="contentHtml"></div><p v-else class="blog-empty">这篇博客暂无正文。</p></div>
        <footer class="reader-end"><span class="reader-end-mark" aria-hidden="true">✦</span><p>读到这里，感谢你的时间。</p><div><button type="button" @click="copyLink">分享这篇文章</button><RouterLink :to="{ name: 'blog-index' }">继续探索博客 →</RouterLink></div></footer>
      </article>
      <aside class="reader-sidebar" aria-label="阅读工具"><section class="reader-tool-card"><h2>阅读设置</h2><div class="reader-font-control" role="group" aria-label="正文字号"><button v-for="size in [16, 18, 20]" :key="size" type="button" :aria-pressed="reader.size === size" :aria-label="`正文字号 ${size} 像素`" @click="reader.size = size">{{ size === 16 ? '小' : size === 18 ? '标准' : '大' }}</button></div><button type="button" class="reader-width-button" :aria-pressed="reader.wide" @click="reader.wide = !reader.wide">{{ reader.wide ? '切换舒适行宽' : '切换宽屏阅读' }} ↔</button><div class="reader-progress-label"><span>阅读进度</span><strong>{{ progress }}%</strong></div><progress :value="progress" max="100" aria-label="阅读进度"></progress><div class="reader-tool-actions"><button type="button" @click="copyLink">复制链接</button><button type="button" @click="top">回到开头 ↑</button></div></section>
        <details class="reader-tool-card reader-outline" :open="!compact"><summary><h2>文章目录</h2><span>{{ outline.length }} 节</span></summary><nav v-if="outline.length" aria-label="文章目录"><button v-for="heading in outline" :key="heading.id" type="button" :aria-current="currentHeading === heading.id ? 'location' : undefined" :style="{ paddingLeft: `${.8 + (heading.level - 1) * .65}rem` }" @click="jump(heading.id)">{{ heading.title }}</button></nav><p v-else>本篇以连续正文呈现，静下心来读一读。</p></details>
      </aside>
    </div>
    <div v-if="notice" class="reader-notice" role="status">{{ notice }}</div>
  </div>
</template>

<style scoped>
.site-shell .blog-detail-page.page-container { width: min(calc(100% - 3rem), 1160px); padding: 1.6rem 0 7rem; color: var(--ui-text); }
.reader-navigation { display: flex; align-items: center; flex-wrap: wrap; gap: .65rem; margin-bottom: 1.2rem; padding: .65rem 1rem; background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .65rem); color: var(--ui-muted); font-size: .75rem; }
.reader-navigation a { color: var(--ui-text); } .reader-navigation a:hover { color: var(--ui-primary); } .reader-manage { margin-left: auto; }
.reader-layout { display: grid; grid-template-columns: minmax(0, 1fr) 224px; align-items: start; gap: 1.5rem; }
.reader-article { min-width: 0; overflow: hidden; background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); box-shadow: var(--ui-shadow); scroll-margin-top: 5rem; }
.reader-article-header { padding: clamp(1.5rem, 4vw, 3.5rem) clamp(1.3rem, 4vw, 3.3rem) 1.8rem; }
.reader-kicker { color: var(--ui-muted); font-size: .7rem; letter-spacing: .12em; margin-bottom: 1.2rem; }
.reader-tags { display: flex; flex-wrap: wrap; gap: .5rem; margin-bottom: .9rem; }
.reader-tags span { color: var(--ui-primary); background: var(--ui-control); border: 1px solid var(--ui-border); border-radius: .4rem; font-size: .7rem; padding: .2rem .5rem; overflow-wrap: anywhere; }
.reader-article-header h1 { font-family: inherit; font-size: clamp(1.8rem, 3.2vw, 2.7rem); font-weight: 750; line-height: 1.4; letter-spacing: -.025em; overflow-wrap: anywhere; text-wrap: balance; margin-bottom: 1.6rem; color: var(--ui-text); }
.reader-byline { display: flex; flex-wrap: wrap; align-items: center; gap: .8rem 1.3rem; font-size: .78rem; }
.reader-author { display: inline-flex; align-items: center; gap: .6rem; color: var(--ui-text); font-weight: 600; overflow-wrap: anywhere; }
.reader-author:hover { color: var(--ui-primary); } .reader-author img, .reader-avatar { width: 34px; height: 34px; object-fit: cover; border-radius: 50%; flex-shrink: 0; border: 1px solid var(--ui-border); }
.reader-avatar { display: grid; place-items: center; color: var(--ui-primary); background: var(--ui-control); }
.reader-meta { display: flex; align-items: center; flex-wrap: wrap; gap: .4rem .85rem; color: var(--ui-muted); font-size: .7rem; }
.reader-updated { color: var(--ui-muted); font-size: .65rem; margin: .8rem 0 0; }
.reader-cover { margin: 0 clamp(1.3rem, 4vw, 3.3rem); background: var(--ui-control); border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .65rem); overflow: hidden; }
.reader-cover img { width: 100%; height: auto; max-height: 380px; object-fit: contain; }
.reader-body { padding: 1.5rem clamp(1.3rem, 4vw, 3.3rem) 3rem; min-height: 180px; }
.reader-body :deep(.blog-markdown), .reader-body .blog-markdown-fallback { font-size: var(--reader-size); line-height: 2; }
.reader-body :deep(.blog-markdown p) { margin: 1.15em 0; }
.reader-body :deep(.blog-markdown h2) { margin-top: 2.1em; padding-bottom: .5em; }
.reader-body :deep(.blog-markdown img) { display: block; margin: 1.5rem auto; }
.reader-body :deep(pre) { position: relative; padding-top: 2.8rem; }
.reader-body :deep(.reader-copy-code) { position: absolute; top: .55rem; right: .7rem; border: 1px solid var(--ui-border); background: var(--ui-surface); color: var(--ui-muted); padding: .15rem .55rem; font: .65rem/1.8 var(--site-font, sans-serif); border-radius: .35rem; cursor: pointer; }
.reader-body :deep(.reader-copy-code:hover) { color: var(--ui-text); border-color: var(--ui-primary); }
.reader-body :deep([id]) { scroll-margin-top: 7rem; }
.reader-end { text-align: center; padding: 1.8rem; border-top: 1px solid var(--ui-border); color: var(--ui-muted); font-size: .8rem; background: var(--ui-control); }
.reader-end-mark { color: var(--ui-primary); font-size: 1.4rem; } .reader-end p { margin: .5rem 0 1.2rem; } .reader-end > div { display: flex; justify-content: center; flex-wrap: wrap; gap: .75rem 1.5rem; } .reader-end a, .reader-end button { color: var(--ui-primary); padding: .35rem 0; }
.reader-sidebar { position: sticky; top: 5.5rem; display: grid; gap: 1rem; min-width: 0; max-height: calc(100dvh - 7rem); overflow-y: auto; }
.reader-tool-card { padding: 1.1rem; border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .75rem); background: var(--ui-surface); color: var(--ui-text); }
.reader-tool-card h2 { font-size: .8rem; font-weight: 650; margin: 0; }
.reader-font-control { display: flex; gap: .3rem; background: var(--ui-control); border: 1px solid var(--ui-border); border-radius: .5rem; padding: .2rem; margin-top: 1rem; }
.reader-font-control button { flex: 1; padding: .4rem .1rem; font-size: .75rem; border-radius: .3rem; color: var(--ui-muted); }
.reader-font-control button[aria-pressed="true"] { background: var(--ui-primary); color: var(--ui-on-primary); }
.reader-width-button { width: 100%; color: var(--ui-text); padding: .7rem .2rem; font-size: .7rem; text-align: left; border-bottom: 1px solid var(--ui-border); }
.reader-progress-label { display: flex; justify-content: space-between; font-size: .65rem; color: var(--ui-muted); margin-top: 1rem; }
.reader-tool-card progress { display: block; width: 100%; height: 3px; margin: .6rem 0 .8rem; accent-color: var(--ui-primary); }
.reader-tool-actions { display: flex; justify-content: space-between; gap: .4rem; font-size: .65rem; color: var(--ui-text); } .reader-tool-actions button { padding-block: .4rem; }
.reader-outline summary { display: flex; align-items: center; justify-content: space-between; cursor: pointer; gap: .5rem; } .reader-outline summary span { color: var(--ui-muted); font-size: .65rem; }
.reader-outline summary::after { content: '+'; color: var(--ui-muted); } .reader-outline[open] summary::after { content: '−'; }
.reader-outline nav { max-height: 48dvh; overflow-y: auto; margin: 1rem -.4rem 0; display: grid; gap: .25rem; }
.reader-outline nav button { text-align: left; font-size: .73rem; line-height: 1.7; color: var(--ui-muted); padding: .4rem .5rem; border-left: 2px solid transparent; overflow-wrap: anywhere; }
.reader-outline nav button:hover, .reader-outline nav button[aria-current] { color: var(--ui-primary); border-left-color: var(--ui-primary); background: var(--ui-control); }
.reader-outline p { font-size: .72rem; color: var(--ui-muted); line-height: 1.8; margin-top: .9rem; }
.reader-progress { position: fixed; top: 0; left: 0; right: 0; height: 3px; z-index: 60; pointer-events: none; } .reader-progress span { display: block; width: 100%; height: 100%; background: var(--ui-primary); transform-origin: left; }
.reader-notice { position: fixed; bottom: 7rem; left: 50%; transform: translateX(-50%); z-index: 65; padding: .8rem 1.3rem; background: var(--ui-surface); color: var(--ui-text); border: 1px solid var(--ui-border); box-shadow: var(--ui-shadow); border-radius: var(--ui-radius-sm, .7rem); font-size: .8rem; }
.reader-state { min-height: 45dvh; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1rem; text-align: center; padding: 2rem; background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); color: var(--ui-muted); }
.reader-error h1 { color: var(--ui-text); font-size: 1.35rem; } .blog-detail-page button:focus-visible, .blog-detail-page a:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 3px; }
.site-shell .blog-detail-page.reader-wide { width: min(calc(100% - 3rem), 1400px); }
@media(max-width: 1000px) { .reader-layout { grid-template-columns: minmax(0,1fr); } .reader-sidebar { position: static; grid-row: 1; grid-template-columns: minmax(0,1fr) minmax(0,1fr); max-height: none; overflow: visible; } .reader-outline nav { max-height: 180px; } .reader-font-control { margin-top: .7rem; } .reader-width-button { display: none; } }
@media(max-width: 600px) { .site-shell .blog-detail-page.page-container { width: calc(100% - 1.2rem); padding-top: .8rem; } .reader-sidebar { grid-template-columns: minmax(0,1fr); gap: .6rem; } .reader-tool-card { padding: .85rem; } .reader-sidebar > :first-child { display: grid; grid-template-columns: 1fr 1fr; gap: .5rem 1rem; align-items: center; } .reader-sidebar > :first-child h2 { grid-column: 1; } .reader-font-control { grid-column: 2; grid-row: 1 / 3; margin: 0; } .reader-width-button { padding: .2rem 0; border: 0; font-size: .65rem; } .reader-progress-label, .reader-tool-card progress { display: none; } .reader-tool-actions { grid-column: 1 / -1; } .reader-outline nav { max-height: 130px; margin-top: .6rem; } .reader-article-header { padding: 1.4rem 1.2rem 1.2rem; } .reader-article-header h1 { font-size: 1.85rem; margin-bottom: 1.1rem; } .reader-body { padding: 1rem 1.2rem 2rem; } .reader-cover { margin-inline: 1.2rem; } .reader-navigation { gap: .4rem; padding: .65rem; font-size: .68rem; } .reader-meta { font-size: .65rem; } }
</style>
