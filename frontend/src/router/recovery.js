const recoveryKey = 'route-asset-recovery'

export function viewKey(route) {
  return route.meta?.keepOnQueryChange ? route.path : route.fullPath
}

export function isRouteAssetError(error) {
  return /failed to fetch dynamically imported module|error loading dynamically imported module|importing a module script failed|unable to preload css|loading chunk .* failed/i.test(error?.message || '')
}

export function recoverRouteAsset(error, target, browser = window) {
  if (!isRouteAssetError(error) || browser.navigator.onLine === false) return false
  if (typeof target !== 'string' || !target.startsWith('/') || target.startsWith('//') || target.includes('\\')) return false
  try {
    const url = new URL(target, browser.location.href)
    if (url.origin !== browser.location.origin) return false
    if (browser.sessionStorage.getItem(recoveryKey) === target) return false
    browser.sessionStorage.setItem(recoveryKey, target)
    if (url.href === browser.location.href) browser.location.reload()
    else browser.location.assign(url.href)
    return true
  } catch {
    return false
  }
}

export function clearRouteRecovery(target, browser = window) {
  try {
    if (browser.sessionStorage.getItem(recoveryKey) === target) browser.sessionStorage.removeItem(recoveryKey)
  } catch { /* Session storage is optional. */ }
}
