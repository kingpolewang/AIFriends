import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { computed, createRenderer, effectScope, h, nextTick, reactive, ref } from 'vue'
import { normalizeSearch, scopeForRoute, searchLocation } from '../src/js/utils/search.js'
import { usePagedSearch } from '../src/js/utils/paged_search.js'

const deferred = () => { let resolve, reject; const promise = new Promise((a,b) => { resolve = a; reject = b }); return { promise, resolve, reject } }
const settle = async () => { await new Promise(resolve => setTimeout(resolve, 5)); await nextTick() }
const result = (rows, more = false) => ({ data: { result: 'success', rows, has_more: more } })
function searchState(query = ref('old')) {
  const scope = effectScope(); let state
  scope.run(() => { const normalized = computed(() => normalizeSearch(query.value)); state = usePagedSearch({ url: '/api/search/', key: 'rows', sources: [normalized], params: () => ({ q: normalized.value }), pageSize: 2 }) })
  return { scope, state, query }
}

test('search scopes are explicit and URL updates preserve only the destination page filters', () => {
  assert.equal(scopeForRoute('blog-detail'), 'blogs'); assert.equal(scopeForRoute('friend-index'), 'friends')
  assert.equal(scopeForRoute('multi-agent-chat'), null)
  assert.equal(normalizeSearch(['unexpected', 'array']), '')
  assert.equal(normalizeSearch('  ＡＩ\n 音乐  '), 'AI 音乐')
  assert.deepEqual(searchLocation('music', ' 晚风 ', { name: 'music-index', query: { q: 'old', listen: '3', sort: 'popular' } }), { name: 'music-index', query: { q: '晚风', listen: '3', sort: 'popular' } })
  assert.deepEqual(searchLocation('blogs', ' 晚风 ', { name: 'music-index', query: { listen: '3', sort: 'popular' } }), { name: 'blog-index', query: { q: '晚风' } })
  assert.deepEqual(searchLocation('music', ' ', { name: 'music-index', query: { q: 'old', listen: '3' } }), { name: 'music-index', query: { listen: '3' } })
  assert.throws(() => searchLocation('blogs', 'x'.repeat(81), { query: {} }), /80/)
  assert.throws(() => searchLocation('blogs', 'a '.repeat(9), { query: {} }), /8/)
})

test('new queries abort previous requests and ignore stale responses and stale loading changes', async () => {
  const calls = []
  globalThis.__musicApi = { get(url, options) { const pending = deferred(); calls.push({ options, ...pending }); return pending.promise } }
  const { state, query, scope } = searchState()
  try {
    query.value = 'new'; await nextTick()
    assert.equal(calls[0].options.signal.aborted, true); assert.equal(calls[1].options.params.items_count, 0)
    calls[0].resolve(result([{ id: 1, title: 'old result' }])); await settle()
    assert.equal(state.loading.value, true); assert.deepEqual(state.items.value, [])
    calls[1].resolve(result([{ id: 2, title: 'new result' }])); await settle()
    assert.equal(state.items.value[0].title, 'new result'); assert.equal(state.loading.value, false)
    query.value = 'last'; await nextTick(); scope.stop()
    assert.equal(calls[2].options.signal.aborted, true)
    calls[2].resolve(result([{ id: 3 }])); await settle()
    assert.equal(state.items.value.length, 0)
  } finally { scope.stop() }
})

test('pagination prevents duplicate clicks, retries the same offset and deduplicates overlapping pages', async () => {
  const calls = []
  globalThis.__musicApi = { get(url, options) { const pending = deferred(); calls.push({ options, ...pending }); return pending.promise } }
  const { state, scope } = searchState()
  try {
    await state.loadMore(); assert.equal(calls.length, 1)
    calls[0].reject({ response: { data: { result: '连接暂时失败' } } }); await settle()
    assert.equal(state.error.value, '连接暂时失败'); assert.equal(state.hasMore.value, true)
    const retry = state.loadMore(); assert.equal(calls[1].options.params.items_count, 0)
    calls[1].resolve(result([{ id: 1 }, { id: 2 }], true)); await retry
    const more = state.loadMore(); assert.equal(calls[2].options.params.items_count, 2)
    calls[2].resolve(result([{ id: 2 }, { id: 3 }], true)); await more
    assert.deepEqual(state.items.value.map(row => row.id), [1, 2, 3])
    state.remove(2)
    const final = state.loadMore(); assert.equal(calls[3].options.params.items_count, 3)
    calls[3].resolve(result([])); await final
    assert.equal(state.hasMore.value, false); await state.loadMore(); assert.equal(calls.length, 4)
  } finally { scope.stop() }
})

