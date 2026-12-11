import assert from 'node:assert/strict'
import test from 'node:test'
import {clearRouteRecovery, recoverRouteAsset, viewKey} from '../src/router/recovery.js'

test('room query updates keep the vocabulary view instance stable', () => {
  const route = {path:'/vocabulary', fullPath:'/vocabulary', meta:{keepOnQueryChange:true}}
  assert.equal(viewKey(route), viewKey({...route, fullPath:'/vocabulary?room=ABCD2345'}))
  assert.notEqual(viewKey(route), viewKey({path:'/blog/42', fullPath:'/blog/42', meta:{}}))
})

test('a failed asset import tries the requested URL once and never reloads for an ordinary page error', () => {
  const storage = new Map(), visits = []
  const fakeBrowser = {navigator:{onLine:true}, location:{href:'https://example.test/', origin:'https://example.test',
    assign(url) {visits.push(url)}, reload() {visits.push('reload')}}, sessionStorage:{getItem:key=>storage.get(key),
    setItem:(key,value)=>storage.set(key,value), removeItem:key=>storage.delete(key)}}
  const error = new TypeError('Failed to fetch dynamically imported module')
  const target = '/vocabulary?room=ABCD2345'
  assert.equal(recoverRouteAsset(new Error('Render failed'), target, fakeBrowser), false)
  assert.equal(recoverRouteAsset(error, '//other.test', fakeBrowser), false)
  fakeBrowser.navigator.onLine = false
  assert.equal(recoverRouteAsset(error, target, fakeBrowser), false)
  fakeBrowser.navigator.onLine = true
  assert.equal(recoverRouteAsset(error, target, fakeBrowser), true)
  assert.equal(recoverRouteAsset(error, target, fakeBrowser), false)
  assert.deepEqual(visits, [`https://example.test${target}`])
  clearRouteRecovery(target, fakeBrowser)
  fakeBrowser.location.href = `https://example.test${target}`
  assert.equal(recoverRouteAsset(error, target, fakeBrowser), true)
  assert.equal(visits.at(-1), 'reload')
})
