<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import api from '@/js/http/api.js'
import ChatIcon from '@/components/character/chat_field/ChatIcon.vue'

const route = useRoute()
const friendId = Number(route.params.friendId)
const friend = ref(null), calls = ref([]), activeCall = ref(null), selectedCall = ref(null)
const status = ref('ended'), message = ref(''), consent = ref(false), muted = ref(false), speakerMuted = ref(false)
const duration = ref(0), inputDevices = ref([]), selectedDevice = ref(''), audioNeedsTap = ref(false)
const audioElement = ref(null), transcript = ref([]), busy = ref(false), callStartedAt = ref(0)
const panel = ref(''), transcriptBox = ref(null), transcriptFollowing = ref(true), historyLoading = ref(false)
const switchingDevice = ref(false)
const voiceConfirmed = ref(false)
const voiceNeedsSync = ref(false)
const canStart = computed(() => friend.value?.realtime_voice_ready === true && consent.value && !busy.value && !historyLoading.value)
const statusText = computed(() => ({connecting:'正在接通…',listening:'我在听',processing:'思考中…',speaking:'正在说话',interrupted:'我在听',reconnecting:'正在重新连接…',ended:'',error:'连接遇到问题'}[status.value]))
const durationText = computed(() => `${Math.floor(duration.value / 60).toString().padStart(2,'0')}:${(duration.value % 60).toString().padStart(2,'0')}`)
const volumeLabel = computed(() => speakerMuted.value ? '开启扬声器' : '静音扬声器')
let peer = null, microphone = null, sender = null, sessionChannel = null, dataChannels = new Set(), seenEventIds = new Set()
let timer = null, disconnectedTimer = null, handshakeTimer = null, mediaStarted = false, sessionConfigSent = false
let sdpRequest = null
let callVersion = 0, callSequence = 0, pendingUserText = '', assistantText = '', currentResponseId = '', ended = false, disposed = false
let interruptedResponseId = '', interruptedResponsePending = false, bargeMuted = false
let assistantResponseStartedAt = null
let interruptStartedAt = null
let persistQueue = Promise.resolve(), reconnects = 0
const metrics = { connect_ms:null, first_response_ms:null, first_audio_ms:null, interrupt_ms:null, reconnect_count:0, turn_latencies_ms:[] }
let speechStartedAt = null, speechStartedEpoch = null, pendingUserCreatedAt = null, transcriptCompletedAt = null

function addLine(role, text, partial = false) {
  const clean = String(text || '').trim()
  if (!clean) return
  const last = transcript.value.at(-1)
  if (last?.role === role && last.partial) { last.text = clean; last.partial = partial; return }
  if (last?.role === role && last.text === clean && !partial) return
  transcript.value.push({ id: `${Date.now()}-${Math.random()}`, role, text: clean, partial })
}
function stopPeer() {
  clearTimeout(disconnectedTimer); disconnectedTimer = null
  clearTimeout(handshakeTimer); handshakeTimer = null
  sdpRequest?.abort(); sdpRequest = null
  voiceConfirmed.value = false
  bargeMuted = true
  audioNeedsTap.value = false
  for (const channel of dataChannels) {
    channel.onopen = channel.onmessage = channel.onerror = channel.onclose = null
    try { channel.close() } catch {}
  }
  dataChannels.clear(); sessionChannel = null; seenEventIds.clear(); mediaStarted = false; sessionConfigSent = false
  if (peer) { peer.ontrack = peer.onconnectionstatechange = peer.ondatachannel = null; try { peer.close() } catch {} }
  peer = null; sender = null
  if (audioElement.value) {
    audioElement.value.muted = true
    audioElement.value.pause()
    audioElement.value.srcObject = null
  }
}
function failConnection(reason, needsVoiceSync = false) {
  stopPeer()
  message.value = reason
  voiceNeedsSync.value = needsVoiceSync
  status.value = 'error'
}

