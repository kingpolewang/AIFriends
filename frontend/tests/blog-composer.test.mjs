import assert from 'node:assert/strict'
import { test } from 'node:test'
import { addBlogTags, insertMarkdown, markdownImage, parseBlogDraft } from '../src/js/utils/blog_composer.js'

test('blog tags normalize separators and duplicates without silently truncating data', () => {
  assert.deepEqual(addBlogTags(['Vue'], 'vue，LaTeX;生活'), ['vue', 'latex', '生活'])
  assert.throws(() => addBlogTags([], '12345678901'), /10/)
  assert.throws(() => addBlogTags(['1','2','3','4','5','6','7','8'], '9'), /8/)
})
test('valid local drafts round trip and damaged or oversized drafts do not erase a page', () => {
  const original = { title: '我的文章', content: '$x^2$\n\n```tmux\ntmux ls\n```', tags: ['技术'], updatedAt: 1234, coverName: '封面.png' }
  assert.deepEqual(parseBlogDraft(JSON.stringify(original)), { ...original, isPublic: true, draftId: '', coverUrl: '' })
  assert.equal(parseBlogDraft(JSON.stringify({ ...original, isPublic: false })).isPublic, false)
  for (const raw of ['bad json', '{}', 'null', '{"title":3,"content":"x"}', JSON.stringify({title:'x',content:'a'.repeat(2000001)})]) assert.equal(parseBlogDraft(raw), null)
})
test('markdown formatting preserves surrounding text and selects the formatted body', () => {
  const result = insertMarkdown('前面选中后面', 2, 4, 'bold')
  assert.equal(result.text, '前面**选中**后面')
  assert.equal(result.text.slice(result.start, result.end), '选中')
  const formula = insertMarkdown('', 0, 0, 'math')
  assert.ok(formula.text.includes('$$\nE = mc^2\n$$'))
  assert.ok(insertMarkdown('', 0, 0, 'terminal').text.includes('```tmux'))
})
test('uploaded image syntax replaces selected text and excludes unsafe URLs', () => {
  const image = markdownImage('https://example.com/a(b).png', '图[片]\n')
  assert.equal(image, '![图片](https://example.com/a%28b%29.png)')
  assert.throws(() => markdownImage('javascript:alert(1)'), /无效/)
  assert.equal(insertMarkdown('beforeSELECTafter', 6, 12, image).text, `before${image}after`)
})