test('cosmetic whitespace changes do not refetch results and old errors do not replace a new query', async () => {
  const calls = []
  globalThis.__musicApi = { get(url, options) { const pending = deferred(); calls.push({ options, ...pending }); return pending.promise } }
  const { state, query, scope } = searchState(ref('AI 音乐'))
  try {
    query.value = '  AI   音乐 '; await nextTick(); assert.equal(calls.length, 1)
    query.value = '新查询'; await nextTick()
    calls[0].reject(new Error('旧错误')); await settle(); assert.equal(state.error.value, '')
    calls[1].resolve(result([{ id: 1 }])); await settle(); assert.equal(state.items.value.length, 1)
  } finally { scope.stop() }
})

let code = compileScript(parse(readFileSync(new URL('../src/components/navbar/SearchBar.vue', import.meta.url), 'utf8')).descriptor, { id: 'search-bar-test', inlineTemplate: true }).content
  .replace(/from (["'])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import \{([^}]+)\} from ['"]vue-router['"]/, `const useRoute = () => globalThis.__searchRoute, useRouter = () => globalThis.__searchRouter, isNavigationFailure = () => false, NavigationFailureType = { aborted: 4 }`)
const SearchBar = (await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
function mountBar(Component = SearchBar) {
  const root = { children: [] }
  const renderer = createRenderer({
    createElement: tag => ({ tag, props: {}, children: [], options: [], style: {}, value: '', addEventListener() {}, removeEventListener() {} }),
    createText: text => ({ text }), createComment: text => ({ text }), setText: (node, text) => { node.text = text }, setElementText: (node, text) => { node.text = text },
    parentNode: node => node?.parent, nextSibling: node => node?.parent?.children[node.parent.children.indexOf(node) + 1] || null,
    patchProp(node, key, previous, value) { node.props[key] = value; if (key === 'value') node.value = value },
    insert(node, parent, anchor) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; if (index < 0) parent.children.push(node); else parent.children.splice(index, 0, node) },
    remove(node) { if (node?.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1) },
  })
  const app = renderer.createApp({ render: () => h(Component) }); app.mount(root)
  const all = (node = root) => [node, ...(node.children || []).flatMap(item => all(item))]
  return { app, all, input: () => all().find(node => node.tag === 'input'), select: () => all().find(node => node.tag === 'select'), submit: () => all().find(node => node.tag === 'form').props.onSubmit({ preventDefault() {} }) }
}

test('the actual search bar follows page scope, protects IME and submits the chosen category', async () => {
  const originalDocument = globalThis.document; globalThis.document = { activeElement: null }
  const navigations = []
  globalThis.__searchRoute = reactive({ name: 'blog-index', query: { q: '初始' } })
  globalThis.__searchRouter = { push: async target => { navigations.push(target) } }
  const view = mountBar()
  try {
    assert.equal(view.input().value, '初始'); assert.match(view.input().props.placeholder, /正文/)
    view.input().props['onUpdate:modelValue'](' 新 关键字 ')
    view.input().props.onCompositionstart(); await view.submit(); assert.equal(navigations.length, 0)
    view.input().props.onCompositionend(); await view.submit(); assert.equal(navigations[0].query.q, '新 关键字')
    view.select().props['onUpdate:modelValue']('music'); await nextTick(); await view.submit()
    assert.equal(navigations[1].name, 'music-index'); assert.match(view.input().props.placeholder, /歌词/)
    globalThis.__searchRoute.name = 'friend-index'; globalThis.__searchRoute.query = {}; await nextTick()
    assert.match(view.input().props.placeholder, /全部好友/); assert.equal(view.input().value, '')
  } finally { view.app.unmount(); globalThis.document = originalDocument }
})

test('clearing an unsubmitted search draft does not navigate or fetch another category', async () => {
  const originalDocument = globalThis.document; globalThis.document = { activeElement: null }
  let navigations = 0
  globalThis.__searchRoute = reactive({ name: 'homepage-index', query: {} })
  globalThis.__searchRouter = { push: async () => { navigations++ } }
  const view = mountBar()
  try {
    view.select().props['onUpdate:modelValue']('music'); view.input().props['onUpdate:modelValue']('草稿'); await nextTick()
    await view.all().find(node => node.props?.['aria-label'] === '清除搜索条件').props.onClick(); await nextTick()
    assert.equal(navigations, 0); assert.equal(view.input().value, '')
  } finally { view.app.unmount(); globalThis.document = originalDocument }
})

let musicCode = compileScript(parse(readFileSync(new URL('../src/views/music/MusicIndex.vue', import.meta.url), 'utf8')).descriptor, { id: 'music-library-test', inlineTemplate: true }).content
  .replace(/from (["'])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import \{ useRoute, useRouter \} from ['"]vue-router['"]/, 'const useRoute = () => globalThis.__searchRoute, useRouter = () => globalThis.__searchRouter')
  .replace(/import \{ onBeforeRouteLeave \} from ['"]vue-router['"]/, 'const onBeforeRouteLeave = () => {}')
  .replace(/import \{ useMusicStore \} from [^\n]+/, 'const useMusicStore = () => globalThis.__searchMusic')
for (const name of ['CollapsiblePanel', 'ImageUrlInput', 'VideoAudioImport', 'SearchResults', 'ListeningRooms', 'PlaybackMode']) musicCode = musicCode.replace(new RegExp(`import ${name} from [^\\n]+`), `const ${name} = { render: () => null }`)
const MusicLibrary = (await import(`data:text/javascript,${encodeURIComponent(musicCode)}`)).default

test('editing a lightweight song fetches full lyrics before save and preserves the original lyrics', async () => {
  const originalDocument = globalThis.document, originalStorage = globalThis.localStorage
  globalThis.document = { activeElement: null }; globalThis.localStorage = { getItem: () => null }
  const summary = { id: 1, title: '测试歌曲', artist: '歌手', can_edit: true }, full = { ...summary, lyrics: '必须保留的原有歌词' }
  let saves = 0
  globalThis.__searchRoute = reactive({ name: 'music-index', query: {} }); globalThis.__musicUser = { id: 1 }
  globalThis.__searchMusic = { roomBusy: false, current: null, listeningRoom: null, getSongDetails: async () => full, rememberSongDetails() {} }
  globalThis.__musicApi = {
    get: async url => ({ data: url.includes('playlists') ? { result: 'success', playlists: [] } : { result: 'success', songs: [summary], has_more: false } }),
    patch: async (url, body) => { saves++; assert.equal(body.get('lyrics'), full.lyrics); return { data: { result: 'success', song: full } } },
  }
  const view = mountBar(MusicLibrary)
  try {
    await settle()
    await view.all().find(node => node.tag === 'button' && node.text === '编辑歌曲信息').props.onClick(); await nextTick()
    assert.ok(view.all().some(node => node.tag === 'textarea' && node.value === full.lyrics))
    await view.all().find(node => node.tag === 'button' && node.text === '保存').props.onClick(); assert.equal(saves, 1)
  } finally { view.app.unmount(); globalThis.document = originalDocument; globalThis.localStorage = originalStorage }
})

test('failed full-song reads keep the edit dialog closed instead of offering a blank lyric field', async () => {
  const originalDocument = globalThis.document, originalStorage = globalThis.localStorage
  globalThis.document = { activeElement: null }; globalThis.localStorage = { getItem: () => null }
  globalThis.__searchRoute = reactive({ name: 'music-index', query: {} }); globalThis.__musicUser = { id: 1 }
  globalThis.__searchMusic = { roomBusy: false, current: null, listeningRoom: null, getSongDetails: async () => { throw new Error('offline') } }
  globalThis.__musicApi = { get: async url => ({ data: url.includes('playlists') ? { result: 'success', playlists: [] } : { result: 'success', songs: [{ id: 1, title: '歌曲', can_edit: true }], has_more: false } }) }
  const view = mountBar(MusicLibrary)
  try {
    await settle(); await view.all().find(node => node.tag === 'button' && node.text === '编辑歌曲信息').props.onClick(); await nextTick()
    assert.ok(view.all().some(node => node.text === '无法读取完整歌曲信息，请重试后编辑'))
    assert.ok(view.all().filter(node => node.tag === 'dialog').every(node => !node.props.open))
  } finally { view.app.unmount(); globalThis.document = originalDocument; globalThis.localStorage = originalStorage }
})
