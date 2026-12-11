const root = new URL('../src/', import.meta.url)
const mocks = {
  '@/js/http/api.js': 'export default { get: (...args) => globalThis.__musicApi.get(...args), post: (...args) => globalThis.__musicApi.post(...args), patch: (...args) => globalThis.__musicApi.patch(...args), delete: (...args) => globalThis.__musicApi.delete(...args) }',
  '@/js/config/config.js': 'export default { HTTP_URL: "http://localhost:8000" }',
  '@/stores/user.js': 'export const useUserStore = () => globalThis.__musicUser',
}
export async function resolve(specifier, context, nextResolve) {
  if (mocks[specifier]) return { url: `data:text/javascript,${encodeURIComponent(mocks[specifier])}`, shortCircuit: true }
  if (specifier.startsWith('@/')) return nextResolve(new URL(specifier.slice(2), root).href, context)
  return nextResolve(specifier, context)
}
