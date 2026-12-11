import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { compileScript, parse } from '@vue/compiler-sfc'
import { transformWithEsbuild } from 'vite'
import { createRenderer, nextTick, reactive } from 'vue'

const site = 'https://aifriends.test'
const loginPath = '/user/account/login/'
const registerPath = '/user/account/register/'
const profilePath = '/user/profile/'
const refreshPath = '/api/user/account/refresh_token/'
const userInfoPath = '/api/user/account/get_user_info/'
const bindingPath = '/api/user/account/gitee/binding/'
const qqStartPath = '/api/user/account/qq/start/'
const qqBindingPath = '/api/user/account/qq/binding/'
const moduleUrl = code => `data:text/javascript,${encodeURIComponent(code)}`
const emptyComponent = moduleUrl('export default { render() {} }')
const api = moduleUrl('export default new Proxy({}, { get: (_, method) => (...args) => globalThis.giteeTest.api[method](...args) })')
const userStore = moduleUrl('export const useUserStore = () => globalThis.giteeTest.user')
const imports = {
  vue: import.meta.resolve('vue'),
  'vue-router': import.meta.resolve('vue-router'),
  '@/js/http/api': api,
  '@/js/http/api.js': api,
  '@/stores/user': userStore,
  '@/stores/user.js': userStore,
  '@/js/config/config': moduleUrl(`export default { HTTP_URL: ${JSON.stringify(site)} }`),
  '@/js/config/config.js': moduleUrl(`export default { HTTP_URL: ${JSON.stringify(site)} }`),
  '@/assets/static/background.jpg': moduleUrl('export default "/static/background.jpg"'),
  '@/assets/oauth/gitee-login.png': moduleUrl('export default "/oauth/gitee-login.png"'),
  '@/assets/oauth/qq-login.png': moduleUrl('export default "/oauth/qq-login.png"'),
  '@/components/navbar/NavBar.vue': moduleUrl('export default { render() { return this.$slots.default() } }'),
  '@/components/music/MusicPlayer.vue': emptyComponent,
  '@/stores/music.js': moduleUrl('export const useMusicStore = () => ({ showDetails: false })'),
  '@/router/recovery.js': new URL('../src/router/recovery.js', import.meta.url).href,
}

