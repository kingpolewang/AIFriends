import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {compileScript, parse} from '@vue/compiler-sfc'
import {createRenderer, h, nextTick} from 'vue'
import {createCaptcha, captchaStatus} from '../src/js/utils/captcha.js'

globalThis.document = {activeElement: null}
globalThis.window = {location: {origin: 'http://localhost:8000'}, addEventListener() {}, removeEventListener() {}}

test('captcha accepts case-insensitive input only while the challenge is valid', () => {
  const challenge = createCaptcha(1000)
  assert.match(challenge.code, /^[2-9A-HJ-NP-Z]{4}$/)
  assert.equal(challenge.glyphs.map(glyph => glyph.char).join(''), challenge.code)
  assert.equal(captchaStatus(challenge, ` ${challenge.code.toLowerCase()} `, 1001), 'valid')
  assert.equal(captchaStatus(challenge, '', 1001), 'empty')
  assert.equal(captchaStatus(challenge, '!!!!', 1001), 'mismatch')
  assert.equal(captchaStatus(challenge, challenge.code, 301000), 'expired')
  assert.equal(captchaStatus(null, 'ABCD', 1001), 'expired')
})

const code = compileScript(parse(readFileSync(new URL('../src/views/user/account/RegisterIndex.vue', import.meta.url), 'utf8')).descriptor, {id: 'register-test', inlineTemplate: true}).content
  .replace(/from (['"])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import \{useRoute, useRouter\} from [^\n]+/, 'const useRoute = () => ({query: {}}); const useRouter = () => globalThis.__registerRouter')
  .replace(/import (\w+Icon) from ['"]@\/assets\/oauth\/([^'"]+)['"]/g, 'const $1 = "/$2"')
const Register = (await import(`data:text/javascript,${encodeURIComponent(code)}`)).default

function mount() {
  const root = {children: []}
  const renderer = createRenderer({
    createElement: tag => ({tag, props: {}, children: [], value: '', addEventListener() {}, removeEventListener() {}, focus() {this.focused = true}}),
    createText: text => ({text}), createComment: text => ({text}),
    setText: (node, text) => node.text = text, setElementText: (node, text) => node.text = text,
    parentNode: node => node.parent, nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
    patchProp(node, key, old, value) {node.props[key] = value; if (key === 'value') node.value = value},
    insert(node, parent, anchor) {
      if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
      node.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      if (index < 0) parent.children.push(node)
      else parent.children.splice(index, 0, node)
    },
    remove(node) {if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)},
  })
  const app = renderer.createApp(Register)
  app.component('RouterLink', {render() {return h('a', {}, this.$slots.default?.())}})
  app.mount(root)
  const all = (node = root) => [node, ...(node.children || []).flatMap(all)]
  return {
    app, all,
    field: name => all().find(node => node.props?.name === name),
    submit: () => all().find(node => node.tag === 'form').props.onSubmit({preventDefault() {}}),
    code: () => all().filter(node => node.tag === 'text').map(node => node.text).join(''),
    messages: () => all().filter(node => node.props?.role === 'alert').map(node => node.text).join(' '),
  }
}

test('registration blocks invalid or expired codes, refreshes after failure and prevents duplicate requests', async () => {
  const calls = [], tokens = [], profiles = [], routes = []
  let finish
  globalThis.__musicApi = {post(url, payload) {calls.push({url, payload}); return new Promise(resolve => finish = resolve)}}
  globalThis.__musicUser = {setAccessToken: value => tokens.push(value), setUserInfo: value => profiles.push(value)}
  globalThis.__registerRouter = {async push(route) {routes.push(route)}}
  const originalNow = Date.now
  let now = originalNow()
  Date.now = () => now
  const view = mount()
  const fill = (name, value) => view.field(name).props['onUpdate:modelValue'](value)
  try {
    fill('username', '测试账号'); fill('password', 'test-password'); fill('password_confirmed', 'test-password')
    await view.submit(); await nextTick()
    assert.match(view.messages(), /请输入图形验证码/)
    assert.equal(view.field('captcha').focused, true)
    fill('captcha', '!!!!'); await view.submit(); await nextTick()
    assert.match(view.messages(), /验证码不正确/)
    assert.equal(calls.length, 0)

    view.all().find(node => node.props?.['aria-label'] === '刷新图形验证码').props.onClick()
    await nextTick()
    assert.equal(view.field('captcha').value, '')
    assert.equal(view.messages(), '')
    fill('captcha', view.code()); now += 300001
    await view.submit(); await nextTick()
    assert.match(view.messages(), /已过期/)
    assert.equal(view.field('captcha').value, '')
    assert.equal(calls.length, 0)

    fill('captcha', view.code().toLowerCase())
    const first = view.submit()
    await nextTick()
    assert.equal(view.field('username').props.disabled, true)
    assert.equal(view.all().find(node => node.props?.type === 'submit').props.disabled, true)
    await view.submit()
    assert.equal(calls.length, 1)
    finish({data: {result: '用户名已存在'}})
    await first; await nextTick()
    assert.match(view.messages(), /用户名已存在/)
    assert.equal(view.field('captcha').value, '')
    assert.equal(view.field('password').value, 'test-password')
    assert.equal(view.field('username').props.disabled, false)

    fill('captcha', view.code())
    const success = view.submit()
    finish({data: {result: 'success', access: 'test-token', user_id: 123, username: '测试账号'}})
    await success; await nextTick()
    assert.equal(calls.length, 2)
    assert.deepEqual(calls[1], {url: '/api/user/account/register/', payload: {username: '测试账号', password: 'test-password'}})
    assert.deepEqual(tokens, ['test-token'])
    assert.equal(profiles[0].user_id, 123)
    assert.deepEqual(routes, [{name: 'homepage-index'}])
  } finally {
    view.app.unmount()
    Date.now = originalNow
  }
})
