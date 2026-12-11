import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, ref } from 'vue'
import { imageFileFromUrl } from '../src/js/utils/image_file.js'

const originalDocument = globalThis.document
globalThis.document = { hidden: false, activeElement: null }
test.after(() => { globalThis.document = originalDocument })

async function component(path) {
  const code = compileScript(parse(readFileSync(new URL(path, import.meta.url), 'utf8')).descriptor,
    { id: path, inlineTemplate: true }).content.replace(/from (["'])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  return (await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
}
const ImageInput = await component('../src/components/common/ImageUrlInput.vue')
const VideoImport = await component('../src/components/music/VideoAudioImport.vue')
const settle = async () => { await new Promise(resolve => setTimeout(resolve, 5)); await nextTick() }
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done }); return { promise, resolve } }
const job = (status = 'queued') => ({ id: 'test-job', title: '测试视频', site: 'www.bilibili.com', status, progress: 12, message: '正在处理', url: 'https://www.bilibili.com/video/test' })
function mount(Component, props = {}) {
  const root = { children: [] }, child = ref(null)
  const all = (node = root) => [node, ...(node.children || []).flatMap(item => all(item))]
  const renderer = createRenderer({
    createElement: tag => ({ tag, props: {}, style: {}, children: [], options: [], value: '', addEventListener() {}, removeEventListener() {}, focus() {} }),
    createText: text => ({ text }), createComment: text => ({ text }), setText: (node, text) => { node.text = text }, setElementText: (node, text) => { node.text = text },
    parentNode: node => node.parent, nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
    patchProp(node, key, previous, value) { node.props[key] = value; if (key === 'value') node.value = value },
    insert(node, parent, anchor) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; if (index < 0) parent.children.push(node); else parent.children.splice(index, 0, node) },
    remove(node) { if (node?.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1) },
  })
  const app = renderer.createApp({ render: () => h(Component, { ref: child, ...props }) }); app.mount(root)
  return { app, all, child, button: text => all().find(node => node.tag === 'button' && node.text?.trim() === text) }
}

test('image URL import validates schemes and rejects HTML or oversized responses', async () => {
  let calls = 0
  globalThis.__musicApi = { async post() { calls++; return { data: new Blob(['<html>']), headers: { 'content-type': 'text/html' } } } }
  await assert.rejects(imageFileFromUrl('file:///etc/passwd'), /HTTP/)
  await assert.rejects(imageFileFromUrl('https://user:pass@example.com/a'), /HTTP/)
  assert.equal(calls, 0)
  await assert.rejects(imageFileFromUrl('https://example.com/image'), /未返回图片/)
  globalThis.__musicApi.post = async () => ({ data: new Blob([new Uint8Array(8 * 1024 * 1024 + 1)]), headers: { 'content-type': 'image/png' } })
  await assert.rejects(imageFileFromUrl('https://example.com/a.png'), /8MB/)
})

test('image URL import preserves image type and decodes JSON errors delivered as blobs', async () => {
  globalThis.__musicApi = { async post(url, data, options) {
    assert.equal(url, '/api/media/image-from-url/'); assert.equal(data.url, 'https://example.com/a.gif'); assert.equal(options.responseType, 'blob')
    return { data: new Blob(['GIF89a'], { type: 'image/gif' }), headers: { 'content-type': 'image/gif' } }
  } }
  const file = await imageFileFromUrl('https://example.com/a.gif')
  assert.equal(file.type, 'image/gif'); assert.equal(file.name, 'remote-image.gif')
  globalThis.__musicApi.post = async () => { throw { response: { data: new Blob([JSON.stringify({ result: '不支持内网链接' })]) } } }
  await assert.rejects(imageFileFromUrl('https://example.com/a.gif'), error => error.message === '不支持内网链接')
})

