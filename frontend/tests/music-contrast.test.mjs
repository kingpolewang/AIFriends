import fs from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import postcss from 'postcss'

const css = postcss.parse(fs.readFileSync(new URL('../src/assets/main.css', import.meta.url), 'utf8'))
const tokens = Array.from({ length: 6 }, () => ({ surface: '#fff', danger: '#b42338' }))
css.walkRules(rule => {
  const theme = rule.selector.match(/^\.site-shell\.theme-(\d)$/)
  if (theme) rule.walkDecls(decl => { tokens[Number(theme[1]) - 1][decl.prop] = decl.value })
  const music = rule.selector.match(/^\.theme-(\d) :is\(\.music-page, \.music-modal\)$/)
  if (music) rule.walkDecls(decl => {
    if (decl.prop === '--music-surface') tokens[Number(music[1]) - 1].surface = decl.value
    if (decl.prop === '--music-danger') tokens[Number(music[1]) - 1].danger = decl.value
    if (decl.prop === '--music-muted') tokens[Number(music[1]) - 1].muted = decl.value
  })
})
function rgb(hex) {
  const value = hex.slice(1)
  const full = value.length === 3 ? [...value].map(char => char + char).join('') : value
  return [0, 2, 4].map(index => parseInt(full.slice(index, index + 2), 16) / 255)
}
function blend(a, b, fraction) { return a.map((value, i) => value * fraction + b[i] * (1 - fraction)) }
function luminance(color) {
  const channels = color.map(value => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4)
  return channels[0] * .2126 + channels[1] * .7152 + channels[2] * .0722
}
function contrast(a, b) {
  const light = luminance(a), dark = luminance(b)
  return (Math.max(light, dark) + .05) / (Math.min(light, dark) + .05)
}
tokens.forEach((token, index) => {
  test(`theme ${index + 1}: music hover text remains readable`, () => {
    const primary = rgb(token['--ui-primary']), surface = rgb(token.surface)
    const row = blend(primary, surface, .09)
    const control = blend(primary, surface, .12)
    for (const [name, foreground, background] of [
      ['song title', rgb(token['--ui-text']), row],
      ['song metadata', rgb(token.muted || token['--ui-muted']), row],
      ['menu/control', rgb(token['--ui-text']), control],
      ['delete/favorite', rgb(token.danger), control],
      ['primary control', rgb(token['--ui-on-primary']), blend(primary, [0, 0, 0], .92)],
    ]) {
      const ratio = contrast(foreground, background)
      assert.ok(ratio >= 4.5, `${name} contrast ${ratio.toFixed(2)} is below 4.5`)
    }
  })
})
