import fs from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parse, compileScript } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive } from 'vue'

const source = fs.readFileSync(new URL('../src/components/music/ModelPicker.vue', import.meta.url), 'utf8')
const compiled = compileScript(parse(source).descriptor, { id: 'picker-test', inlineTemplate: true }).content
const moduleCode = compiled.replace(/from (["'])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
const { default: Picker } = await import(`data:text/javascript,${encodeURIComponent(moduleCode)}`)

function mount(model, choices = ['deepseek-chat', 'u2-flash'], inherit = true) {
  const state = reactive({ model, choices, defaultModel:'deepseek-chat' })
  const root = { children: [] }
  const renderer = createRenderer({
    createElement: tag => ({ tag, props: {}, children: [] }),
    createText: text => ({ text }), createComment: text => ({ text }),
    setText: (node, text) => { node.text = text }, setElementText: (node, text) => { node.text = text },
    parentNode: node => node.parent, nextSibling: () => null,
    patchProp: (node, key, previous, value) => { node.props[key] = value },
    insert(node, parent, anchor) {
      if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
      node.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      if (index < 0) parent.children.push(node); else parent.children.splice(index, 0, node)
    },
    remove(node) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1) },
  })
  const app = renderer.createApp({ render: () => h(Picker, { modelValue: state.model, choices: state.choices,
    allowInherit: inherit, defaultModel:state.defaultModel, 'onUpdate:modelValue': value => { state.model = value } }) })
  app.mount(root)
  const all = (node = root) => [node, ...(node.children || []).flatMap(child => all(child))]
  return { state, app, select: () => all().find(node => node.tag === 'select'), input: () => all().find(node => node.tag === 'input'),
    text: () => all().map(node => node.text || '').join(' ') }
}
test('an inherited model remains empty and follows room default without storing a stale copy', async () => {
  const view = mount('')
  assert.equal(view.select().props.value, '')
  assert.match(view.text(), /deepseek-chat/)
  view.state.defaultModel = 'u2-flash'; await nextTick()
  assert.equal(view.state.model, '')
  assert.match(view.text(), /u2-flash/)
  view.app.unmount()
})
test('preset and custom IDs retain exact model values and support clearing while editing', async () => {
  const view = mount('provider/custom-v2')
  assert.equal(view.input().props.value, 'provider/custom-v2')
  view.select().props.onChange({ target:{value:'u2-flash'} }); await nextTick()
  assert.equal(view.state.model, 'u2-flash'); assert.equal(view.input(), undefined)
  view.select().props.onChange({ target:{value:'__custom__'} }); await nextTick()
  view.input().props.onInput({target:{value:''}}); await nextTick()
  assert.ok(view.input())
  view.input().props.onInput({target:{value:'my-new-model'}}); await nextTick()
  assert.equal(view.state.model, 'my-new-model')
  view.select().props.onChange({target:{value:''}}); await nextTick()
  assert.equal(view.state.model, ''); assert.equal(view.input(), undefined)
  view.app.unmount()
})
test('asynchronous presets do not leave an existing default model in the custom entry', async () => {
  const view = mount('deepseek-chat', [], false)
  view.state.choices = ['deepseek-chat', 'u2-flash']; await nextTick()
  assert.equal(view.select().props.value, 'deepseek-chat')
  assert.equal(view.input(), undefined)
  view.app.unmount()
})
