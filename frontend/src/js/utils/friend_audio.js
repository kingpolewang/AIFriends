export function createFriendAudio(onError = () => {}) {
  let session
  function stop() {
    if (!session) return
    const previous = session; session = null
    previous.audio.pause(); previous.audio.removeAttribute('src'); previous.audio.load()
    if (previous.url) URL.revokeObjectURL(previous.url)
  }
  function start() {
    stop()
    const state = { audio: new Audio(), chunks: [], finished: false, bytes: 0, url: '', buffer: null }
    session = state
    state.audio.addEventListener('error', () => { if (session === state) onError('语音播放失败，仍可继续阅读文字') })
    if (typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported('audio/mpeg')) {
      state.media = new MediaSource(); state.url = URL.createObjectURL(state.media); state.audio.src = state.url
      state.media.addEventListener('sourceopen', () => {
        if (session !== state) return
        try { state.buffer = state.media.addSourceBuffer('audio/mpeg'); state.buffer.addEventListener('updateend', drain); drain() }
        catch { onError('浏览器暂不支持流式语音，文字回复不受影响'); stop() }
      }, { once: true })
      state.audio.play().catch(() => { if (session === state) onError('浏览器阻止了语音播放，可关闭后重新开启语音') })
    }
  }
  function drain() {
    const state = session
    if (!state?.buffer || state.buffer.updating || state.media.readyState !== 'open') return
    try {
      if (state.chunks.length) state.buffer.appendBuffer(state.chunks.shift())
      else if (state.finished) state.media.endOfStream()
    } catch { onError('语音缓冲失败，文字回复不受影响'); stop() }
  }
  function push(base64) {
    if (!session) return
    try {
      const raw = atob(base64), chunk = Uint8Array.from(raw, char => char.charCodeAt(0))
      session.bytes += chunk.length
      if (session.bytes > 24 * 1024 * 1024) { stop(); onError('本次语音较长，已停止播放，文字回复会继续'); return }
      session.chunks.push(chunk); drain()
    } catch { onError('语音片段无法播放，文字回复不受影响') }
  }
  function finish() {
    const state = session
    if (!state) return
    state.finished = true
    if (state.media) drain()
    else if (state.chunks.length) {
      state.url = URL.createObjectURL(new Blob(state.chunks, { type: 'audio/mpeg' })); state.chunks = []; state.audio.src = state.url
      state.audio.play().catch(() => { if (session === state) onError('浏览器阻止了语音播放，可关闭后重新开启语音') })
    }
  }
  return { start, push, finish, stop }
}