function syncOutputMute() {
  if (audioElement.value) audioElement.value.muted = !voiceConfirmed.value || speakerMuted.value || bargeMuted
}
function stopMicrophone() {
  microphone?.getTracks().forEach(track => track.stop())
  microphone = null
}
function sendSessionUpdate() {
  if (sessionConfigSent || !activeCall.value || peer?.connectionState !== 'connected' || sessionChannel?.readyState !== 'open') return
  if (!activeCall.value.voice) {
    failConnection('未取得角色的通话音色，请重新发起通话')
    return
  }
  try {
    sessionChannel.send(JSON.stringify(sessionUpdate(activeCall.value)))
    sessionConfigSent = true
  } catch {
    failConnection('实时事件通道无法发送通话设置，请重新连接')
  }
}
function bindDataChannel(channel, version) {
  dataChannels.add(channel)
  const isCurrent = () => version === callVersion && !ended && dataChannels.has(channel)
  channel.onopen = () => {
    if (isCurrent()) sendSessionUpdate()
  }
  channel.onmessage = event => {
    if (!isCurrent()) return
    let data
    try {
      data = JSON.parse(event.data)
    } catch { return }
    if (!data || typeof data.type !== 'string') return
    if (data.event_id && seenEventIds.has(data.event_id)) return
    if (data.event_id) {
      seenEventIds.add(data.event_id)
      if (seenEventIds.size > 2048) seenEventIds.delete(seenEventIds.values().next().value)
    }
    handleEvent(data, channel)
  }
  channel.onerror = () => {
    if (isCurrent() && channel === sessionChannel) failConnection('实时事件通道中断，请重新连接')
  }
  channel.onclose = () => {
    const closesSession = isCurrent() && channel === sessionChannel
    dataChannels.delete(channel)
    if (closesSession) failConnection('实时事件通道已关闭，请重新连接')
  }
}
async function startSendingMedia(version = callVersion) {
  if (version !== callVersion || mediaStarted || !sender || !microphone || !voiceConfirmed.value) return
  const track = microphone.getAudioTracks()[0]
  if (!track) throw new Error('没有可用的麦克风音轨')
  track.enabled = !muted.value
  const currentSender = sender
  await currentSender.replaceTrack(track)
  if (version !== callVersion || sender !== currentSender) {
    try { await currentSender.replaceTrack(null) } catch { /* connection already closed */ }
    return
  }
  clearTimeout(handshakeTimer)
  mediaStarted = true
  status.value = 'listening'
}
async function persistTurn(userText, aiText, createdAt) {
  const callId = activeCall.value?.id
  if (!callId || !userText.trim()) return
  const sequence = ++callSequence
  const turn = { sequence, user_text:userText.trim().slice(0,1000), assistant_text:aiText.trim().slice(0,20000),
    created_at:createdAt || new Date().toISOString() }
  persistQueue = persistQueue.then(async () => {
    await api.post(`/api/friend/voice-calls/${callId}/turns/`, { turns:[turn] }, { timeout:10000 })
  }).catch(problem => {
    console.warn('Voice transcript sync failed', problem)
    transcript.value.push({id:`pending-${sequence}`,role:'system',text:'这轮转写暂未同步，挂断时会重试。',pendingTurn:turn})
  })
  return persistQueue
}
async function flushPendingTurns() {
  if (!activeCall.value?.id) return
  try {
    await persistQueue
    // A queued request can fail while we're waiting above and only then add its
    // turn to the retry list, so collect pending turns after the queue settles.
    const pending = transcript.value.filter(item => item.pendingTurn).map(item => item.pendingTurn)
    if (!pending.length) return
    // The endpoint accepts at most 20 turns per request. Long calls may build
    // up more than one batch while offline, so drain them in bounded chunks.
    for (let index = 0; index < pending.length; index += 20) {
      const batch = pending.slice(index, index + 20)
      await api.post(`/api/friend/voice-calls/${activeCall.value.id}/turns/`, {turns:batch}, {timeout:15000})
      const savedSequences = new Set(batch.map(turn => turn.sequence))
      transcript.value = transcript.value.filter(item => !item.pendingTurn || !savedSequences.has(item.pendingTurn.sequence))
    }
  } catch (problem) { console.warn('Could not sync final voice transcript', problem) }
}
function finishTurn() {
  const userText = pendingUserText.trim(), reply = assistantText.trim()
  if (userText) {
    if (reply) addLine('assistant', reply)
    void persistTurn(userText, reply, pendingUserCreatedAt)
  }
  pendingUserText = ''; pendingUserCreatedAt = null; assistantText = ''; currentResponseId = ''
}
function sessionUpdate({ instructions, voice, model }) {
  const useNestedVoice = model === 'qwen3.8-omni-flash-realtime'
  return {event_id:`event_${crypto.randomUUID().replaceAll('-','')}`,type:'session.update',session:{
    modalities: ['text', 'audio'], instructions, voice,
    ...(useNestedVoice ? { audio: { output: { voice } } } : {}),
    input_audio_transcription: { model: 'qwen3-asr-flash-realtime' },
    turn_detection: { type: useNestedVoice ? 'semantic_vad_ec' : 'semantic_vad',
      silence_duration_ms: 600, interrupt_response: true, create_response: true },
  }}
}
function safeErrorCode(error) {
  const code = error?.code
  return typeof code === 'string' && /^[A-Za-z][A-Za-z0-9_.]{0,47}$/.test(code) ? code : ''
}
function errorMessage(error, fallback) {
  const code = safeErrorCode(error)
  return code ? `${fallback}（${code}）` : fallback
}
function handleEvent(event, channel) {
  const eventResponseId = event.response_id || event.response?.id || ''
  const belongsToInterruptedResponse = Boolean(eventResponseId && interruptedResponseId && eventResponseId === interruptedResponseId)
  const isInterruptedCompletion = event.type === 'response.done' && interruptedResponsePending
    && (!eventResponseId || !interruptedResponseId || eventResponseId === interruptedResponseId)
  switch (event.type) {
    case 'session.created':
      // The provider may use a remote channel for this session.
      sessionChannel ??= channel
      sendSessionUpdate()
      break
    case 'session.updated': {
      if (!sessionConfigSent || voiceConfirmed.value) break
      const confirmedVoice = event.session?.audio?.output?.voice || event.session?.voice
      if (!confirmedVoice) {
        failConnection('实时服务没有返回音色确认，请重新连接')
        break
      }
      if (confirmedVoice !== activeCall.value?.voice) {
        failConnection('实时服务返回的音色与角色设置不一致，请重新同步通话音色', true)
        break
      }
      voiceConfirmed.value = true
      syncOutputMute()
      const version = callVersion
      const currentPeer = peer
      void startSendingMedia(version).catch(problem => {
        if (version === callVersion && peer === currentPeer) failConnection(problem?.message || '麦克风启动失败，请重新连接')
      })
      break
    }
    case 'input_audio_buffer.speech_started': {
      speechStartedAt = performance.now()
      speechStartedEpoch = Date.now()
      if (status.value === 'speaking') {
        status.value = 'interrupted'
        interruptStartedAt = performance.now()
        interruptedResponseId = currentResponseId
        interruptedResponsePending = true
        bargeMuted = true
        syncOutputMute()
        // Realtime VAD has interrupt_response enabled, so the provider cancels the active response.
        if (pendingUserText && assistantText) finishTurn()
      } else status.value = 'listening'
      break
    }
    case 'input_audio_buffer.speech_stopped':
      status.value = 'processing'
      break
    case 'conversation.item.input_audio_transcription.delta':
    case 'input_audio_transcription.delta':
      addLine('user', `${event.text || ''}${event.stash || event.delta || ''}`, true)
      break
    case 'conversation.item.input_audio_transcription.completed':
    case 'input_audio_transcription.completed':
      pendingUserText = String(event.transcript || event.text || '').trim().slice(0,1000)
      pendingUserCreatedAt = new Date(speechStartedEpoch || Date.now()).toISOString()
      transcriptCompletedAt = performance.now()
      if (speechStartedAt !== null) metrics.asr_final_ms ??= Math.max(0, Math.round(transcriptCompletedAt - speechStartedAt))
      if (pendingUserText) addLine('user', pendingUserText)
      break
    case 'response.created':
      if (!voiceConfirmed.value) break
      if (event.response?.voice && event.response.voice !== activeCall.value?.voice) {
        failConnection('回复音色与角色设置不一致。请重新同步通话音色。', true)
        break
      }
      currentResponseId = event.response?.id || ''
      bargeMuted = false
      assistantResponseStartedAt = performance.now()
      metrics.first_response_ms ??= Math.max(0, Math.round(assistantResponseStartedAt - (transcriptCompletedAt ?? callStartedAt.value)))
      status.value = 'speaking'
      syncOutputMute()
      if (audioElement.value?.paused) {
        const currentPeer = peer
        audioElement.value.play().catch(() => { if (peer === currentPeer) audioNeedsTap.value = true })
      }
      break
    case 'response.audio_transcript.delta':
    case 'response.output_audio_transcript.delta':
      if (belongsToInterruptedResponse || (eventResponseId && currentResponseId && eventResponseId !== currentResponseId)) break
      if (typeof event.delta === 'string') {
        metrics.llm_first_token_ms ??= Math.max(0, Math.round(performance.now() - (assistantResponseStartedAt ?? transcriptCompletedAt ?? callStartedAt.value)))
        assistantText += event.delta
        addLine('assistant', assistantText, true)
      }
      break
    case 'response.audio_transcript.done':
    case 'response.output_audio_transcript.done':
      if (belongsToInterruptedResponse || (eventResponseId && currentResponseId && eventResponseId !== currentResponseId)) break
      if (typeof event.transcript === 'string' && event.transcript.trim()) assistantText = event.transcript.trim()
      addLine('assistant', assistantText)
      break
    case 'response.done':
      if (isInterruptedCompletion || belongsToInterruptedResponse || (eventResponseId && currentResponseId && eventResponseId !== currentResponseId)) {
        if (isInterruptedCompletion || belongsToInterruptedResponse) {
          interruptedResponseId = ''
          interruptedResponsePending = false
          if (interruptStartedAt !== null) {
            metrics.interrupt_ms ??= Math.max(0, Math.round(performance.now() - interruptStartedAt))
            interruptStartedAt = null
          }
        }
        // The completion belongs to the assistant response that was cancelled
        // by barge-in. It must not clear timestamps or status for the user's
        // new utterance, which may still be in progress or awaiting ASR.
        break
      }
      if (interruptStartedAt !== null) {
        metrics.interrupt_ms ??= Math.max(0, Math.round(performance.now() - interruptStartedAt))
        interruptStartedAt = null
      }
      if (!assistantText) {
        const content = event.response?.output?.flatMap(item => item.content || []) || []
        const text = content.map(item => item.transcript || item.text || '').join('').trim()
        if (text) assistantText = text
      }
      if (event.response?.status === 'failed') {
        message.value = errorMessage(event.response?.status_details?.error, '语音回复未完成，请再说一次')
        // Keep the recognized user turn even if the model failed to answer.
        finishTurn()
        status.value = 'listening'
      } else {
        finishTurn()
        status.value = 'listening'
      }
      if (speechStartedAt !== null) {
        metrics.turn_latencies_ms.push(Math.max(0, Math.round(performance.now() - speechStartedAt)))
        if (metrics.turn_latencies_ms.length > 100) metrics.turn_latencies_ms.shift()
      }
      speechStartedAt = null; speechStartedEpoch = null; transcriptCompletedAt = null
      assistantResponseStartedAt = null
      break
    case 'conversation.item.input_audio_transcription.failed':
      message.value = errorMessage(event.error, '语音识别暂时失败，请再说一次')
      status.value = 'listening'
      break
    case 'error': {
      const providerError = event.error
      const voiceRejected = /voice/i.test(safeErrorCode(providerError))
        || /(?:^|[._])voice(?:$|[._])/i.test(providerError?.param || '')
        || (!voiceConfirmed.value && /\bvoice(?:_id)?\b/i.test(providerError?.message || ''))
      const reason = voiceRejected ? '实时服务拒绝了角色音色，请重新同步通话音色'
        : voiceConfirmed.value ? '实时语音服务出错，请重新连接' : '实时语音初始化失败，请重新连接'
      failConnection(errorMessage(providerError, reason), voiceRejected)
      break
    }
  }
}
async function waitIceComplete(connection) {
  if (connection.iceGatheringState === 'complete') return
  await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => { cleanup(); resolve() }, 5000)
    const onState = () => { if (connection.iceGatheringState === 'complete') { cleanup(); resolve() } }
    const cleanup = () => { clearTimeout(timeout); connection.removeEventListener('icegatheringstatechange', onState) }
    connection.addEventListener('icegatheringstatechange', onState)
    if (connection.signalingState === 'closed') { cleanup(); reject(new Error('WebRTC 协商已关闭')) }
  })
}
async function establish(version) {
  if (!activeCall.value?.id || version !== callVersion) return
  stopPeer()
  const connection = new RTCPeerConnection({iceServers:[]})
  peer = connection
  const isCurrent = () => version === callVersion && peer === connection && !ended
  connection.ontrack = event => {
    if (!isCurrent()) return
    const stream = event.streams?.[0] || new MediaStream([event.track])
    event.track.onunmute = () => {
      if (!isCurrent()) return
      metrics.first_audio_ms ??= Math.max(0, Math.round(performance.now() - callStartedAt.value))
      metrics.tts_first_audio_ms ??= Math.max(0, Math.round(performance.now() - (assistantResponseStartedAt ?? transcriptCompletedAt ?? callStartedAt.value)))
    }
    if (audioElement.value) {
      audioElement.value.srcObject = stream
      syncOutputMute()
      audioElement.value.play().catch(() => { if (isCurrent()) audioNeedsTap.value = true })
    }
  }
  connection.onconnectionstatechange = () => {
    if (!isCurrent()) return
    if (connection.connectionState === 'connected') {
      clearTimeout(disconnectedTimer); disconnectedTimer = null
      metrics.connect_ms ??= Math.max(0, Math.round(performance.now() - callStartedAt.value))
      if (!mediaStarted) status.value = 'connecting'
      else if (status.value === 'reconnecting') status.value = 'listening'
      sendSessionUpdate()
    } else if (connection.connectionState === 'disconnected' || connection.connectionState === 'failed') {
      status.value = 'reconnecting'
      clearTimeout(disconnectedTimer)
      disconnectedTimer = setTimeout(() => {
        if (isCurrent()) failConnection('连接已断开，请重新连接')
      }, 7000)
    }
  }
  connection.ondatachannel = event => { if (isCurrent()) bindDataChannel(event.channel, version) }
  sender = connection.addTransceiver('audio', {direction:'sendrecv'}).sender
  microphone?.getAudioTracks().forEach(watchMicrophoneTrack)
  bindDataChannel(connection.createDataChannel('oai-events'), version)
  const offer = await connection.createOffer()
  await connection.setLocalDescription(offer)
  await waitIceComplete(connection)
  if (!isCurrent()) return
  const controller = new AbortController()
  sdpRequest = controller
  const response = await api.post(`/api/friend/voice-calls/${activeCall.value.id}/sdp/`, connection.localDescription.sdp,
    // DRF negotiates the response before the view returns its raw SDP HttpResponse.
    // Accepting only application/sdp makes DRF reject the request with 406 before proxying it.
    {headers:{'Content-Type':'application/sdp','Accept':'*/*'},responseType:'text',timeout:35000,signal:controller.signal})
    .catch(problem => {
      const body = problem.response?.data
      if (typeof body !== 'string') throw problem
      let detail
      try { detail = JSON.parse(body).result } catch { /* proxy may return a non-JSON error page */ }
      if (detail) throw new Error(detail)
      throw problem
    }).finally(() => { if (sdpRequest === controller) sdpRequest = null })
  if (!isCurrent()) return
  const answer = typeof response.data === 'string' ? response.data : ''
  if (!answer.startsWith('v=0')) throw new Error('语音服务没有返回有效连接信息')
  await connection.setRemoteDescription({type:'answer',sdp:answer})
  if (isCurrent() && !mediaStarted) {
    handshakeTimer = setTimeout(() => {
      if (!isCurrent() || mediaStarted) return
      const reason = connection.connectionState !== 'connected' ? '语音网络连接超时，请重新连接'
        : !sessionConfigSent ? '实时事件通道未就绪，请重新连接'
          : !voiceConfirmed.value ? '等待通话设置确认超时，请重新连接'
            : '麦克风未能接入通话，请重新连接'
      failConnection(reason)
    }, 12000)
  }
}
async function refreshDevices() {
  try {
    const devices = await navigator.mediaDevices.enumerateDevices()
    inputDevices.value = devices.filter(device => device.kind === 'audioinput').map((device,index) => ({id:device.deviceId,label:device.label || `麦克风 ${index+1}`}))
    if (!selectedDevice.value && inputDevices.value[0]) selectedDevice.value = inputDevices.value[0].id
  } catch { inputDevices.value = [] }
}
function watchMicrophoneTrack(track) {
  if (!track) return
  track.onended = () => { if (!ended) { message.value = '麦克风已断开，请选择其他输入设备。'; status.value = 'error' } }
}
async function switchInput() {
  if (!selectedDevice.value || !microphone || switchingDevice.value) return
  switchingDevice.value = true
  const oldStream = microphone
  const version = callVersion
  let replacement
  try {
    replacement = await navigator.mediaDevices.getUserMedia({audio:{deviceId:{exact:selectedDevice.value},echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    if (version !== callVersion || microphone !== oldStream) return
    const track = replacement.getAudioTracks()[0]
    track.enabled = !muted.value
    if (sender && mediaStarted) await sender.replaceTrack(track)
    if (version !== callVersion || microphone !== oldStream) return
    oldStream.getTracks().forEach(old => { old.onended = null; old.stop() }); microphone = replacement
    watchMicrophoneTrack(track)
    await refreshDevices()
  } catch (problem) {
    if (version === callVersion) message.value = problem.name === 'NotFoundError' ? '找不到所选麦克风' : '切换麦克风失败，请检查浏览器权限'
  } finally {
    if (replacement && replacement !== microphone) replacement.getTracks().forEach(track => track.stop())
    switchingDevice.value = false
  }
}
async function startCall() {
  if (disposed || activeCall.value || !canStart.value) return
  if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) { message.value = '当前浏览器不支持 WebRTC 语音通话'; status.value = 'error'; return }
  const version = ++callVersion
  busy.value = true; ended = false; status.value = 'connecting'; message.value = ''; transcript.value = []
  voiceNeedsSync.value = false
  duration.value = 0
  callStartedAt.value = performance.now(); callSequence = 0; pendingUserText = ''; assistantText = ''; reconnects = 0
  interruptedResponseId = ''; interruptedResponsePending = false; currentResponseId = ''
  speechStartedAt = null; speechStartedEpoch = null; pendingUserCreatedAt = null; transcriptCompletedAt = null; assistantResponseStartedAt = null
  interruptStartedAt = null
  Object.assign(metrics,{connect_ms:null,first_response_ms:null,first_audio_ms:null,interrupt_ms:null,reconnect_count:0,turn_latencies_ms:[]})
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio:{...(selectedDevice.value ? {deviceId:{exact:selectedDevice.value}} : {}),echoCancellation:true,noiseSuppression:true,autoGainControl:true}})
    if (disposed || version !== callVersion) { stream.getTracks().forEach(track=>track.stop()); return }
    microphone = stream
    microphone.getAudioTracks()[0].enabled = !muted.value
    const {data} = await api.post('/api/friend/voice-calls/',{friend_id:friendId,consent:true},{timeout:12000})
    if (data.result !== 'success') throw new Error(data.result || '无法创建通话')
    if (disposed || version !== callVersion) {
      void api.post(`/api/friend/voice-calls/${data.call.id}/end/`, { failed: true }, { timeout: 10000 }).catch(() => {})
      return
    }
    friend.value = data.friend || friend.value
    activeCall.value = { ...data.call, instructions: data.instructions, voice: data.voice, model: data.model }
    await refreshDevices()
    await establish(version)
    if (version !== callVersion) return
    timer = window.setInterval(() => { duration.value = Math.floor((performance.now() - callStartedAt.value) / 1000) },1000)
  } catch (problem) {
    if (version !== callVersion) return
    const detail = problem?.response?.data?.result || problem?.message || ''
    failConnection(problem.name === 'NotAllowedError' ? '麦克风权限被拒绝，请允许浏览器使用麦克风后重试'
      : problem.name === 'NotFoundError' ? '没有检测到可用麦克风' : detail || '通话连接失败，请重新连接')
    if (!activeCall.value) stopMicrophone()
    if (problem.response?.data?.code === 'character_voice_not_ready') {
      if (friend.value) {
        friend.value.realtime_voice_ready = false
        friend.value.realtime_voice_reason = detail
      }
      message.value = ''
    }
  } finally { if (version === callVersion) busy.value = false }
}
async function retryConnection() {
  if (!activeCall.value?.id || busy.value || ended) return
  const version = ++callVersion
  const call = activeCall.value
  stopPeer()
  finishTurn()
  interruptedResponseId = ''; interruptedResponsePending = false
  busy.value = true; status.value = 'reconnecting'; message.value = ''; reconnects++; metrics.reconnect_count = reconnects
  voiceNeedsSync.value = false
  try {
    if (!microphone?.getAudioTracks().some(track => track.readyState === 'live')) {
      const replacement = await navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true,
      } })
      if (version !== callVersion) {
        replacement.getTracks().forEach(track => track.stop())
        return
      }
      stopMicrophone()
      microphone = replacement
      await refreshDevices()
    }
    await persistQueue
    if (version !== callVersion) return
    const {data}=await api.get(`/api/friend/voice-calls/${call.id}/`,{timeout:10000})
    if (version !== callVersion) return
    const recent=(data.call?.turns||[]).slice(-8).map(turn=>`用户：${turn.user_text}\n好友：${turn.assistant_text}`).join('\n')
    const extra = recent ? `\n\n[本次通话的最近对话]\n${recent}`.slice(0, 5000) : ''
    call.instructions = (call.originalInstructions ??= call.instructions).slice(0, 24000 - extra.length) + extra
    await establish(version)
  }
  catch (problem) {
    if (version === callVersion) { stopPeer(); status.value = 'error'; message.value = problem?.response?.data?.result || problem.message || '重连失败' }
  } finally {
    if (version === callVersion) busy.value = false
  }
}
function toggleMic() {
  muted.value = !muted.value
  microphone?.getAudioTracks().forEach(track => { track.enabled = !muted.value })
}
function toggleSpeaker() {
  speakerMuted.value = !speakerMuted.value
  syncOutputMute()
}
async function endCall(failed = false) {
  if (!activeCall.value?.id) {
    ended = true; ++callVersion; busy.value = false; status.value = 'ended'
    stopPeer(); stopMicrophone()
    return
  }
  if (ended) return
  const callId = activeCall.value.id
  ended = true; ++callVersion; clearInterval(timer); timer = null; busy.value = true
  interruptedResponseId = ''; interruptedResponsePending = false
  status.value = failed ? 'error' : 'ended'
  if (pendingUserText) finishTurn()
  stopPeer(); stopMicrophone(); await flushPendingTurns()
  try {
    await api.post(`/api/friend/voice-calls/${callId}/end/`,{failed,performance:metrics},{timeout:18000})
  } catch (problem) { console.warn('Call end record update failed',problem) }
  status.value = failed ? 'error' : 'ended'; busy.value = false
  activeCall.value = null
  if (!disposed) await loadCalls()
}
async function loadCalls() {
  if (historyLoading.value) return
  historyLoading.value = true
  try { const {data}=await api.get('/api/friend/voice-calls/',{params:{friend_id:friendId},timeout:10000}); friend.value=data.friend; calls.value=data.calls||[] }
  catch(problem) { message.value=problem?.response?.data?.result||problem.message||'通话记录加载失败' }
  finally { historyLoading.value = false }
}
async function inspectCall(call) {
  try { const {data}=await api.get(`/api/friend/voice-calls/${call.id}/`,{timeout:10000}); selectedCall.value=data.call }
  catch(problem) { message.value=problem?.response?.data?.result||'通话记录暂时无法加载' }
}
async function deleteCall(call) {
  if (!confirm('删除这条通话记录及其语音聊天文本？此操作无法撤销。')) return
  try { await api.delete(`/api/friend/voice-calls/${call.id}/`); calls.value=calls.value.filter(item=>item.id!==call.id); if(selectedCall.value?.id===call.id)selectedCall.value=null }
  catch(problem) { message.value=problem?.response?.data?.result||'删除失败，请重试' }
}
async function resumeAudio() {
  audioNeedsTap.value = false
  if (!audioElement.value || !voiceConfirmed.value) return
  syncOutputMute()
  try { await audioElement.value.play() } catch { audioNeedsTap.value = true }
}
function onDeviceChange() { void refreshDevices() }
function togglePanel(name) {
  panel.value = panel.value === name ? '' : name
  if (panel.value === 'transcript') transcriptFollowing.value = true
}
function trackTranscript() {
  const box = transcriptBox.value
  if (box) transcriptFollowing.value = box.scrollHeight - box.clientHeight - box.scrollTop < 60
}
watch([panel, () => transcript.value.at(-1)?.text, () => transcript.value.length], () => {
  const box = transcriptBox.value
  if (box && transcriptFollowing.value) box.scrollTop = box.scrollHeight
}, { flush: 'post' })

