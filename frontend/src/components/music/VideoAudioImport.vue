<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import api from '@/js/http/api.js'

const emit = defineEmits(['imported'])
const expanded = ref(false), source = ref(null), creating = ref(false), error = ref(''), notice = ref(''), jobs = ref([])
const emptyForm = () => ({ url: '', title: '', artist: '', album: '', genre: '', cover_url: '' })
const coverAsUrl = ref(false)
const form = ref(emptyForm()), cookieMode = ref('paste'), cookieText = ref(''), cookieFile = ref(null), cookieInput = ref(null)
const coverSource = ref('auto'), coverFile = ref(null), coverPreview = ref(''), coverInput = ref(null)
const limits = ref({ max_bytes: 104857600, max_duration: 3600 })
const active = job => ['queued','analyzing','downloading','converting'].includes(job.status)
const activeCount = computed(() => jobs.value.filter(active).length)
const hasFinished = computed(() => jobs.value.some(job => !active(job)))
const filter = ref('all')
const visibleJobs = computed(() => jobs.value.filter(job => filter.value === 'all' || (filter.value === 'active' ? active(job) : !active(job))))
const labels = { queued:'等待处理', analyzing:'解析视频', downloading:'下载音轨', converting:'转换 MP3', succeeded:'已加入音乐', failed:'导入失败', cancelled:'已取消' }
const pending = ref(null), refreshing = ref(false)
let timer, controller, disposed = false, requestKey = null, revision = 0
const bytes = value => `${(Number(value || 0) / 1024 / 1024).toFixed(1)} MB`
function schedule() { clearTimeout(timer); if (!disposed && activeCount.value) timer = setTimeout(() => { if (!document.hidden) void refresh(); else schedule() }, 2000) }
async function refresh() {
  if (refreshing.value || disposed) return
  refreshing.value = true; controller = new AbortController()
  const currentRevision = revision
  try {
    const { data } = await api.get('/api/music/imports/', { signal: controller.signal, timeout: 15000 })
    if (disposed || currentRevision !== revision) return
    if (data.result !== 'success') throw new Error(data.result)
    const previous = new Map(jobs.value.map(job => [job.id, job.status]))
    jobs.value = data.jobs || []; if (data.limits) limits.value = data.limits
    if (jobs.value.some(job => job.status === 'succeeded' && previous.has(job.id) && previous.get(job.id) !== 'succeeded')) emit('imported')
  } catch (problem) { if (!disposed && problem.code !== 'ERR_CANCELED') error.value = problem?.response?.data?.result || '任务进度暂时无法刷新，可稍后重试' }
  finally { refreshing.value = false; schedule() }
}
function clearCookies() { cookieText.value = ''; cookieFile.value = null; if (cookieInput.value) cookieInput.value.value = '' }
function selectCookieMode(mode) { clearCookies(); cookieMode.value = mode; requestKey = null }
function selectCookieFile(event) {
  requestKey = null; const file = event.target.files?.[0]
  if (file && file.size > 128 * 1024) { error.value = 'Cookie 文件不能超过 128KB'; event.target.value = ''; cookieFile.value = null; return }
  cookieFile.value = file || null
}
function clearCover() {
  if (coverPreview.value) URL.revokeObjectURL(coverPreview.value)
  coverFile.value = null; coverPreview.value = ''; if (coverInput.value) coverInput.value.value = ''
}
function selectCoverSource(value) { clearCover(); form.value.cover_url = ''; coverSource.value = value; requestKey = null }
function selectCover(event) {
  requestKey = null; const file = event.target.files?.[0]
  if (!file) return
  if (!['image/jpeg','image/png','image/webp','image/gif'].includes(file.type) || file.size > 8 * 1024 * 1024) { clearCover(); error.value = '封面请使用不超过 8MB 的 JPG、PNG、WEBP 或 GIF'; event.target.value = ''; return }
  if (coverPreview.value) URL.revokeObjectURL(coverPreview.value)
  coverFile.value = file; coverPreview.value = URL.createObjectURL(file)
}
async function create() {
  if (creating.value || pending.value) return
  if (cookieMode.value === 'paste' && new Blob([cookieText.value]).size > 128 * 1024) { error.value = 'Cookie 内容不能超过 128KB'; return }
  if (coverSource.value === 'file' && !coverFile.value) { error.value = '请选择本地封面图片，或改用视频封面'; return }
  creating.value = true; error.value = ''; notice.value = ''
  requestKey ||= crypto.randomUUID()
  const body = new FormData()
  Object.entries(form.value).forEach(([key, value]) => { if (key !== 'cover_url' || coverSource.value === 'url') body.append(key, value) })
  body.append('request_id', requestKey)
  body.append('cover_as_url', String(coverAsUrl.value))
  if (cookieMode.value === 'file' && cookieFile.value) body.append('cookie_file', cookieFile.value)
  else if (cookieMode.value === 'paste' && cookieText.value.trim()) body.append('cookie_text', cookieText.value)
  if (coverSource.value === 'file' && coverFile.value) body.append('cover', coverFile.value)
  try {
    const { data } = await api.post('/api/music/imports/', body, { timeout: 30000 })
    if (disposed) return
    if (data.result !== 'success') throw new Error(data.result)
    revision++
    jobs.value = [data.job, ...jobs.value.filter(job => job.id !== data.job.id)].slice(0,20)
    requestKey = null; clearCookies(); clearCover(); coverSource.value = 'auto'
    expanded.value = false; form.value = emptyForm(); filter.value = 'all'; notice.value = '任务已加入队列，可以离开页面，后台会继续处理。'; schedule()
  } catch (problem) { if (!disposed) error.value = problem?.response?.status === 413 ? '服务器拒绝了本次封面文件，请缩小图片或检查上传大小限制' : problem?.response?.data?.result || problem.message || '创建任务失败，请重试' }
  finally { creating.value = false }
}
async function retry(job) {
  requestKey = null; clearCookies(); clearCover(); error.value = ''
  form.value = { url:job.url, title:job.title, artist:job.artist, album:job.album, genre:job.genre, cover_url:job.cover_url || '' }
  coverAsUrl.value = Boolean(job.cover_as_url)
  coverSource.value = job.cover_uploaded ? 'file' : job.cover_url ? 'url' : 'auto'
  notice.value = job.cookie_supplied || job.cover_uploaded ? '已填入原任务信息。Cookie 和本地封面已经清理，请按需重新提供后再开始提取。' : '已填入原任务信息，可以补充 Cookie 或调整封面后重试。'
  await open()
}
async function cancel(job) {
  if (pending.value) return
  pending.value = job.id; error.value = ''
  try { const { data } = await api.delete(`/api/music/imports/${job.id}/`); if (data.result !== 'success') throw new Error(data.result); if (!disposed) { revision++; jobs.value = jobs.value.map(item => item.id === job.id ? data.job : item) } }
  catch (problem) { if (!disposed) error.value = problem?.response?.data?.result || '取消失败，请稍后重试' }
  finally { pending.value = null; schedule() }
}
async function removeRecord(job) {
  if (pending.value || active(job)) return
  pending.value = job.id; error.value = ''
  try { const { data } = await api.delete(`/api/music/imports/${job.id}/`); if (data.result !== 'success' || !data.deleted_id) throw new Error(data.result || '记录尚未删除'); if (!disposed) { revision++; jobs.value = jobs.value.filter(item => item.id !== job.id); notice.value = '已删除导入记录，音乐库中的歌曲仍然保留。' } }
  catch (problem) { if (!disposed) error.value = problem?.response?.data?.result || '删除记录失败，请稍后重试' }
  finally { pending.value = null; schedule() }
}
async function clearFinished() {
  if (pending.value || !hasFinished.value || !confirm('清空你所有已结束的导入记录？已导入的音乐会保留，进行中的任务不受影响。')) return
  pending.value = 'clear'; error.value = ''
  try { const { data } = await api.delete('/api/music/imports/'); if (data.result !== 'success') throw new Error(data.result); if (!disposed) { revision++; jobs.value = jobs.value.filter(active); notice.value = `已清空 ${data.deleted_count} 条记录，音乐库中的歌曲仍然保留。` } }
  catch (problem) { if (!disposed) error.value = problem?.response?.data?.result || '清空记录失败，请稍后重试' }
  finally { pending.value = null; schedule() }
}
async function open() { expanded.value = true; await nextTick(); source.value?.focus() }
defineExpose({ open })
onMounted(refresh)
onBeforeUnmount(() => { disposed = true; clearTimeout(timer); controller?.abort(); clearCookies(); clearCover() })
</script>

