import assert from 'node:assert/strict'
import { test } from 'node:test'
import { blogReadingProgress, blogReaderPreferences, blogReadingStats } from '../src/js/utils/blog_reader.js'

test('reading progress is bounded before, halfway through and after an article', () => {
  assert.equal(blogReadingProgress(400, 2000, 800), 0)
  assert.equal(blogReadingProgress(-550, 2000, 800), 50)
  assert.equal(blogReadingProgress(-1200, 2000, 800), 100)
  assert.equal(blogReadingProgress(-3000, 2000, 800), 100)
  assert.equal(blogReadingProgress(300, 200, 800), 0)
  assert.equal(blogReadingProgress(100, 200, 800), 100)
})

test('reader preferences reject corrupt storage and unsupported font sizes', () => {
  assert.deepEqual(blogReaderPreferences('broken'), { size: 18, wide: false })
  assert.deepEqual(blogReaderPreferences('{"size":999,"wide":"true"}'), { size: 18, wide: false })
  assert.deepEqual(blogReaderPreferences('{"size":20,"wide":true}'), { size: 20, wide: true })
})

test('reading estimate excludes fenced code and image URLs', () => {
  const result = blogReadingStats('# 标题\n[正文](https://example.com)\n![配图](https://example.com/image.jpg)\n```tmux\n' + 'x'.repeat(4000) + '\n```')
  assert.deepEqual(result, { characters: 4, minutes: 1 })
  assert.equal(blogReadingStats('文'.repeat(1001)).minutes, 3)
})