function rewriteImports(code) {
  return code.replace(/from\s+(['"])([^'"\n]+)\1/g, (_, quote, path) => {
    const url = imports[path] || (path.endsWith('.vue') ? emptyComponent :
      path.startsWith('@/') ? new URL(`../src/${path.slice(2)}`, import.meta.url).href : path)
    return `from ${JSON.stringify(url)}`
  })
}

async function componentUrl(file) {
  const url = new URL(`../src/${file}`, import.meta.url)
  const { descriptor, errors } = parse(readFileSync(url, 'utf8'), { filename: file })
  assert.deepEqual(errors, [])
  const compiled = compileScript(descriptor, { id: file, inlineTemplate: true }).content
  const code = rewriteImports(compiled)
  const source = descriptor.scriptSetup?.lang === 'ts'
    ? (await transformWithEsbuild(code, file, { loader: 'ts', format: 'esm' })).code
    : code
  return moduleUrl(source)
}

// Use real routes and guards with memory history. Unrelated pages render as empty components.
imports['@/views/user/account/LoginIndex.vue'] = await componentUrl('views/user/account/LoginIndex.vue')
imports['@/views/user/account/RegisterIndex.vue'] = await componentUrl('views/user/account/RegisterIndex.vue')
imports['@/views/user/profile/components/OAuthBinding.vue'] = await componentUrl('views/user/profile/components/OAuthBinding.vue')
imports['@/views/user/profile/ProfileIndex.vue'] = await componentUrl('views/user/profile/ProfileIndex.vue')
imports['./recovery.js'] = imports['@/router/recovery.js']
imports['@/router/index.js'] = moduleUrl(rewriteImports(readFileSync(new URL('../src/router/index.js', import.meta.url), 'utf8'))
  .replace(/\bcreateWebHistory\b/g, 'createMemoryHistory')
  .replace(/import\(['"]@\/views\/[^'"]+['"]\)/g, `import(${JSON.stringify(emptyComponent)})`))
const App = (await import(await componentUrl('App.vue'))).default
const router = (await import(imports['@/router/index.js'])).default

async function settle() {
  await new Promise(resolve => setImmediate(resolve))
  await nextTick()
}

async function mount(start, api, token = '') {
  const requestedLocations = []
  const location = new URL(start, site)
  location.assign = value => requestedLocations.push(new URL(value, site))
  globalThis.window = { location, addEventListener() {}, removeEventListener() {} }
  globalThis.document = { activeElement: null, addEventListener() {}, removeEventListener() {} }
  const user = reactive({
    accessToken: token,
    id: null,
    themeStyle: 1,
    hasPulledUserInfo: false,
    isLogin() { return Boolean(this.accessToken && this.id) },
    setAccessToken(token) { this.accessToken = token },
    setUserInfo(info) { this.id = info.user_id; this.username = info.username },
    setHasPulledUserInfo(value) { this.hasPulledUserInfo = value },
    logout() { this.accessToken = ''; this.id = null },
  })
  globalThis.giteeTest = { api, user }

  const root = { children: [] }
  function remove(node) {
    const children = node.parent?.children
    if (children?.includes(node)) children.splice(children.indexOf(node), 1)
    node.parent = null
  }
  function insert(node, parent, anchor) {
    remove(node)
    const index = anchor ? parent.children.indexOf(anchor) : -1
    node.parent = parent
    parent.children.splice(index >= 0 ? index : parent.children.length, 0, node)
  }
  const renderer = createRenderer({
    createElement: tag => ({ tag, tagName: tag.toUpperCase(), props: {}, children: [], style: {}, value: '',
      addEventListener() {}, removeEventListener() {}, focus() {} }),
    createText: text => ({ text }), createComment: text => ({ text }),
    setText: (node, text) => { node.text = text },
    setElementText: (node, text) => { node.text = text },
    parentNode: node => node.parent,
    nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
    patchProp(node, key, oldValue, value) { node.props[key] = value },
    insert, remove,
    insertStaticContent(text, parent, anchor) {
      const node = { text }
      insert(node, parent, anchor)
      return [node, node]
    },
  })
  const app = renderer.createApp(App)
  app.use(router)
  await router.push(start)
  app.mount(root)
  await settle()

  const descendants = node => [node, ...(node.children || []).flatMap(descendants)]
  return {
    user, router, requestedLocations,
    find: predicate => descendants(root).find(predicate),
    fill: (autocomplete, value) => descendants(root).find(node => node.props?.autocomplete === autocomplete)
      .props['onUpdate:modelValue'](value),
    dispose() {
      app.unmount()
      delete globalThis.giteeTest
      delete globalThis.document
      delete globalThis.window
    },
  }
}

function oauthButton(view, selector, label) {
  const button = view.find(node => node.props?.[selector] !== undefined)
  assert.equal(button?.tag, 'button')
  assert.equal(button.props.type, 'button')
  const readText = node => [node.text || '', ...(node.children || []).map(readText)].join(' ')
  assert.match(button.props['aria-label'] || readText(button), label)
  const icon = view.find(node => node.tag === 'img' && node.parent === button)
  assert.ok(icon?.props.src)
  assert.equal(icon.props.alt, '')
  return button
}

test('Gitee callback exchanges the HttpOnly session before fetching the new account profile', async () => {
  const events = []
  const destination = '/music?from=gitee'
  const view = await mount(`${loginPath}?gitee=success&redirect=${encodeURIComponent(destination)}`, {
    async post(url, payload, options) {
      events.push([url, globalThis.giteeTest.user.accessToken, options.skipAuthRefresh])
      assert.deepEqual(payload, {})
      return { data: { result: 'success', access: 'gitee-access' } }
    },
    async get(url, options) {
      events.push([url, globalThis.giteeTest.user.accessToken, options.skipAuthRefresh])
      return { data: { result: 'success', user_id: 92, username: 'travel-agent' } }
    },
  }, 'cached-old-token')
  try {
    assert.deepEqual(events, [[refreshPath, '', true], [userInfoPath, 'gitee-access', true]])
    assert.equal(view.user.id, 92)
    assert.equal(view.router.currentRoute.value.fullPath, destination)
  } finally { view.dispose() }
})

test('a missing Gitee session clears the old token and keeps the login page open', async () => {
  const requests = []
  const view = await mount(`${loginPath}?gitee=success&redirect=${encodeURIComponent('/music')}`, {
    async post(url) { requests.push(url); throw { response: { status: 401 } } },
    async get(url) { requests.push(url) },
  }, 'cached-old-token')
  try {
    assert.deepEqual(requests, [refreshPath])
    assert.equal(view.user.accessToken, '')
    assert.equal(view.router.currentRoute.value.path, loginPath)
    assert.equal(view.router.currentRoute.value.query.gitee, undefined)
    assert.equal(view.router.currentRoute.value.query.redirect, '/music')
    assert.ok(view.find(node => node.props?.type === 'submit' && !node.props.disabled))
    assert.match(view.find(node => node.props?.role === 'alert')?.text || '', /Gitee 登录状态/)
  } finally { view.dispose() }
})

test('password login still works and rejects a cross-site return path', async () => {
  const requests = []
  const view = await mount(`${loginPath}?redirect=${encodeURIComponent('/parent/..//outside.test/')}`, {
    async get() { throw { response: { status: 401 } } },
    async post(url, payload) {
      requests.push({ url, payload })
      return { data: { result: 'success', access: 'password-access', user_id: 25, username: 'existing-user' } }
    },
  })
  try {
    view.fill('username', 'existing-user')
    view.fill('current-password', 'correct-horse')
    await view.find(node => node.tag === 'form').props.onSubmit({ preventDefault() {} })
    await settle()
    assert.deepEqual(requests, [{ url: '/api/user/account/login/', payload: { username: 'existing-user', password: 'correct-horse' } }])
    assert.equal(view.user.accessToken, 'password-access')
    assert.equal(view.router.currentRoute.value.fullPath, '/')
  } finally { view.dispose() }
})

test('Gitee button starts OAuth on the configured backend and carries a local return path', async () => {
  const destination = '/music?from=login'
  const view = await mount(`${loginPath}?redirect=${encodeURIComponent(destination)}`, {
    async get() { throw { response: { status: 401 } } },
  })
  try {
    oauthButton(view, 'data-gitee-login', /Gitee/).props.onClick()
    assert.equal(view.requestedLocations.length, 1)
    const [url] = view.requestedLocations
    assert.equal(url.origin, site)
    assert.equal(url.pathname, '/api/user/account/gitee/start/')
    assert.equal(url.searchParams.get('redirect'), destination)
  } finally { view.dispose() }
})

test('profile binding starts only by explicit action and accepts only the Gitee authorization URL', async () => {
  const requests = []
  const view = await mount(profilePath, {
    async get(url) {
      if (url === userInfoPath) return { data: { result: 'success', user_id: 25, username: 'existing-user' } }
      if (url === qqBindingPath) return { data: { result: 'success', enabled: false, bound: false } }
      assert.equal(url, bindingPath)
      return { data: { result: 'success', enabled: true, bound: false } }
    },
    async post(url, body) {
      requests.push({ url, body })
      const authorization_url = requests.length === 1 ? 'https://outside.test/oauth/authorize' : 'https://gitee.com/oauth/authorize?state=example'
      return { data: { result: 'success', authorization_url } }
    },
  }, 'site-access')
  try {
    const button = () => view.find(node => node.props?.['data-gitee-bind'] !== undefined)
    assert.ok(button())
    assert.equal(requests.length, 0)
    await button().props.onClick()
    await settle()
    assert.deepEqual(view.requestedLocations, [])
    assert.match(view.find(node => node.props?.role === 'alert')?.text || '', /无法发起 Gitee 绑定/)

    await button().props.onClick()
    assert.deepEqual(requests, [{ url: bindingPath, body: {} }, { url: bindingPath, body: {} }])
    assert.equal(view.requestedLocations[0].href, 'https://gitee.com/oauth/authorize?state=example')
  } finally { view.dispose() }
})

test('profile verifies the bound callback against the signed-in account before displaying success', async () => {
  let verified = false
  const view = await mount(`${profilePath}?gitee=bound`, {
    async get(url) {
      if (url === userInfoPath) return { data: { result: 'success', user_id: 25, username: 'existing-user' } }
      if (url === qqBindingPath) return { data: { result: 'success', enabled: false, bound: false } }
      assert.equal(url, bindingPath)
      return { data: { result: 'success', enabled: true, bound: verified, login: verified ? 'gitee-user' : '' } }
    },
  }, 'site-access')
  try {
    assert.equal(view.router.currentRoute.value.query.gitee, undefined)
    assert.ok(view.find(node => node.props?.role === 'status' && /绑定失败/.test(node.text)))
    verified = true
    await view.router.push(`${profilePath}?gitee=bound`)
    await settle()
    assert.equal(view.router.currentRoute.value.query.gitee, undefined)
    assert.ok(view.find(node => node.props?.role === 'status' && node.text === 'Gitee 账号已绑定'))
    assert.ok(view.find(node => node.text === '已绑定 @gitee-user'))
    assert.equal(view.find(node => node.props?.['data-gitee-bind'] !== undefined), undefined)
  } finally { view.dispose() }
})

test('QQ callback exchanges the HttpOnly session before using the returning account', async () => {
  const calls = []
  const destination = '/vocabulary?from=qq'
  const view = await mount(`${loginPath}?qq=success&redirect=${encodeURIComponent(destination)}`, {
    async post(url, payload, options) {
      calls.push([url, globalThis.giteeTest.user.accessToken, options.skipAuthRefresh])
      assert.deepEqual(payload, {})
      return { data: { result: 'success', access: 'qq-access' } }
    },
    async get(url, options) {
      calls.push([url, globalThis.giteeTest.user.accessToken, options.skipAuthRefresh])
      return { data: { result: 'success', user_id: 103, username: 'returning-qq-user' } }
    },
  }, 'cached-gitee-token')
  try {
    assert.deepEqual(calls, [[refreshPath, '', true], [userInfoPath, 'qq-access', true]])
    assert.equal(view.user.id, 103)
    assert.equal(view.router.currentRoute.value.fullPath, destination)
  } finally { view.dispose() }
})

test('first QQ authorization restores the new session and waits for the user to continue', async () => {
  const calls = []
  const destination = '/friend/'
  const view = await mount(`${loginPath}?qq=created&redirect=${encodeURIComponent(destination)}`, {
    async post(url, payload, options) {
      calls.push([url, globalThis.giteeTest.user.accessToken, options.skipAuthRefresh])
      return { data: { result: 'success', access: 'new-qq-access' } }
    },
    async get(url, options) {
      if (url === qqBindingPath) {
        return { data: { result: 'success', enabled: true, bound: true, login: 'QQ昵称' } }
      }
      calls.push([url, globalThis.giteeTest.user.accessToken, options.skipAuthRefresh])
      return { data: { result: 'success', user_id: 104, username: 'new-qq-user' } }
    },
  }, 'cached-old-token')
  try {
    assert.deepEqual(calls, [[refreshPath, '', true], [userInfoPath, 'new-qq-access', true]])
    assert.equal(view.user.id, 104)
    assert.equal(view.router.currentRoute.value.path, loginPath)
    assert.equal(view.router.currentRoute.value.query.qq, undefined)
    assert.ok(view.find(node => node.text?.includes('QQ昵称')))
    const continueButton = view.find(node => node.props?.['data-qq-continue'] !== undefined)
    assert.ok(continueButton)
    assert.equal(continueButton.props.href, destination)
    await continueButton.props.onClick({ preventDefault() {} })
    await settle()
    assert.equal(view.router.currentRoute.value.fullPath, destination)
  } finally { view.dispose() }
})

for (const [provider, label, entryPath, selector, endpoint] of [
  ['QQ', 'login', loginPath, 'data-qq-login', qqStartPath],
  ['QQ', 'registration', registerPath, 'data-qq-register', qqStartPath],
  ['Gitee', 'registration', registerPath, 'data-gitee-register', '/api/user/account/gitee/start/'],
]) {
  test(`${provider} ${label} starts OAuth without submitting the local password form`, async () => {
    const destination = '/vocabulary?from=qq'
    const view = await mount(`${entryPath}?redirect=${encodeURIComponent(destination)}`, {
      async get() { throw { response: { status: 401 } } },
      async post() { assert.fail(`${provider} OAuth must not submit a local password form`) },
    })
    try {
      const button = oauthButton(view, selector, new RegExp(provider))
      await button.props.onClick()
      assert.equal(view.requestedLocations.length, 1)
      const [url] = view.requestedLocations
      assert.equal(url.origin, site)
      assert.equal(url.pathname, endpoint)
      assert.equal(url.searchParams.get('redirect'), destination)
    } finally { view.dispose() }
  })
}

test('profile binding only sends a QQ request by explicit action and guards the provider URL', async () => {
  const requests = []
  const offers = [
    'https://gitee.com/oauth/authorize?state=example',
    'https://graph.qq.com/oauth2.0/not-authorize?state=example',
    'https://graph.qq.com/oauth2.0/authorize?state=example',
  ]
  const view = await mount(profilePath, {
    async get(url) {
      if (url === userInfoPath) return { data: { result: 'success', user_id: 25, username: 'existing-user' } }
      assert.ok([bindingPath, qqBindingPath].includes(url))
      return { data: { result: 'success', enabled: url === qqBindingPath, bound: false } }
    },
    async post(url, body) {
      requests.push({ url, body })
      return { data: { result: 'success', authorization_url: offers[requests.length - 1] } }
    },
  }, 'site-access')
  try {
    const button = () => view.find(node => node.props?.['data-qq-bind'] !== undefined)
    assert.ok(button())
    assert.equal(requests.length, 0)
    for (let index = 0; index < offers.length - 1; index += 1) {
      await button().props.onClick()
      await settle()
      assert.deepEqual(view.requestedLocations, [])
      assert.match(view.find(node => node.props?.role === 'alert')?.text || '', /无法发起 QQ 绑定/)
    }
    await button().props.onClick()
    assert.deepEqual(requests, offers.map(() => ({ url: qqBindingPath, body: {} })))
    assert.deepEqual(view.requestedLocations.map(url => url.href), [offers.at(-1)])
  } finally { view.dispose() }
})

test('profile validates QQ binding against the current account before reporting success', async () => {
  let verified = false
  const view = await mount(`${profilePath}?qq=bound`, {
    async get(url) {
      if (url === userInfoPath) return { data: { result: 'success', user_id: 25, username: 'existing-user' } }
      if (url === bindingPath) return { data: { result: 'success', enabled: false, bound: false } }
      assert.equal(url, qqBindingPath)
      return { data: { result: 'success', enabled: true, bound: verified, login: verified ? 'QQ昵称' : '' } }
    },
  }, 'site-access')
  try {
    assert.equal(view.router.currentRoute.value.query.qq, undefined)
    assert.ok(view.find(node => node.props?.role === 'status' && /绑定失败/.test(node.text)))
    verified = true
    await view.router.push(`${profilePath}?qq=bound`)
    await settle()
    assert.equal(view.router.currentRoute.value.query.qq, undefined)
    assert.ok(view.find(node => node.props?.role === 'status' && node.text === 'QQ 账号已绑定'))
    assert.ok(view.find(node => node.text?.includes('QQ昵称')))
    assert.equal(view.find(node => node.props?.['data-qq-bind'] !== undefined), undefined)
  } finally { view.dispose() }
})