test('image input blocks duplicate imports, emits a file and revokes previews on leave', async () => {
  const pending = deferred(), busy = [], selected = [], revoked = [], saved = { create: URL.createObjectURL, revoke: URL.revokeObjectURL }
  let calls = 0
  URL.createObjectURL = () => 'blob:test-image'; URL.revokeObjectURL = value => revoked.push(value)
  globalThis.__musicApi = { post() { calls++; return pending.promise } }
  const view = mount(ImageInput, { onBusy: value => busy.push(value), onSelect: file => selected.push(file) })
  try {
    view.all().find(node => node.tag === 'input').props['onUpdate:modelValue']('https://example.com/a.png'); await nextTick()
    const click = view.button('导入图片').props.onClick, request = click(); await click(); assert.equal(calls, 1)
    pending.resolve({ data: new Blob(['png'], { type: 'image/png' }), headers: { 'content-type': 'image/png' } }); await request; await settle()
    assert.deepEqual(busy, [true, false]); assert.equal(selected[0].type, 'image/png')
    view.app.unmount(); assert.deepEqual(revoked, ['blob:test-image'])
  } finally { view.app.unmount(); URL.createObjectURL = saved.create; URL.revokeObjectURL = saved.revoke }
})

test('leaving an unfinished image import aborts it and releases the parent save guard', async () => {
  const busy = []; let signal
  globalThis.__musicApi = { post(url, data, options) { signal = options.signal; return new Promise((resolve, reject) => signal.addEventListener('abort', () => reject({ code: 'ERR_CANCELED' }))) } }
  const view = mount(ImageInput, { onBusy: value => busy.push(value) })
  view.all().find(node => node.tag === 'input').props['onUpdate:modelValue']('https://example.com/a.png'); await nextTick()
  const request = view.button('导入图片').props.onClick(); view.app.unmount(); await request
  assert.equal(signal.aborted, true); assert.deepEqual(busy, [true, false])
})

test('blog image URL mode only emits the URL and never uploads or downloads an image', async () => {
  const selected = [], busy = []
  globalThis.__musicApi = { post() { throw new Error('A linked blog image must not call the server') } }
  const view = mount(ImageInput, { allowServerImport: false, onSelect: value => selected.push(value), onBusy: value => busy.push(value) })
  try {
    view.all().find(node => node.tag === 'input').props['onUpdate:modelValue']('https://images.example/blog-cover.png')
    await nextTick(); await view.button('导入图片').props.onClick(); await nextTick()
    assert.deepEqual(selected, ['https://images.example/blog-cover.png']); assert.deepEqual(busy,[true,false])
    assert.equal(view.all().find(node => node.tag === 'select'), undefined)
    assert.ok(view.all().some(node => node.props?.src === selected[0]))
  } finally { view.app.unmount() }
})

test('a stale job refresh cannot erase a task just created; duplicate submits are blocked', async () => {
  const savedDocument = globalThis.document; globalThis.document = { hidden: false }
  const stale = deferred(), creation = deferred(); let posts = 0
  globalThis.__musicApi = { get: () => stale.promise, post() { posts++; return creation.promise } }
  const view = mount(VideoImport)
  try {
    await view.child.value.open(); await nextTick()
    view.all().find(node => node.tag === 'input').props['onUpdate:modelValue']('https://www.bilibili.com/video/test'); await nextTick()
    const submit = view.all().find(node => node.tag === 'form').props.onSubmit
    const request = submit({ preventDefault() {} }); await submit({ preventDefault() {} }); assert.equal(posts, 1)
    creation.resolve({ data: { result: 'success', job: job() } }); await request
    stale.resolve({ data: { result: 'success', jobs: [] } }); await settle()
    assert.ok(view.all().some(node => node.text === '测试视频'))
  } finally { view.app.unmount(); globalThis.document = savedDocument }
})

test('completion refreshes the library once; cancellation is not undone by a stale refresh', async () => {
  const savedDocument = globalThis.document; globalThis.document = { hidden: false }
  let imported = 0
  globalThis.__musicApi = { get: async () => ({ data: { result: 'success', jobs: [job()] } }) }
  const view = mount(VideoImport, { onImported: () => imported++ })
  try {
    await settle()
    const stale = deferred(); globalThis.__musicApi.get = () => stale.promise
    const refresh = view.button('刷新任务状态').props.onClick()
    globalThis.__musicApi.delete = async () => ({ data: { result: 'success', job: job('cancelled') } })
    await view.button('取消').props.onClick()
    stale.resolve({ data: { result: 'success', jobs: [job()] } }); await refresh; await settle()
    assert.ok(view.all().some(node => node.text === '已取消')); assert.equal(view.button('取消'), undefined)
    globalThis.__musicApi.get = async () => ({ data: { result: 'success', jobs: [job('succeeded')] } })
    await view.button('刷新任务状态').props.onClick(); await settle()
    await view.button('刷新任务状态').props.onClick(); await settle()
    assert.equal(imported, 1)
  } finally { view.app.unmount(); globalThis.document = savedDocument }
})

