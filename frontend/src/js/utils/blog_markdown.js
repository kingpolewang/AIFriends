import { Marked } from 'marked'
import DOMPurify from 'dompurify'
import hljs from 'highlight.js/lib/core'
import bash from 'highlight.js/lib/languages/bash'
import javascript from 'highlight.js/lib/languages/javascript'
import typescript from 'highlight.js/lib/languages/typescript'
import python from 'highlight.js/lib/languages/python'
import json from 'highlight.js/lib/languages/json'
import css from 'highlight.js/lib/languages/css'
import xml from 'highlight.js/lib/languages/xml'
import sql from 'highlight.js/lib/languages/sql'
import cpp from 'highlight.js/lib/languages/cpp'
import java from 'highlight.js/lib/languages/java'
import yaml from 'highlight.js/lib/languages/yaml'
// Reuse the existing dependency's bundled KaTeX and font assets; no runtime CDN requests.
import katex from 'vditor/dist/js/katex/katex.min.js'
import 'vditor/dist/js/katex/katex.min.css'

Object.entries({ bash, javascript, typescript, python, json, css, xml, sql, cpp, java, yaml })
  .forEach(([name, language]) => hljs.registerLanguage(name, language))

const escapeHtml = (text) => String(text).replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[char]))
const languageAliases = { tmux: 'bash', terminal: 'bash', 'shell-session': 'bash', sh: 'bash', shell: 'bash', js: 'javascript', ts: 'typescript', py: 'python', html: 'xml', 'c++': 'cpp', c: 'cpp', yml: 'yaml' }
const headings = []
const footnotes = new Map()
const referencedFootnotes = new Map()

function renderMath(text, displayMode) {
  return katex.renderToString(text, {
    displayMode, throwOnError: false, strict: 'ignore', trust: false,
    maxExpand: 1000, maxSize: 20,
  })
}

const parser = new Marked({
  gfm: true,
  breaks: false,
  renderer: {
    heading({ depth, tokens, text }) {
      const id = `blog-heading-${headings.length + 1}`
      headings.push({ id, depth, text })
      return `<h${depth} id="${id}">${this.parser.parseInline(tokens)}</h${depth}>\n`
    },
    code({ text, lang = '' }) {
      const requested = lang.trim().split(/\s+/)[0].toLowerCase()
      const language = languageAliases[requested] || requested
      const code = hljs.getLanguage(language)
        ? hljs.highlight(text, { language, ignoreIllegals: true }).value : escapeHtml(text)
      return `<pre><code class="hljs language-${escapeHtml(language || 'text')}">${code}</code></pre>\n`
    },
    html({ text }) {
      // Author-supplied styles must not override the reader's theme; math styles are generated separately.
      return DOMPurify.sanitize(text, { FORBID_ATTR: ['style'], FORBID_TAGS: ['style', 'iframe', 'form', 'input', 'object', 'embed'] })
    },
  },
  extensions: [
    {
      name: 'blogToc', level: 'block',
      tokenizer(src) {
        const match = /^(?:\[toc\]|\[\[toc\]\])[ \t]*(?:\n|$)/i.exec(src)
        if (match) return { type: 'blogToc', raw: match[0] }
      },
      renderer: () => '<nav class="blog-toc" data-blog-toc></nav>',
    },
    {
      name: 'footnoteDefinition', level: 'block',
      start: src => src.search(/^\[\^.+?\]:/m),
      tokenizer(src) {
        const match = /^\[\^([^\]\n]+)\]:[ \t]*([^\n]*(?:\n(?: {2,}|\t)[^\n]*)*)(?:\n|$)/.exec(src)
        if (match) {
          footnotes.set(match[1], match[2].replace(/\n(?: {2,}|\t)/g, '\n'))
          return { type: 'footnoteDefinition', raw: match[0] }
        }
      },
      renderer: () => '',
    },
    {
      name: 'footnoteReference', level: 'inline',
      start: src => src.indexOf('[^'),
      tokenizer(src) {
        const match = /^\[\^([^\]\n]+)\]/.exec(src)
        if (match) return { type: 'footnoteReference', raw: match[0], label: match[1] }
      },
      renderer(token) {
        if (!footnotes.has(token.label)) return escapeHtml(token.raw)
        if (!referencedFootnotes.has(token.label)) referencedFootnotes.set(token.label, referencedFootnotes.size + 1)
        const number = referencedFootnotes.get(token.label)
        return `<sup><a id="blog-fnref-${number}" href="#blog-fn-${number}" aria-label="脚注 ${number}">${number}</a></sup>`
      },
    },
    {
      name: 'mathBlock', level: 'block',
      start: src => src.search(/\$\$|\\\[/),
      tokenizer(src) {
        const match = /^(?:\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\])(?:[ \t]*(?:\n|$))/.exec(src)
        if (match) return { type: 'mathBlock', raw: match[0], text: (match[1] || match[2]).trim() }
      },
      renderer: token => renderMath(token.text, true),
    },
    {
      name: 'mathInline', level: 'inline',
      start: src => src.search(/\$|\\\(/),
      tokenizer(src) {
        const match = /^(?:\\\(([^\n]+?)\\\)|\$(?!\$)((?:\\.|[^\\$\n])+?)\$(?!\$))/.exec(src)
        const text = match && (match[1] || match[2])
        if (text && text === text.trim()) return { type: 'mathInline', raw: match[0], text }
      },
      renderer: token => renderMath(token.text, false),
    },
  ],
})

export function renderBlogMarkdown(markdown) {
  headings.length = 0
  footnotes.clear()
  referencedFootnotes.clear()
  let html = parser.parse(String(markdown || ''))
  html = html.replaceAll('<nav class="blog-toc" data-blog-toc></nav>',
    `<nav class="blog-toc" aria-label="文章目录"><strong>文章目录</strong><ul>${headings.map(heading => `<li class="blog-toc-level-${heading.depth}"><a href="#${heading.id}">${escapeHtml(heading.text)}</a></li>`).join('')}</ul></nav>`)
  if (referencedFootnotes.size) {
    const notes = Array.from(referencedFootnotes, ([label, number]) =>
      `<li id="blog-fn-${number}">${parser.parseInline(footnotes.get(label))} <a href="#blog-fnref-${number}" aria-label="返回正文">↩</a></li>`).join('')
    html += `<section class="blog-footnotes" aria-label="脚注"><ol>${notes}</ol></section>`
  }
  return DOMPurify.sanitize(html, {
    FORBID_TAGS: ['style', 'iframe', 'form', 'input', 'object', 'embed'],
  })
}