const callDate = new Intl.DateTimeFormat('zh-CN', {
  month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Shanghai',
})

onMounted(() => {
  if (!Number.isInteger(friendId) || friendId < 1) { status.value='error';message.value='好友链接无效';return }
  void loadCalls()
  navigator.mediaDevices?.addEventListener?.('devicechange',onDeviceChange)
})
onBeforeUnmount(() => {
  disposed = true
  navigator.mediaDevices?.removeEventListener?.('devicechange',onDeviceChange)
  if (activeCall.value?.id && !ended) void endCall(false)
  else if (!ended) ++callVersion
  clearInterval(timer); clearTimeout(disconnectedTimer); stopPeer(); stopMicrophone()
})
</script>

<template>
  <main class="page-container friend-call-page">
    <section class="call-shell" aria-label="好友语音通话">
      <header class="call-header">
        <RouterLink :to="{ name: 'friend-index', query: { friend_id: String(friendId) } }" class="call-back">
          <ChatIcon name="back" />聊天
        </RouterLink>
        <h1>语音通话</h1>
        <button type="button" class="call-history-toggle" :aria-expanded="panel === 'history'" @click="togglePanel('history')">
          通话记录
        </button>
      </header>

      <div class="call-stage">
        <div class="call-friend-avatar" :class="{ 'is-speaking': status === 'speaking' }">
          <img v-if="friend?.photo" :src="friend.photo" alt="" />
          <span v-else>{{ friend?.name?.slice(0, 1) || 'AI' }}</span>
        </div>
        <h2>{{ friend?.name || 'AI 好友' }}</h2>
        <p v-if="activeCall?.voice_name || friend?.voice_name" class="call-voice-name">
          音色 · {{ activeCall?.voice_name || friend.voice_name }}
        </p>
        <div class="call-state" role="status">
          <span v-if="statusText">{{ statusText }}</span>
          <span v-if="activeCall && !ended" class="call-duration">{{ durationText }}</span>
        </div>
        <div class="call-wave" :class="{ 'is-active': status === 'speaking' }" aria-hidden="true">
          <i v-for="index in 9" :key="index" :style="{ '--bar': index }" />
        </div>
        <audio ref="audioElement" autoplay playsinline @playing="audioNeedsTap = false" />

        <div v-if="friend && !friend.realtime_voice_ready && !activeCall" class="call-voice-setup">
          <p>{{ friend.realtime_voice_reason || '这位角色暂未开启通话音色。' }}</p>
          <RouterLink v-if="friend.editable_character_id" :to="{ name: 'update-character', params: { character_id: friend.editable_character_id }, query: { voice: 'call', friend_id: String(friendId) } }">
            设置通话音色
          </RouterLink>
          <small v-else>角色音色由创建者设置。</small>
          <button type="button" :disabled="historyLoading" @click="loadCalls">重新检查</button>
        </div>
        <label v-else-if="!activeCall && friend?.realtime_voice_ready" class="call-consent">
          <input v-model="consent" type="checkbox" :disabled="busy" />
          <span>同意保存文字转写、摘要和时长。原始音频不保存。</span>
        </label>
        <div class="call-controls">
          <button v-if="activeCall && !ended" type="button" class="call-control"
            :aria-pressed="muted" :aria-label="muted ? '取消静音' : '静音麦克风'" @click="toggleMic">
            <span><ChatIcon :name="muted ? 'micOff' : 'mic'" /></span><small>{{ muted ? '已静音' : '麦克风' }}</small>
          </button>
          <button v-if="!activeCall && !busy" type="button" class="call-control call-start" :disabled="!canStart" @click="startCall">
            <span><ChatIcon name="call" /></span><small>开始通话</small>
          </button>
          <button v-else type="button" class="call-control call-hangup" :disabled="ended" @click="endCall(false)">
            <span><ChatIcon name="hangup" /></span><small>{{ ended ? '正在保存' : activeCall ? '挂断' : '取消呼叫' }}</small>
          </button>
          <button v-if="activeCall && !ended" type="button" class="call-control"
            :aria-pressed="speakerMuted" :aria-label="volumeLabel" @click="toggleSpeaker">
            <span><ChatIcon :name="speakerMuted ? 'volumeOff' : 'volume'" /></span><small>{{ speakerMuted ? '声音已关' : '扬声器' }}</small>
          </button>
        </div>
        <p v-if="message" class="call-error" role="alert">{{ message }}</p>
        <div v-if="activeCall || transcript.length" class="call-tools">
          <button v-if="audioNeedsTap && voiceConfirmed" type="button" @click="resumeAudio">开启声音</button>
          <button v-if="activeCall && !ended && status === 'error'" type="button" :disabled="busy" @click="retryConnection">重新连接</button>
          <RouterLink v-if="voiceNeedsSync && friend?.editable_character_id" :to="{ name: 'update-character', params: { character_id: friend.editable_character_id }, query: { voice: 'call', friend_id: String(friendId) } }">
            同步通话音色
          </RouterLink>
          <button type="button" :aria-expanded="panel === 'transcript'" @click="togglePanel('transcript')">转写</button>
          <button v-if="activeCall && !ended" type="button" :aria-expanded="panel === 'settings'" @click="togglePanel('settings')">音频设置</button>
        </div>
      </div>

      <section v-if="panel === 'transcript'" class="call-panel" aria-label="本次通话转写">
        <header>
          <h2>本次转写</h2>
          <button type="button" aria-label="收起转写" @click="togglePanel('transcript')"><ChatIcon name="close" /></button>
        </header>
        <div ref="transcriptBox" class="call-transcript" role="log" @scroll.passive="trackTranscript">
          <p v-if="!transcript.length" class="call-panel-empty">暂无转写</p>
          <article v-for="line in transcript" :key="line.id" :class="['transcript-' + line.role, { 'is-partial': line.partial }]">
            <small>{{ line.role === 'user' ? '我' : line.role === 'assistant' ? friend?.name || '好友' : '同步状态' }}</small>
            <p>{{ line.text }}</p>
          </article>
        </div>
      </section>

      <section v-else-if="panel === 'settings'" class="call-panel" aria-label="音频设置">
        <header>
          <h2>音频设置</h2>
          <button type="button" aria-label="收起音频设置" @click="togglePanel('settings')"><ChatIcon name="close" /></button>
        </header>
        <div class="call-settings">
          <span v-if="activeCall?.voice_name">好友音色 · {{ activeCall.voice_name }}</span>
          <label v-if="activeCall && inputDevices.length">
            麦克风
            <select v-model="selectedDevice" :disabled="switchingDevice || busy" @change="switchInput">
              <option v-for="device in inputDevices" :key="device.id" :value="device.id">{{ device.label }}</option>
            </select>
          </label>
        </div>
      </section>

      <section v-else-if="panel === 'history'" class="call-panel" aria-label="通话记录">
        <header>
          <h2>{{ selectedCall ? '通话详情' : '通话记录' }}</h2>
          <button v-if="selectedCall" type="button" @click="selectedCall = null">返回记录</button>
          <button v-else type="button" aria-label="刷新记录" :disabled="historyLoading" @click="loadCalls"><ChatIcon name="refresh" /></button>
        </header>
        <div v-if="selectedCall" class="call-history-content">
          <p class="call-detail-summary">{{ selectedCall.summary || '暂无摘要' }}</p>
          <div v-for="turn in selectedCall.turns" :key="turn.id" class="call-detail-turn">
            <p><b>我：</b>{{ turn.user_text }}</p>
            <p v-if="turn.assistant_text"><b>{{ friend?.name || '好友' }}：</b>{{ turn.assistant_text }}</p>
          </div>
        </div>
        <div v-else class="call-history-content">
          <p v-if="!calls.length" class="call-panel-empty">{{ historyLoading ? '加载中…' : '暂无通话记录' }}</p>
          <article v-for="call in calls" :key="call.id" class="call-history-row">
            <button type="button" @click="inspectCall(call)">
              <strong>{{ callDate.format(new Date(call.started_at)) }}</strong>
              <span>{{ call.status === 'failed' ? '异常结束' : call.status === 'ended' ? '已结束' : '通话中' }}
                · {{ Math.floor(call.duration_seconds / 60) }} 分 {{ call.duration_seconds % 60 }} 秒</span>
            </button>
            <button v-if="call.id !== activeCall?.id" type="button" aria-label="删除此通话记录" @click="deleteCall(call)">
              <ChatIcon name="close" />
            </button>
          </article>
        </div>
      </section>
    </section>
  </main>
