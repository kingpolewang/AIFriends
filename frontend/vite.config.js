import { fileURLToPath, URL } from 'node:url'
import fs from 'node:fs'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'
const __dirname = fileURLToPath(new URL('.', import.meta.url))
const djangoStaticDir = path.resolve(__dirname, '../backend/static/frontend')
const djangoTemplate = path.resolve(__dirname, '../backend/web/templates/index.html')

function syncDjangoIndexTemplate() {
  return {
    name: 'sync-django-index-template',
    closeBundle() {
      const builtIndex = path.join(djangoStaticDir, 'index.html')
      if (fs.existsSync(builtIndex)) {
        fs.copyFileSync(builtIndex, djangoTemplate)
      }
    },
  }
}
// https://vite.dev/config/
export default defineConfig(({ command }) => ({
  // Django serves the generated entry from /static/frontend/ in production.
  // Vite dev server keeps the usual root-relative asset paths.
  base: command === 'build' ? '/static/frontend/' : '/',
  plugins: [
    vue(),
    vueDevTools(),
    tailwindcss(),
    command === 'build' && syncDjangoIndexTemplate(),
  ].filter(Boolean),
  build: {
    outDir: djangoStaticDir, // 打包到 Django static
    emptyOutDir: true,
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    },
  },
}))
