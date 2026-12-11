import {ref, computed, onBeforeUnmount, onMounted} from 'vue'

// One bounded polling request at a time. Revisions prevent an older poll from undoing an answer.
export function useVocabularyRoom(api, onFinished = () => {}) {
  const room = ref(null), busy = ref(false), error = ref(''), clock = ref(Date.now()), connected = ref(true)
  const moving = ref(false)
  let version = 0, disposed = false, timer, clockTimer, controller, inFlight = false
  let offset = 0, finishedGame = ''
  const remaining = computed(() => Math.max(0, Math.ceil((Date.parse(room.value?.question?.deadline || '') - clock.value) / 1000)) || 0)
  function accept(data) {
    if (!data || (room.value && (data.unchanged || room.value.id === data.id) && data.revision < room.value.revision)) return
    if (data.server_time) offset = Date.parse(data.server_time) - Date.now()
    clock.value = Date.now() + offset
    if (data.unchanged) {
      if (room.value && data.revision === room.value.revision) {
        const currentPlayers = new Map(room.value.players.map(player => [player.id, player]))
        room.value.players = data.players.map(player => ({...currentPlayers.get(player.id), ...player}))
      }
      return
    }
    room.value = data
    if (data.state === 'finished' && finishedGame !== data.game_id) {finishedGame = data.game_id; onFinished()}
  }
  function schedule() {
    clearTimeout(timer)
    if (disposed || !room.value) return
    const {state, mode, question, answers, players} = room.value
    let interval = state === 'waiting' ? 1400 : 3500
    if (state === 'playing') {
      if (mode === 'battle') interval = question?.revealing ? 90 : 160
      else interval = question?.cards?.length && answers?.length >= question.cards.length && players.length > 1 ? 450 : 1050

      const nextChange = Date.parse(question?.revealing ? question.next_at : question?.deadline)
      const untilChange = nextChange - (Date.now() + offset)
      if (untilChange > -250) interval = Math.min(interval, Math.max(90, untilChange + 35))
    }
    timer = setTimeout(poll, globalThis.document?.hidden ? 10000 : interval)
  }
  async function poll() {
    if (disposed || !room.value || inFlight || busy.value) {schedule(); return}
    const own = version, id = room.value.id
    inFlight = true; controller = new AbortController()
    try {
      const {data} = await api.get(`/api/vocabulary/rooms/${id}/`, {params: {revision: room.value.revision}, signal: controller.signal, timeout: 10000})
      if (own !== version || disposed) return
      accept(data.room); connected.value = true
    } catch (e) {
      if (own !== version || disposed || e.code === 'ERR_CANCELED') return
      connected.value = false
      if ([403,404].includes(e.response?.status)) {room.value = null; error.value = '房间已删除或你已被移出，请重新加入'}
    } finally {inFlight = false; if (own === version) schedule()}
  }
  async function request(url, payload, method = 'post', switching = false, onResponse, movement = false) {
    if (busy.value || disposed || (movement && moving.value)) return false
    if (switching) {version++; moving.value = false; controller?.abort(); clearTimeout(timer)}
    const own = version
    const pending = movement ? moving : busy
    pending.value = true
    if (!movement) error.value = ''
    try {
      const {data} = await (method === 'delete' ? api.delete(url, {timeout: 15000}) : api[method](url, payload, {timeout: 15000}))
      if (own !== version || disposed) return false
      if (data.room) accept(data.room)
      onResponse?.(data)
      connected.value = true
      return true
    } catch (e) {
      if (own === version && !disposed) {
        if (e.response?.data?.room) accept(e.response.data.room)
        error.value = e.response?.data?.result || e.response?.data?.detail || '操作失败，请检查网络后重试'
      }
      return false
    } finally {if (own === version) {pending.value = false; schedule()}}
  }
  function clear() {version++; controller?.abort(); clearTimeout(timer); room.value = null; busy.value = false; moving.value = false; error.value = ''}
  function resumeVisibleRoom() {
    if (!globalThis.document?.hidden && room.value) void poll()
  }
  clockTimer = setInterval(() => {clock.value = Date.now() + offset}, 250)
  onMounted(() => globalThis.document?.addEventListener?.('visibilitychange', resumeVisibleRoom))
  onBeforeUnmount(() => {
    disposed = true
    clear()
    clearInterval(clockTimer)
    globalThis.document?.removeEventListener?.('visibilitychange', resumeVisibleRoom)
  })
  return {room, busy, moving, error, clock, remaining, connected, request, clear, poll}
}