</template>

<style scoped>
.friend-call-page { width: min(100%, 820px); margin: 0 auto; padding: .7rem .75rem max(1rem, env(safe-area-inset-bottom)); color: var(--ui-text); }
.call-shell { overflow: hidden; border: 1px solid var(--ui-border); border-radius: var(--ui-radius); background: var(--ui-surface); }
.call-header {
  min-height: 53px; display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: .5rem;
  padding: .45rem .75rem; border-bottom: 1px solid var(--ui-border);
}
.call-header h1 { font-size: .93rem; font-weight: 650; white-space: nowrap; }
.call-back, .call-history-toggle { display: flex; gap: .2rem; align-items: center; color: var(--ui-muted); font-size: .76rem; }
.call-back { justify-self: start; }
.call-history-toggle { justify-self: end; }
.call-stage {
  position: relative; display: flex; flex-direction: column; align-items: center; text-align: center;
  padding: clamp(1.25rem, 7vh, 4rem) .85rem 1.2rem;
}
.call-friend-avatar {
  display: grid; place-items: center; width: clamp(92px, 25vw, 134px); aspect-ratio: 1; overflow: hidden;
  border-radius: 50%; border: 3px solid var(--ui-border); background: var(--ui-control); color: var(--ui-primary); font-size: 2rem;
  transition: box-shadow .25s ease;
}
.call-friend-avatar.is-speaking { box-shadow: 0 0 0 9px color-mix(in srgb, var(--ui-primary) 15%, transparent); }
.call-friend-avatar img { width: 100%; height: 100%; object-fit: cover; }
.call-stage h2 { margin-top: 1rem; font-size: 1.22rem; font-weight: 650; overflow-wrap: anywhere; }
.call-voice-name { margin-top: .22rem; color: var(--ui-muted); font-size: .77rem; overflow-wrap: anywhere; }
.call-voice-setup { max-width: 26rem; color: var(--ui-text); font-size: .78rem; line-height: 1.6; }
.call-voice-setup a, .call-voice-setup button { display: inline-block; margin: .35rem .3rem 0; color: var(--ui-primary); }
.call-voice-setup small { color: var(--ui-muted); }
.call-state { display: flex; gap: .65rem; min-height: 1.4rem; margin-top: .35rem; color: var(--ui-muted); font-size: .78rem; }
.call-duration { font-variant-numeric: tabular-nums; }
.call-wave { display: flex; align-items: center; justify-content: center; gap: 3px; height: 23px; margin: .3rem 0 .85rem; }
.call-wave i { width: 3px; height: 13px; transform: scaleY(.3); border-radius: 4px; background: var(--ui-primary); opacity: .48; }
.call-wave.is-active i { animation: wave .65s ease-in-out alternate infinite; animation-delay: calc(var(--bar) * -85ms); }
@keyframes wave { from { transform: scaleY(.3); } to { transform: scaleY(1.5); opacity: 1; } }
.call-consent { display: flex; align-items: flex-start; justify-content: center; gap: .45rem; max-width: 22rem; color: var(--ui-muted); font-size: .76rem; text-align: left; }
.call-consent input { flex: 0 0 auto; margin-top: .16rem; accent-color: var(--ui-primary); }
.call-controls { display: flex; align-items: center; justify-content: center; gap: clamp(.8rem, 5vw, 2rem); margin: .95rem 0 .3rem; }
.call-control { display: flex; flex-direction: column; align-items: center; gap: .35rem; min-width: 58px; }
.call-control > span {
  display: grid; place-items: center; width: 48px; height: 48px; border-radius: 50%;
  background: var(--ui-control); color: var(--ui-text);
}
.call-control > small { font-size: .7rem; color: var(--ui-muted); }
.call-control[aria-pressed="true"] > span { background: var(--ui-text); color: var(--ui-surface); }
.call-start > span, .call-hangup > span { width: 58px; height: 58px; color: var(--ui-on-primary); background: var(--ui-primary); }
.call-hangup > span { color: white; background: #c5394d; }
.call-error { margin: .65rem 0 0; color: var(--ui-text); background: var(--ui-control); padding: .4rem .7rem; border-radius: .6rem; font-size: .77rem; overflow-wrap: anywhere; }
.call-tools { display: flex; flex-wrap: wrap; justify-content: center; gap: .45rem; margin-top: .8rem; }
.call-tools :is(button, a) { padding: .3rem .65rem; border: 1px solid var(--ui-border); border-radius: .6rem; font-size: .75rem; }
.call-tools :is(button, a):hover, .call-tools button[aria-expanded="true"] { background: var(--ui-control); }
.call-stage audio { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
.call-panel { padding: .85rem 1rem; border-top: 1px solid var(--ui-border); }
.call-panel header { display: flex; justify-content: space-between; align-items: center; gap: .5rem; margin-bottom: .55rem; }
.call-panel h2 { font-size: .88rem; font-weight: 650; }
.call-panel header button { color: var(--ui-muted); font-size: .74rem; }
.call-panel-empty { padding: .7rem 0; color: var(--ui-muted); font-size: .76rem; }
.call-transcript, .call-history-content { max-height: min(330px, 45dvh); overflow: auto; scrollbar-width: thin; }
.call-transcript { display: flex; flex-direction: column; gap: .4rem; }
.call-transcript article { align-self: flex-start; max-width: 88%; padding: .42rem .6rem; border-radius: .6rem; background: var(--ui-control); overflow-wrap: anywhere; }
.call-transcript article.transcript-user { align-self: flex-end; background: color-mix(in srgb, var(--ui-primary) 13%, var(--ui-surface)); }
.call-transcript article small { color: var(--ui-muted); font-size: .68rem; }
.call-transcript article p, .call-detail-turn p, .call-detail-summary { white-space: pre-wrap; overflow-wrap: anywhere; font-size: .8rem; line-height: 1.6; }
.call-transcript .is-partial { opacity: .75; }
.call-settings { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; font-size: .8rem; }
.call-settings label { display: flex; align-items: center; flex-wrap: wrap; gap: .35rem; }
.call-settings select { max-width: min(100%, 240px); padding: .35rem .45rem; background: var(--ui-control); color: var(--ui-text); border-radius: .5rem; }
.call-history-row { display: flex; gap: .5rem; align-items: center; border-top: 1px solid var(--ui-border); }
.call-history-row > button:first-child { display: flex; flex: 1; flex-wrap: wrap; gap: .5rem; align-items: center; text-align: left; padding: .55rem 0; font-size: .8rem; }
.call-history-row span { color: var(--ui-muted); font-size: .72rem; }
.call-detail-turn { padding: .5rem 0; border-top: 1px solid var(--ui-border); }
.call-detail-summary { margin-bottom: .5rem; }
.call-shell button:disabled { opacity: .5; cursor: default; }
.call-shell :is(a, button, input, select):focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 3px; }
@media (prefers-reduced-motion: reduce) {
  .call-wave.is-active i { animation: none; transform: scaleY(1); }
  .call-friend-avatar { transition: none; }
}
</style>
