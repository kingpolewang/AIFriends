export function createFriendAudio(onError = () => {}, onState = () => {}) {
  let session
  const idle = () => onState({ status: 'idle', available: false, position: 0, duration: 0, levels: [] })
  function publish(state, status = state.status) {
    if (session !== state) return
    state.status = status
    let levels = []
    if (state.analyser && status === 'playing') {
      const data = new Uint8Array(state.analyser.frequencyBinCount)
      state.analyser.getByteFrequencyData(data)
      levels = Array.from({length:24}, (_, i) => Math.max(.08, data[Math.floor(i * data.length / 24)] / 255))
    }
    onState({status, available: state.bytes > 0, position: state.audio.currentTime || 0, duration: Number.isFinite(state.audio.duration) ? state.audio.duration : 0, levels})
    clearTimeout(state.timer)
    if(status === 'playing') state.timer = setTimeout(() => publish(state), 100)
  }
  function stop() {
    if (!session) { idle(); return }
    const previous = session; session = null
    clearTimeout(previous.timer)
    previous.audio.pause(); previous.audio.removeAttribute('src'); previous.audio.load()
    previous.source?.disconnect(); previous.analyser?.disconnect(); previous.context?.close()?.catch?.(() => {})
    if (previous.url) URL.revokeObjectURL(previous.url)
    idle()
  }
  function start({ streaming = true } = {}) {
    stop()
    const state = { audio: new Audio(), chunks: [], finished: false, bytes: 0, url: '', buffer: null }
    session = state
    state.status = 'buffering'
    try {
      const AudioContext = globalThis.AudioContext || globalThis.webkitAudioContext
      if(AudioContext) {
        state.context = new AudioContext(); state.analyser = state.context.createAnalyser(); state.analyser.fftSize = 128
        state.source = state.context.createMediaElementSource(state.audio); state.source.connect(state.analyser); state.analyser.connect(state.context.destination)
        state.context.resume().catch(() => {})
      }
    } catch {
      // If the source node was created, keep it connected even if analysis failed.
      try { state.source?.disconnect(); state.source?.connect(state.context.destination) } catch {}
      state.analyser = null
    }
    for(const [event,status] of [['playing','playing'],['pause','paused'],['waiting','buffering'],['ended','ended']]) state.audio.addEventListener(event,()=>publish(state,status))
    publish(state)
    state.audio.addEventListener('error', () => { if (session === state) { onError('语音播放失败，仍可继续阅读文字'); stop() } })
    if (streaming && typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported('audio/mpeg')) {
      state.media = new MediaSource(); state.url = URL.createObjectURL(state.media); state.audio.src = state.url
      state.media.addEventListener('sourceopen', () => {
        if (session !== state) return
        try { state.buffer = state.media.addSourceBuffer('audio/mpeg'); state.buffer.addEventListener('updateend', drain); drain() }
        catch { onError('浏览器暂不支持流式语音，文字回复不受影响'); stop() }
      }, { once: true })
      play(state)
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
      const first = session.bytes === 0
      session.bytes += chunk.length
      if (session.bytes > 24 * 1024 * 1024) { stop(); onError('本次语音较长，已停止播放，文字回复会继续'); return }
      session.chunks.push(chunk); drain()
      if (first && session) publish(session)
    } catch { onError('语音片段无法播放，文字回复不受影响') }
  }
  function finish() {
    const state = session
    if (!state) return
    if (!state.bytes) { stop(); return }
    state.finished = true
    if (state.media) drain()
    else if (state.chunks.length) {
      setBlob(new Blob(state.chunks, { type: 'audio/mpeg' }))
    }
  }
  function play(state) {
    state.context?.resume()?.catch?.(() => {})
    state.audio.play().catch(() => {
      if (session !== state) return
      publish(state, 'paused')
      onError('点击朗读按钮即可播放语音')
    })
  }
  function setBlob(blob) {
    const state = session
    if (!state) return
    state.bytes = blob.size
    state.chunks = []
    state.url = URL.createObjectURL(blob)
    state.audio.src = state.url
    publish(state, 'buffering')
    play(state)
  }
  function toggle() {
    const state = session
    if (!state || !state.bytes) return
    if (!state.audio.paused) state.audio.pause()
    else {
      if (state.audio.ended) state.audio.currentTime = 0
      play(state)
    }
  }
  return { start, push, finish, stop, toggle, setBlob }
}