<template>
  <section class="video-audio-import" aria-label="视频转音乐">
    <header><div><p>VIDEO TO AUDIO</p><h2>从视频里，留下喜欢的声音。</h2><span>输入视频链接，后台提取 MP3 后自动加入音乐库。离开页面也会继续处理。</span></div><button type="button" class="btn btn-outline btn-sm" :aria-expanded="expanded" @click="expanded = !expanded">{{ expanded ? '收起表单 ↑' : '视频链接转音乐 ↗' }}</button></header>
    <div v-if="error" class="video-import-error" role="alert"><span>{{ error }}</span><button type="button" @click="error = ''" aria-label="关闭错误提示">×</button></div>
    <p v-if="notice" class="video-import-notice" role="status">{{ notice }}</p>
    <form v-if="expanded" @submit.prevent="create" @input="requestKey = null">
      <fieldset :disabled="creating">
        <label class="video-source-label">视频 URL<input ref="source" v-model="form.url" type="url" required maxlength="4096" placeholder="https://www.bilibili.com/video/BV..." /></label>
        <div class="video-import-fields"><label>歌曲标题（可选）<input v-model="form.title" maxlength="120" placeholder="留空使用视频标题" /></label><label>歌手 / 创作者（可选）<input v-model="form.artist" maxlength="120" placeholder="留空使用视频作者" /></label><label>专辑（可选）<input v-model="form.album" maxlength="120" placeholder="专辑名称" /></label><label>流派（可选）<input v-model="form.genre" maxlength="40" placeholder="例如：轻音乐" /></label></div>
        <div class="video-input-card">
          <h3>歌曲封面</h3><div class="video-input-choices" role="group" aria-label="封面来源"><button v-for="item in [{id:'auto',name:'视频封面'},{id:'file',name:'本地图片'},{id:'url',name:'图片链接'}]" :key="item.id" type="button" :aria-pressed="coverSource === item.id" @click="selectCoverSource(item.id)">{{ item.name }}</button></div>
          <label v-if="coverSource === 'url'">封面图片 URL<input v-model="form.cover_url" type="url" required maxlength="4096" placeholder="https://example.com/cover.jpg" /></label>
          <label v-if="coverSource === 'url'">封面保存方式<select v-model="coverAsUrl"><option :value="false">下载到本站服务器</option><option :value="true">只保存 URL，前端直接加载</option></select></label>
          <label v-if="coverSource === 'file'">上传本地封面图片<input ref="coverInput" type="file" accept="image/jpeg,image/png,image/webp,image/gif" @change="selectCover" /><small>JPG、PNG、WEBP、GIF，最大 8MB。</small></label>
          <div v-if="coverPreview" class="video-cover-preview"><img :src="coverPreview" alt="本地封面预览" /><span>{{ coverFile.name }}</span><button type="button" @click="clearCover">移除图片</button></div>
          <p v-if="coverSource === 'auto'" class="video-input-help">自动尝试使用视频封面，也可以在导入后编辑歌曲更换封面。</p>
        </div>
        <details class="video-input-card video-cookie-panel">
          <summary><strong>平台 Cookie（可选）</strong><span>需要登录的视频可在这里提供</span></summary>
          <p class="video-input-help">只提交当前视频网站的 Cookie，最大 128KB。Cookie 会临时上传到本站供本次任务使用，任务结束后自动清理；不会保存到浏览器草稿或返回到历史记录。</p>
          <div class="video-input-choices" role="group" aria-label="Cookie 提交方式"><button type="button" :aria-pressed="cookieMode === 'paste'" @click="selectCookieMode('paste')">粘贴内容</button><button type="button" :aria-pressed="cookieMode === 'file'" @click="selectCookieMode('file')">上传 cookies.txt</button></div>
          <label v-if="cookieMode === 'paste'">粘贴完整 Netscape Cookie 文本<textarea v-model="cookieText" rows="5" maxlength="131072" autocomplete="off" spellcheck="false" placeholder="# Netscape HTTP Cookie File&#10;粘贴扩展导出的完整内容，保留制表符分隔。"></textarea></label>
          <label v-else>上传 Cookie 文件<input ref="cookieInput" type="file" accept=".txt,text/plain" @change="selectCookieFile" /><small v-if="cookieFile">已选择：{{ cookieFile.name }}</small></label>
          <button v-if="cookieText || cookieFile" type="button" class="video-import-refresh" @click="clearCookies">清除本次 Cookie</button>
          <details class="video-cookie-guide"><summary>如何用 Get cookies.txt LOCALLY 0.7.2 导出？</summary><ol><li>安装 <a href="https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc" target="_blank" rel="noopener noreferrer">Get cookies.txt LOCALLY</a>，打开并登录目标视频网站。</li><li>停留在视频页面，打开扩展，Export Format 选择 Netscape。</li><li>用 Export 导出当前站点，或用 Copy 复制当前站点内容；不要导出所有网站的 Cookie。</li><li>在这里上传 cookies.txt 或粘贴完整文本，然后开始提取。Cookie 失效时重新登录、重新导出，再编辑重试。</li></ol><p>只能使用你有权访问的视频。有效 Cookie 仍可能受视频权限、服务器网络或平台限制影响。</p></details>
        </details>
        <div class="video-import-submit"><p>最长 {{ Math.floor(limits.max_duration / 60) }} 分钟，音轨不超过 {{ bytes(limits.max_bytes) }}。不提供 Cookie 时匿名访问。暂不支持直播和整张播放列表。</p><button type="submit" class="btn btn-primary btn-sm" :disabled="creating || pending !== null || !form.url.trim()">{{ creating ? '正在创建…' : '开始提取音频' }}</button></div>
      </fieldset>
    </form>
    <details v-if="jobs.length" class="video-import-jobs" open>
      <summary><span>导入任务 · 最近 {{ jobs.length }} 条</span><span>{{ activeCount ? `${activeCount} 个处理中` : '任务记录' }}</span></summary>
      <div class="video-record-toolbar"><div class="video-input-choices" role="group" aria-label="任务记录筛选"><button v-for="item in [{id:'all',name:'全部'},{id:'active',name:'进行中'},{id:'ended',name:'已结束'}]" :key="item.id" type="button" :aria-pressed="filter === item.id" @click="filter = item.id">{{ item.name }}</button></div><button type="button" class="video-import-refresh" :disabled="!hasFinished || pending !== null" @click="clearFinished">{{ pending === 'clear' ? '清空中…' : '清空已结束记录' }}</button></div>
      <p class="video-input-help">删除记录不会删除已导入的歌曲。进行中的任务请先取消，再删除记录。</p>
      <div class="video-job-list" tabindex="0" aria-label="可滚动的导入任务列表">
        <article v-for="job in visibleJobs" :key="job.id" class="video-import-job">
          <div class="video-job-heading"><div><strong>{{ job.title || job.site || '视频音频' }}</strong><span>{{ job.site }}<template v-if="job.artist"> · {{ job.artist }}</template><template v-if="job.cookie_supplied"> · 本次用户 Cookie</template><template v-if="job.cover_uploaded"> · 本地封面</template></span></div><b>{{ labels[job.status] || job.status }}</b></div>
          <progress v-if="active(job)" :value="job.progress" max="100" class="progress progress-primary" :aria-label="`${job.title || '视频音频'}导入进度`"></progress>
          <div class="video-job-bottom"><p>{{ job.message }}<span v-if="job.status === 'failed'" class="video-diagnostic">编号：{{ job.id }} · 错误：{{ job.error_code || 'UNKNOWN' }} · yt-dlp：{{ job.extractor_version || '待更新 worker' }}</span><template v-if="job.status === 'downloading'"> · {{ bytes(job.downloaded_bytes) }}<template v-if="job.total_bytes"> / {{ bytes(job.total_bytes) }}</template><template v-if="job.eta_seconds"> · 约剩 {{ job.eta_seconds }} 秒</template></template></p><span v-if="active(job)">{{ job.progress }}%</span><button v-if="active(job)" type="button" :disabled="pending !== null" @click="cancel(job)">{{ pending === job.id ? '取消中…' : '取消' }}</button><template v-else><button v-if="['failed','cancelled'].includes(job.status)" type="button" :disabled="creating || pending !== null" @click="retry(job)">重试</button><button type="button" :disabled="pending !== null" @click="removeRecord(job)">{{ pending === job.id ? '删除中…' : '删除记录' }}</button></template></div>
        </article><p v-if="!visibleJobs.length" class="video-input-help">当前筛选下没有任务。</p>
      </div>
    </details>
    <button v-if="jobs.length || error" type="button" class="video-import-refresh" :disabled="refreshing" @click="refresh">{{ refreshing ? '刷新中…' : '刷新任务状态' }}</button>
  </section>