test('video import sends Cookie text and a local cover as multipart; accepted input is cleared', async () => {
  const cookie = '# Netscape HTTP Cookie File\n.bilibili.com\tTRUE\t/\tTRUE\t0\tsession\tfixture-only\n'
  const revoked = [], saved = { create: URL.createObjectURL, revoke: URL.revokeObjectURL }
  let body, options
  URL.createObjectURL = () => 'blob:local-cover'; URL.revokeObjectURL = url => revoked.push(url)
  globalThis.__musicApi = {
    get: async () => ({ data: { result: 'success', jobs: [] } }),
    async post(url, data, config) { assert.equal(url, '/api/music/imports/'); body = data; options = config; return { data: { result: 'success', job: job() } } },
  }
  const view = mount(VideoImport)
  try {
    await settle(); await view.child.value.open()
    view.all().find(node => node.props?.type === 'url').props['onUpdate:modelValue']('https://www.bilibili.com/video/test')
    view.all().find(node => node.tag === 'textarea').props['onUpdate:modelValue'](cookie)
    view.button('本地图片').props.onClick(); await nextTick()
    const cover = new File(['fixture-image'], 'cover.png', { type: 'image/png' })
    view.all().find(node => node.props?.accept?.startsWith('image/')).props.onChange({ target: { files: [cover] } }); await nextTick()
    await view.all().find(node => node.tag === 'form').props.onSubmit({ preventDefault() {} }); await settle()
    assert.ok(body instanceof FormData); assert.equal(body.get('cookie_text'), cookie)
    assert.equal(body.get('cookie_file'), null); assert.equal(body.get('cover_url'), null)
    assert.equal(body.get('cover').name, 'cover.png'); assert.equal(await body.get('cover').text(), 'fixture-image')
    assert.match(body.get('request_id'), /^[a-f\d-]{36}$/); assert.equal(options.timeout, 30000)
    assert.deepEqual(revoked, ['blob:local-cover']); assert.equal(view.all().find(node => node.tag === 'form'), undefined)
    await view.child.value.open()
    assert.equal(view.all().find(node => node.tag === 'textarea').value, '')
    assert.equal(view.all().find(node => node.props?.src === 'blob:local-cover'), undefined)
  } finally { view.app.unmount(); URL.createObjectURL = saved.create; URL.revokeObjectURL = saved.revoke }
})

test('retry opens configuration without submitting and requires replacement local inputs', async () => {
  const previous = { ...job('failed'), cookie_supplied: true, cover_uploaded: true, artist: '作者', album: '', genre: '' }
  let posts = 0, body
  globalThis.__musicApi = {
    get: async () => ({ data: { result: 'success', jobs: [previous] } }),
    async post(url, data) { posts++; body = data; return { data: { result: 'success', job: job() } } },
  }
  const view = mount(VideoImport)
  try {
    await settle(); await view.button('重试').props.onClick(); await nextTick()
    assert.equal(posts, 0); assert.equal(view.all().find(node => node.tag === 'textarea').value, '')
    assert.equal(view.all().find(node => node.props?.type === 'url').value, previous.url)
    await view.all().find(node => node.tag === 'form').props.onSubmit({ preventDefault() {} }); await nextTick()
    assert.equal(posts, 0); assert.ok(view.all().some(node => node.text?.includes('请选择本地封面图片')))
    view.button('视频封面').props.onClick(); view.button('上传 cookies.txt').props.onClick(); await nextTick()
    const cookie = new File(['# Netscape HTTP Cookie File\n'], 'cookies.txt', { type: 'text/plain' })
    view.all().find(node => node.props?.accept === '.txt,text/plain').props.onChange({ target: { files: [cookie] } })
    await nextTick(); await view.all().find(node => node.tag === 'form').props.onSubmit({ preventDefault() {} })
    assert.equal(posts, 1); assert.equal(body.get('cookie_file').name, 'cookies.txt')
    assert.equal(body.get('cookie_text'), null); assert.equal(body.get('cover'), null)
    await view.child.value.open()
    assert.equal(view.all().some(node => node.text?.includes('已选择：cookies.txt')), false)
  } finally { view.app.unmount() }
})

