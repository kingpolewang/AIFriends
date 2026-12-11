export const oauthProviders = {
  gitee: { label: 'Gitee', origin: 'https://gitee.com', authorizationPath: '/oauth/authorize' },
  qq: { label: 'QQ', origin: 'https://graph.qq.com', authorizationPath: '/oauth2.0/authorize' },
}

export function oauthCallback(query) {
  if (typeof query.qq === 'string') return { provider: 'qq', status: query.qq }
  if (typeof query.gitee === 'string') return { provider: 'gitee', status: query.gitee }
  return null
}

export function isOAuthSuccess(result) {
  return result?.status === 'success' || (result?.provider === 'qq' && result.status === 'created')
}

export function safeLoginDestination(value, origin) {
  if (typeof value !== 'string' || !/^\/(?![\/\\]|%2f|%5c)/i.test(value) || /[\\\u0000-\u001f\u007f]/.test(value)) return ''
  try {
    const destination = new URL(value, origin)
    if (destination.origin !== origin || !/^\/(?!\/|%2f|%5c)/i.test(destination.pathname) ||
        /^\/user\/account\/(login|register)\/?$/.test(destination.pathname) || /^\/api(\/|$)/.test(destination.pathname)) return ''
    return `${destination.pathname}${destination.search}${destination.hash}`
  } catch {
    return ''
  }
}

export function oauthStartUrl(provider, apiOrigin, pageOrigin, redirect) {
  const start = new URL(`/api/user/account/${provider}/start/`, apiOrigin || pageOrigin)
  const destination = safeLoginDestination(redirect, pageOrigin)
  if (destination) start.searchParams.set('redirect', destination)
  return start.href
}