</template>

<style scoped>
.video-diagnostic { display:block; font-family:ui-monospace,monospace; font-size:.63rem; margin-top:.35rem; user-select:text; overflow-wrap:anywhere; }

.video-audio-import { color: var(--ui-text); background: var(--ui-surface); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); padding: 1.3rem 1.5rem; margin-bottom: 1.5rem; }
.video-audio-import > header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 1rem; }
.video-audio-import header p { color: var(--ui-primary); letter-spacing: .14em; font-size: .58rem; } .video-audio-import header h2 { font-size: 1.2rem; font-weight: 650; margin: .4rem 0; } .video-audio-import header span { color: var(--ui-muted); font-size: .72rem; }
.video-audio-import form { padding-top: 1.3rem; margin-top: 1rem; border-top: 1px solid var(--ui-border); } .video-audio-import fieldset { display: grid; gap: .8rem; }
.video-audio-import label { display: grid; gap: .4rem; min-width: 0; font-size: .73rem; color: var(--ui-text); } .video-audio-import input { width: 100%; padding: .65rem .8rem; border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm, .6rem); background: var(--ui-control); color: var(--ui-text); outline: 0; font-family: inherit; font-size: .8rem; } .video-audio-import input::placeholder { color: var(--ui-muted); }
.video-import-fields { display: grid; grid-template-columns: 1fr 1fr; gap: .8rem; }
.video-import-submit { display: flex; justify-content: space-between; align-items: center; gap: 1rem; } .video-import-submit p { color: var(--ui-muted); font-size: .65rem; line-height: 1.8; max-width: 75%; }
.video-import-error { display: flex; justify-content: space-between; gap: 1rem; color: var(--ui-text); background: var(--ui-control); border-left: 3px solid var(--ui-primary); padding: .65rem .8rem; margin-top: 1rem; font-size: .75rem; }
.video-import-jobs { padding-top: 1rem; } .video-import-jobs summary { display: flex; justify-content: space-between; gap: 1rem; cursor: pointer; color: var(--ui-muted); font-size: .7rem; } .video-import-jobs summary::after { content: '⌄'; }
.video-import-job { padding: 1rem 0; border-bottom: 1px solid var(--ui-border); } .video-job-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 1rem; } .video-job-heading > div { display: grid; min-width: 0; gap: .35rem; } .video-job-heading strong { font-size: .83rem; font-weight: 550; overflow-wrap: anywhere; } .video-job-heading span { color: var(--ui-muted); font-size: .62rem; } .video-job-heading > b { color: var(--ui-primary); font-size: .66rem; font-weight: 500; white-space: nowrap; } .video-import-job progress { height: 4px; width: 100%; margin-top: .8rem; }
.video-job-bottom { display: flex; align-items: center; gap: .7rem; margin-top: .6rem; font-size: .65rem; color: var(--ui-muted); } .video-job-bottom p { flex: 1; min-width: 0; overflow-wrap: anywhere; } .video-job-bottom button { color: var(--ui-text); border: 1px solid var(--ui-border); border-radius: .4rem; background: var(--ui-control); padding: .2rem .55rem; }
.video-import-refresh { color: var(--ui-primary); padding-top: .8rem; font-size: .68rem; } .video-audio-import :is(input,button):focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
.video-input-card { padding: .9rem 1rem; border: 1px solid var(--ui-border); border-radius: var(--ui-radius-sm,.7rem); background: var(--ui-control); }
.video-input-card h3, .video-cookie-panel > summary strong { color: var(--ui-text); font-weight: 600; font-size: .8rem; }
.video-input-choices { display: flex; align-items: center; flex-wrap: wrap; gap: .4rem; margin-block: .65rem; }
.video-input-choices button { padding: .35rem .65rem; border: 1px solid var(--ui-border); border-radius: .4rem; color: var(--ui-text); background: var(--ui-surface); font-size: .7rem; }
.video-input-choices button[aria-pressed=true] { border-color: var(--ui-primary); color: var(--ui-on-primary); background: var(--ui-primary); }
.video-input-help, .video-input-card small { color: var(--ui-muted); font-size: .66rem; line-height: 1.9; }
.video-cookie-panel > summary { cursor: pointer; display: flex; align-items: center; flex-wrap: wrap; gap: .5rem; }
.video-cookie-panel > summary > span { color: var(--ui-muted); font-size: .65rem; }
.video-cookie-panel > p { margin-top: .75rem; }
.video-cookie-panel textarea { width: 100%; resize: vertical; min-height: 100px; max-height: 240px; border: 1px solid var(--ui-border); border-radius: .5rem; background: var(--ui-surface); color: var(--ui-text); padding: .7rem; font: .72rem/1.8 ui-monospace,monospace; overflow-wrap: anywhere; }
.video-cookie-guide { margin-top: .8rem; font-size: .7rem; line-height: 1.9; color: var(--ui-muted); }
.video-cookie-guide summary { cursor: pointer; color: var(--ui-primary); } .video-cookie-guide ol { list-style: decimal; padding-left: 1.2rem; margin-block: .6rem; } .video-cookie-guide a { color: var(--ui-primary); text-decoration: underline; }
.video-cover-preview { display: flex; align-items: center; gap: .7rem; margin-top: .7rem; font-size: .68rem; color: var(--ui-muted); } .video-cover-preview img { width: 70px; height: 70px; border-radius: .5rem; object-fit: cover; } .video-cover-preview span { min-width: 0; overflow-wrap: anywhere; } .video-cover-preview button { color: var(--ui-primary); margin-left: auto; white-space: nowrap; }
.video-import-notice { color: var(--ui-muted); font-size: .73rem; line-height: 1.8; padding-top: .8rem; }
.video-record-toolbar { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: .5rem; }
.video-record-toolbar .video-import-refresh { padding: 0; } .video-job-list { max-height: 360px; overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-color: var(--ui-border) transparent; padding-right: .35rem; margin-top: .5rem; }
.video-job-bottom { flex-wrap: wrap; } .video-job-bottom button { white-space: nowrap; } .video-job-bottom p { min-width: min(100%,160px); }
@media(max-width: 600px) { .video-audio-import { padding: 1rem; } .video-import-fields { grid-template-columns: 1fr; } .video-import-submit { flex-direction: column; align-items: stretch; gap: .6rem; } .video-import-submit p { max-width: none; } .video-audio-import header h2 { font-size: 1.08rem; } }
</style>