test('oversized Cookie text or files and invalid cover files are rejected before submission', async () => {
  let posts = 0
  globalThis.__musicApi = { get: async () => ({ data: { result: 'success', jobs: [] } }), post() { posts++ } }
  const view = mount(VideoImport)
  try {
    await settle(); await view.child.value.open()
    view.all().find(node => node.props?.type === 'url').props['onUpdate:modelValue']('https://www.bilibili.com/video/test')
    view.all().find(node => node.tag === 'textarea').props['onUpdate:modelValue']('x'.repeat(128 * 1024 + 1))
    await nextTick(); await view.all().find(node => node.tag === 'form').props.onSubmit({ preventDefault() {} }); await nextTick()
    assert.equal(posts, 0); assert.ok(view.all().some(node => node.text === 'Cookie 内容不能超过 128KB'))
    view.button('上传 cookies.txt').props.onClick(); await nextTick()
    const input = { files: [new File(['x'.repeat(128 * 1024 + 1)], 'large.txt')], value: 'large.txt' }
    view.all().find(node => node.props?.accept === '.txt,text/plain').props.onChange({ target: input }); await nextTick()
    assert.equal(input.value, ''); assert.ok(view.all().some(node => node.text === 'Cookie 文件不能超过 128KB'))
    view.button('本地图片').props.onClick(); await nextTick()
    const coverInput = { files: [new File(['<svg/>'], 'a.svg', { type: 'image/svg+xml' })], value: 'a.svg' }
    view.all().find(node => node.props?.accept?.startsWith('image/')).props.onChange({ target: coverInput })
    await nextTick(); await view.all().find(node => node.tag === 'form').props.onSubmit({ preventDefault() {} })
    assert.equal(coverInput.value, ''); assert.equal(posts, 0)
  } finally { view.app.unmount() }
})

test('deleted records stay deleted after stale refresh; clearing history keeps active tasks', async () => {
  const savedConfirm = globalThis.confirm, completed = { ...job('succeeded'), id: 'finished' }, running = { ...job(), id: 'active' }
  const deletes = []
  globalThis.confirm = () => true
  globalThis.__musicApi = {
    get: async () => ({ data: { result: 'success', jobs: [completed, running] } }),
    async delete(url) { deletes.push(url); return { data: { result: 'success', deleted_id: completed.id, deleted_count: 1 } } },
  }
  const view = mount(VideoImport)
  try {
    await settle()
    const stale = deferred(); globalThis.__musicApi.get = () => stale.promise
    const refresh = view.button('刷新任务状态').props.onClick()
    await view.button('删除记录').props.onClick()
    stale.resolve({ data: { result: 'success', jobs: [completed, running] } }); await refresh; await nextTick()
    assert.equal(view.button('删除记录'), undefined); assert.ok(view.button('取消'))
    assert.deepEqual(deletes, ['/api/music/imports/finished/'])
    globalThis.__musicApi.get = async () => ({ data: { result: 'success', jobs: [completed, running] } })
    await view.button('刷新任务状态').props.onClick(); await nextTick()
    await view.button('清空已结束记录').props.onClick(); await nextTick()
    assert.deepEqual(deletes, ['/api/music/imports/finished/', '/api/music/imports/'])
    assert.equal(view.button('删除记录'), undefined); assert.ok(view.button('取消'))
    assert.ok(view.all().some(node => node.text === '已清空 1 条记录，音乐库中的歌曲仍然保留。'))
  } finally { view.app.unmount(); globalThis.confirm = savedConfirm }
})
