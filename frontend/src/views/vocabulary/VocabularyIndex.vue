<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {useRoute, useRouter} from 'vue-router'
import api from '@/js/http/api.js'
import {useUserStore} from '@/stores/user.js'
import {useMusicStore} from '@/stores/music.js'
import {useVocabularyRoom} from '@/js/utils/vocabulary_room.js'
import VocabularyBattle from './VocabularyBattle.vue'
import VocabularyBoss from './VocabularyBoss.vue'
import VocabularySprint from './VocabularySprint.vue'
import VocabularyTreasure from './VocabularyTreasure.vue'
import VocabularyTrain from './VocabularyTrain.vue'

const user = useUserStore(), music = useMusicStore(), route = useRoute(), router = useRouter()
const catalog = ref({total: 0, stats: {}, categories: []}), tab = ref('play'), pageError = ref(''), notice = ref('')
const modes = [
  {id:'train', icon:'▰', name:'词义列车', description:'把货箱送到中文站台，连续分流可为列车提速。'},
  {id:'treasure', icon:'◇', name:'迷雾寻宝', description:'在补给、探索和冒险之间选路，认出正确释义来积攒宝石。'},
  {id:'sprint', icon:'ϟ', name:'闪电选义', description:'限时四选一，答对 70% 即可让青蛙抵达对岸。'},
  {id:'pairs', icon:'⌘', name:'翻牌配对', description:'每轮配对四个词。按 A–D 选英文，按 1–4 选中文。'},
  {id:'boss', icon:'♜', name:'协作打怪', description:'答对造成伤害，答错使 Boss 回血。全队答对可触发协作连击。'},
  {id:'puzzle', icon:'▦', name:'释义拼图', description:'按顺序选中文片段，拼出释义。键盘也能选片和撤销。'},
  {id:'battle', icon:'⚔', name:'词汇擂台', description:'英译汉充能，升级解锁技能。支持双人对战或单人打怪。'},
]
const paceSeconds = {pairs: [45, 60, 90], puzzle: [25, 35, 60], treasure: [25, 35, 60]}
const paces = ['快速', '标准', '从容', '加长']
const mode = ref('sprint'), category = ref(''), rounds = ref(10), seconds = ref(25), roomName = ref(''), isPublic = ref(true)
const rooms = ref([]), roomsLoading = ref(false), joinCode = ref(''), selectedWord = ref(null)
const selectedPieces = ref([]), focusedPiece = ref(null), catalogLoading = ref(false)
const battleNotice = ref('')
const focusPreference = ref(null)
const questionPanel = ref(null)
const scenePanel = ref(null)
const lastAnswer = ref(null)
let answerTimer
const words = ref([]), wordsLoading = ref(false), wordsMore = ref(false), wordQuery = ref(''), wordScope = ref('all'), wordCategory = ref(''), revealed = ref(new Set()), favoriteBusy = ref(new Set())
const recallMode = ref(false), recallQueue = ref([]), recallIndex = ref(0), recallMissed = ref([])
const recallBusy = ref(false), recallCorrect = ref(0), recallWrong = ref(0)
let disposed = false, wordsController, wordVersion = 0, submittedQuery = ''
const game = useVocabularyRoom(api, () => {void loadCatalog()})
const {room, busy, moving, error, clock, remaining, connected} = game
const own = computed(() => room.value?.owner_id === user.id)
const me = computed(() => room.value?.players?.find(player => player.id === user.id))
const rankingValue = player => {
  if (room.value?.mode === 'treasure') return player.gems ?? 0
  if (room.value?.mode === 'train') return player.train_distance ?? 0
  return player.score
}
const rankedPlayers = computed(() => {
  const players = room.value?.players || []
  if (room.value?.state === 'waiting' || !['treasure', 'train'].includes(room.value?.mode)) return players
  return [...players].sort((a, b) => rankingValue(b) - rankingValue(a) || b.score - a.score)
})
const modeName = id => (id === 'orbit' ? '词义练习（旧房间）' : modes.find(item => item.id === id)?.name || id)
const timeOptions = computed(() => paceSeconds[mode.value] || [15, 25, 45, 60])
const visibleRooms = computed(() => rooms.value.filter(item => item.mode !== 'orbit' || item.mine || item.joined))
const stats = computed(() => catalog.value.stats || {})
const accuracy = computed(() => stats.value.attempts ? Math.round(stats.value.correct / stats.value.attempts * 100) : 0)
const recallWord = computed(() => recallQueue.value[recallIndex.value] || null)
const recallFinished = computed(() => recallMode.value && recallIndex.value >= recallQueue.value.length)
const recallPercent = computed(() => recallQueue.value.length ? Math.min(100, recallIndex.value / recallQueue.value.length * 100) : 0)
const myAnswers = computed(() => room.value?.answers || [])
const done = id => myAnswers.value.find(answer => answer.word_id === id)
const allDone = computed(() => !!room.value?.question && room.value.question.cards.every(card => done(card.id)))
const key = computed(() => `${room.value?.game_id}:${room.value?.round_index}`)
const timePercent = computed(() => Math.min(100, remaining.value / (room.value?.seconds || 1) * 100))
const revealRemaining = computed(() => Math.max(0, Math.ceil((Date.parse(room.value?.question?.next_at) - clock.value) / 1000)) || 0)
const sprintGoal = computed(() => Math.max(1, Math.ceil((room.value?.rounds || 0) * .7)))
const sprintCleared = computed(() => (room.value?.sprint?.correct || 0) >= sprintGoal.value)
const gameCategories = computed(() => catalog.value.categories.filter(item => mode.value !== 'puzzle' || item.puzzle_count > 0))
const canAnswer = computed(() => !!room.value?.question && !room.value.question.revealing && remaining.value > 0 && !busy.value && !allDone.value)
const puzzle = computed(() => room.value?.question?.puzzle)
const puzzlePieces = computed(() => selectedPieces.value.map(id => puzzle.value?.pieces.find(piece => piece.id === id)).filter(Boolean))
const focusedSlot = computed(() => selectedPieces.value.indexOf(focusedPiece.value))
const currentFeedback = computed(() => myAnswers.value.at(-1))
const questionFeedback = computed(() => currentFeedback.value
  ? {...currentFeedback.value, roundKey: key.value}
  : lastAnswer.value)
const previousCorrect = computed(() => {
  const result = lastAnswer.value
  if (result?.correct && result.round < room.value?.round_index && !currentFeedback.value) return result
  return null
})
const pairsKeys = ['A', 'B', 'C', 'D']
const matchingLetters = computed(() => {
  const cards = room.value?.question?.cards || []
  return new Map(myAnswers.value.filter(answer => answer.correct).map(answer => [
    answer.choice_id, pairsKeys[cards.findIndex(card => card.id === answer.word_id)],
  ]))
})
const liveReview = computed(() => (room.value?.review || []).filter(word => !done(word.id)?.correct))
const answerHint = computed(() => {
  const feedback = currentFeedback.value
  if (!feedback || !room.value) return ''
  if (feedback.correct) {
    const points = `+${feedback.points || 0} 分`
    if (room.value.mode === 'battle') return `${points} · ${arena.value?.practice ? '答对，下一题立即开始' : '答对，等待对手完成本题'}`
    return `答对了 · ${points}${me.value?.combo > 1 ? ` · ${me.value.combo} 连击` : ''}`
  }
  const next = room.value.mode === 'battle'
    ? room.value.question?.revealing ? '2秒后继续' : '等待对手完成本题'
    : room.value.mode === 'pairs'
      ? allDone.value ? '等待队友完成本轮' : '继续匹配剩余词条'
      : room.value.question?.revealing ? '本轮结束后继续' : '等待队友完成本轮'
  return `${feedback.choice_id === null && !puzzle.value ? '未作答' : '答错了'} · ${next}`
})
const correctChoice = computed(() => room.value?.review?.[0]?.correct_choice_id)
const arena = computed(() => room.value?.arena)
const bossScene = computed(() => room.value?.mode === 'boss' && !!room.value.team && ['playing', 'finished'].includes(room.value.state))
const sprintScene = computed(() => room.value?.mode === 'sprint' && ['playing', 'finished'].includes(room.value.state))
const hasScene = computed(() => Boolean(arena.value || bossScene.value || sprintScene.value))
const treasureMode = computed(() => room.value?.mode === 'treasure')
const trainMode = computed(() => room.value?.mode === 'train')
const hasCustomQuiz = computed(() => treasureMode.value || trainMode.value)
const playingSolo = computed(() => room.value?.state !== 'waiting' && room.value?.players.length === 1)
const gameActive = computed(() => tab.value === 'play' && room.value?.state === 'playing')
const focusMode = computed(() => gameActive.value && (focusPreference.value ?? (hasScene.value || hasCustomQuiz.value)))
const leaderboardTitle = computed(() => {
  if (room.value?.state === 'waiting') return '玩家'
  if (treasureMode.value) return '宝石排行'
  if (trainMode.value) return '里程排行'
  return '排行榜'
})
const battleOutcome = computed(() => {
  const result = arena.value?.result
  if (!result) return '本局结束'
  if (result.winner_id === null) return '双方战平'
  if (result.winner_id === user.id) {
    if (result.reason === 'forfeit') return '对手退出，你获胜'
    return arena.value.practice ? '训练胜利' : '擂台获胜'
  }
  return arena.value.practice ? '训练结束，记忆守卫获胜' : '对手获胜'
})
let battleSequence = 0
watch(key, () => {selectedWord.value = null; resetPieces()})
watch(focusMode, value => {
  document.documentElement.classList.toggle('vocabulary-battle-active', value)
  if (value && music.showDetails) music.toggleDetails()
}, {immediate: true, flush: 'post'})
watch(() => room.value?.id, () => { focusPreference.value = null })
watch(() => room.value?.game_id, () => {
  battleSequence = 0; battleNotice.value = ''; lastAnswer.value = null
  clearTimeout(answerTimer)
}, { flush: 'sync' })
watch(() => arena.value?.events.at(-1)?.id, () => {battleNotice.value = ''})
watch(mode, value => {
  seconds.value = timeOptions.value[1]
  rounds.value = value === 'pairs' ? 5 : 10
  if (category.value && !gameCategories.value.some(item => item.category === category.value)) category.value = ''
})

async function loadCatalog() {
  if (catalogLoading.value) return
  catalogLoading.value = true
  try {const {data} = await api.get('/api/vocabulary/catalog/', {timeout: 10000}); if (!disposed) catalog.value = data}
  catch {if (!disposed) pageError.value = '词库暂时无法加载'}
  finally {catalogLoading.value = false}
}
async function loadRooms() {
  if (roomsLoading.value) return
  roomsLoading.value = true
  try {const {data} = await api.get('/api/vocabulary/rooms/', {timeout: 10000}); if (!disposed) rooms.value = data.rooms}
  catch {if (!disposed) pageError.value = '房间列表读取失败'}
  finally {roomsLoading.value = false}
}
async function rememberRoom() {
  if (room.value) await router.replace({query: {...route.query, room: room.value.code}})
}
async function create(solo = false) {
  pageError.value = ''
  const ok = await game.request('/api/vocabulary/rooms/', {name: roomName.value, mode: mode.value, category: category.value, rounds: rounds.value, seconds: seconds.value, is_public: solo ? false : isPublic.value, start_now: solo}, 'post', true)
  if (!ok) return
  await rememberRoom()
  if (solo && room.value?.state === 'waiting') await control('start')
}
async function join(code = joinCode.value) {
  const normalized = String(code || '').trim().toUpperCase()
  pageError.value = ''
  if (!/^[A-Z2-9]{8}$/.test(normalized)) {pageError.value = '请输入8位房间码'; return}
  if (room.value?.code === normalized) return
  if (await game.request('/api/vocabulary/rooms/join/', {code: normalized}, 'post', true)) {tab.value = 'play'; await rememberRoom()}
}
async function control(action, extra = {}) {
  if (room.value) await game.request(`/api/vocabulary/rooms/${room.value.id}/control/`, {action, ...extra})
}
function trainHint() {
  if (!trainMode.value || !canAnswer.value) return
  void control('train_hint', {game_id: room.value.game_id, round_index: room.value.round_index})
}
async function battleCommand(command) {
  const current = room.value
  const isMovement = command.command === 'move'
  if ((!isMovement && busy.value) || (isMovement && moving.value) || current?.state !== 'playing' || !current.arena) return
  const me = current.arena.fighters.find(fighter => fighter.id === user.id)
  if (!me?.hp) return
  battleSequence = Math.max(battleSequence, me.seq) + 1
  const payload = {action: 'battle', game_id: current.game_id, seq: battleSequence, ...command}
  await game.request(`/api/vocabulary/rooms/${current.id}/control/`, payload, 'post', false, data => {battleNotice.value = data.notice || ''}, isMovement)
}
async function leave(remove = false) {
  if (!room.value) return
  if (remove && !confirm('删除此房间？所有玩家将退出，个人学习记录会保留。')) return
  const id = room.value.id
  const ok = await game.request(`/api/vocabulary/rooms/${id}/${remove ? '' : 'control/'}`, remove ? undefined : {action:'leave'}, remove ? 'delete' : 'post')
  if (ok) {
    game.clear(); const query = {...route.query}; delete query.room; await router.replace({query})
    void loadCatalog(); void loadRooms()
  }
}
async function submitAnswer(answerData) {
  const current = room.value
  if (!canAnswer.value) return
  const word = current.mode === 'pairs' ? selectedWord.value : current.question.cards[0].id
  if (!word || done(word)) return
  const submittedRound = current.round_index
  const term = current.question.cards.find(card => card.id === word)?.term
  const ok = await game.request(`/api/vocabulary/rooms/${current.id}/answers/`, {
    game_id: current.game_id, round_index: submittedRound, word_id: word, ...answerData,
  }, 'post', false, ({ answer: result }) => {
    if (!result || result.word_id !== word || room.value?.game_id !== current.game_id) return
    lastAnswer.value = { ...result, term, round: submittedRound, roundKey: `${current.game_id}:${submittedRound}` }
    clearTimeout(answerTimer)
    answerTimer = setTimeout(() => { lastAnswer.value = null }, 2200)
  })
  if (ok && current.mode === 'pairs' && room.value?.game_id === current.game_id && room.value?.round_index === submittedRound) {
    selectedWord.value = room.value.question?.cards.find(card => !done(card.id))?.id ?? null
  }
}
function answer(choice) {void submitAnswer({choice_id: choice})}
function addPiece(id) {
  if (canAnswer.value && puzzle.value && selectedPieces.value.length < puzzle.value.size && !selectedPieces.value.includes(id)) {
    selectedPieces.value = [...selectedPieces.value, id]
    focusedPiece.value = id
  }
}
function removePiece(id) {
  if (!canAnswer.value) return
  selectedPieces.value = selectedPieces.value.filter(piece => piece !== id)
  if (focusedPiece.value === id) focusedPiece.value = selectedPieces.value.at(-1) ?? null
}
function resetPieces() {
  selectedPieces.value = []
  focusedPiece.value = null
}
function shiftPiece(direction) {
  const index = focusedSlot.value
  const adjacent = index + direction
  if (!canAnswer.value || index < 0 || adjacent < 0 || adjacent >= selectedPieces.value.length) return
  const next = [...selectedPieces.value]
  next[index] = selectedPieces.value[adjacent]
  next[adjacent] = selectedPieces.value[index]
  selectedPieces.value = next
}
function gameKey(event) {
  if (event.isComposing || event.repeat || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey ||
      event.target?.closest?.('input, textarea, select, [contenteditable]')) return
  if (tab.value === 'words' && recallMode.value && recallWord.value) {
    if (event.code === 'Space' && !revealed.value.has(recallWord.value.id) && !event.target?.closest?.('button')) {
      event.preventDefault(); flip(recallWord.value.id); return
    }
    if (revealed.value.has(recallWord.value.id) && ['1','2'].includes(event.key)) {
      event.preventDefault(); void gradeRecall(event.key === '1')
    }
    return
  }
  if (tab.value !== 'play' || !canAnswer.value || hasCustomQuiz.value || event.defaultPrevented) return
  const index = /^[1-9]$/.test(event.key) ? Number(event.key) - 1 : -1
  if (room.value.mode === 'puzzle' && puzzle.value) {
    const piece = puzzle.value.pieces[index]
    if (piece) {
      event.preventDefault()
      addPiece(piece.id)
    } else if (event.key === 'Backspace' && selectedPieces.value.length) {
      event.preventDefault()
      removePiece(focusedPiece.value ?? selectedPieces.value.at(-1))
    } else if (['ArrowLeft', 'ArrowRight'].includes(event.key) && event.target?.closest?.('.vocab-puzzle-slots')) {
      event.preventDefault()
      shiftPiece(event.key === 'ArrowLeft' ? -1 : 1)
    } else if (event.key === 'Enter' && selectedPieces.value.length === puzzle.value.size &&
        !event.target?.closest?.('button, a, summary')) {
      event.preventDefault()
      void submitAnswer({piece_ids: selectedPieces.value})
    }
    return
  }
  if (room.value.mode === 'pairs') {
    const letter = pairsKeys.indexOf(event.key.toUpperCase())
    const card = room.value.question.cards[letter]
    if (card && !done(card.id)) {
      event.preventDefault()
      selectedWord.value = card.id
      return
    }
    if (!selectedWord.value) return
  }
  const choice = room.value.question.choices[index]
  if (choice && (room.value.mode !== 'pairs' || !matchingLetters.value.has(choice.id))) {
    event.preventDefault()
    answer(choice.id)
  }
}
async function invite() {
  try {await navigator.clipboard.writeText(`${location.origin}/vocabulary?room=${room.value.code}`); notice.value = '邀请链接已复制'}
  catch {notice.value = `分享房间码：${room.value.code}`}
}
async function loadWords(append = false) {
  if (append && wordsLoading.value) return
  const ownVersion = ++wordVersion
  wordsController?.abort(); wordsController = new AbortController()
  wordsLoading.value = true; pageError.value = ''
  if (!append) {words.value = []; wordsMore.value = false; revealed.value = new Set()}
  try {
    const {data} = await api.get('/api/vocabulary/words/', {signal: wordsController.signal, timeout: 10000, params: {q: submittedQuery, scope: wordScope.value, category: wordCategory.value, offset: append ? words.value.length : 0}})
    if (disposed || ownVersion !== wordVersion) return
    words.value = append ? [...words.value, ...data.words] : data.words; wordsMore.value = data.has_more
  } catch (e) {if (!disposed && ownVersion === wordVersion && e.code !== 'ERR_CANCELED') pageError.value = '词汇加载失败，请重试'}
  finally {if (ownVersion === wordVersion) wordsLoading.value = false}
}
function searchWords() { submittedQuery = wordQuery.value.trim(); void loadWords() }
function flip(id) {const set = new Set(revealed.value); if (set.has(id)) set.delete(id); else set.add(id); revealed.value = set}
function shuffled(items) {
  const result = [...items]
  const entropy = new Uint32Array([Math.floor(Math.random() * 0x100000000)])
  globalThis.crypto?.getRandomValues?.(entropy)
  let state = (Date.now() ^ Math.floor((globalThis.performance?.now?.() || 0) * 1000) ^ entropy[0]) >>> 0
  if (!state) state = 0x9e3779b9
  const random = () => {
    state ^= state << 13; state ^= state >>> 17; state ^= state << 5
    return (state >>> 0) / 0x100000000
  }
  for (let index = result.length - 1; index > 0; index--) {
    const swap = Math.floor(random() * (index + 1))
    ;[result[index], result[swap]] = [result[swap], result[index]]
  }
  return result
}
function startRecall(items = words.value) {
  if (!items.length) return
  recallQueue.value = shuffled(items)
  recallIndex.value = 0
  recallMissed.value = []
  recallCorrect.value = 0
  recallWrong.value = 0
  revealed.value = new Set()
  recallMode.value = true
}
function stopRecall() {
  recallMode.value = false
  recallQueue.value = []
  recallIndex.value = 0
  recallMissed.value = []
  revealed.value = new Set()
  if (!words.value.length) void loadWords()
}
function practiceRoundMistakes() {
  if (!room.value?.review.length) return
  tab.value = 'words'
  startRecall(room.value.review)
}
function retryRecallMissed() {
  if (!recallMissed.value.length) return
  recallQueue.value = shuffled(recallMissed.value)
  recallMissed.value = []
  recallIndex.value = 0
  recallCorrect.value = 0
  recallWrong.value = 0
  revealed.value = new Set()
}
async function gradeRecall(remembered) {
  const word = recallWord.value
  if (!word || recallBusy.value || !revealed.value.has(word.id)) return
  recallBusy.value = true
  pageError.value = ''
  try {
    const {data} = await api.patch('/api/vocabulary/words/', {word_id: word.id, remember: remembered}, {timeout: 10000})
    if (disposed) return
    const progress = data.progress || {}
    word.attempts = progress.attempts ?? ((word.attempts || 0) + 1)
    word.mistakes = progress.mistakes ?? ((word.mistakes || 0) + (remembered ? 0 : 1))
    word.box = progress.box ?? (remembered ? Math.min(5, (word.box || 0) + 1) : 0)
    if (remembered) recallCorrect.value++
    else {recallWrong.value++; recallMissed.value.push(word)}
    recallIndex.value++
    revealed.value = new Set()
    notice.value = remembered ? `记忆等级 ${word.box}/5 · 下次复习已安排` : '已加入错词复习，稍后可以再练一轮'
    void loadCatalog()
  } catch {pageError.value = '复习结果保存失败，请重试'}
  finally {recallBusy.value = false}
}
async function favorite(word) {
  if (favoriteBusy.value.has(word.id)) return
  favoriteBusy.value.add(word.id)
  try {
    const {data} = await api.patch('/api/vocabulary/words/', {word_id: word.id, favorite: !word.favorite}, {timeout: 10000})
    if (!disposed) {
      word.favorite = data.favorite
      if (wordScope.value === 'favorite' && !word.favorite) void loadWords()
      void loadCatalog()
    }
  }
  catch {pageError.value = '收藏操作失败，请重试'}
  finally {favoriteBusy.value.delete(word.id)}
}
watch([tab, wordScope, wordCategory], () => {
  if (tab.value === 'words' && !recallMode.value) void loadWords()
})
watch(() => route.query.room, code => {if (code && code !== room.value?.code) void join(code)})
onMounted(() => {
  void loadCatalog(); void loadRooms()
  if (route.query.room) void join(route.query.room)
  globalThis.window?.addEventListener('keydown', gameKey)
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(answerTimer)
  document.documentElement.classList.remove('vocabulary-battle-active')
  wordsController?.abort()
  globalThis.window?.removeEventListener('keydown', gameKey)
})
</script>

<template>
  <main class="vocab-page" :class="{'vocab-page-fullscreen': focusMode, 'vocab-page-live': gameActive}">
    <header v-if="!focusMode" class="vocab-header">
      <nav class="vocab-tabs" aria-label="词汇模块">
        <button type="button" :aria-pressed="tab === 'play'" @click="tab = 'play'">{{ room && tab !== 'play' ? '返回游戏' : '游戏' }}</button>
        <button type="button" :aria-pressed="tab === 'words'" @click="tab = 'words'">词库</button>
      </nav>
    </header>

    <p v-if="!gameActive && (pageError || error)" class="vocab-alert" role="alert">
      {{ error || pageError }}
      <button v-if="!catalog.total && !catalogLoading" type="button" class="text-link" @click="pageError = ''; loadCatalog()">重试</button>
    </p>
    <p v-if="!gameActive && notice" class="vocab-notice" role="status">{{ notice }} <button type="button" aria-label="关闭提示" @click="notice = ''">×</button></p>

    <section v-if="tab === 'play' && !room" class="vocab-lobby-grid">
      <section class="vocab-panel">
        <h2>开始练习</h2>
        <div class="vocab-mode-grid" aria-label="游戏玩法">
          <button v-for="item in modes" :key="item.id" type="button" class="vocab-mode"
            :class="[`mode-${item.id}`, {selected: mode === item.id}]" :aria-pressed="mode === item.id" :title="item.description" @click="mode = item.id">
            <span class="vocab-mode-icon" aria-hidden="true">{{ item.icon }}</span>
            <strong>{{ item.name }}</strong>
          </button>
        </div>
        <div class="vocab-fields vocab-game-settings">
          <label>词汇范围
            <select v-model="category" class="select select-sm">
              <option value="">全部词项 · 错词优先</option>
              <option v-for="item in gameCategories" :key="item.category" :value="item.category">
                {{ item.category }} · {{ mode === 'puzzle' ? item.puzzle_count : item.count }}
              </option>
            </select>
          </label>
          <label v-if="mode !== 'battle'">轮数
            <select v-model.number="rounds" class="select select-sm">
              <option v-for="count in [5, 10, 15, 20]" :key="count" :value="count">{{ count }}轮</option>
            </select>
          </label>
          <label>每轮节奏
            <select v-model.number="seconds" class="select select-sm">
              <option v-for="(time, index) in timeOptions" :key="time" :value="time">{{ paces[index] }} · {{ time }} 秒</option>
            </select>
          </label>
        </div>
        <details class="vocab-settings">
          <summary>房间设置</summary>
          <div class="vocab-fields"><label>房间名称<input v-model="roomName" maxlength="80" class="input input-sm" placeholder="自定义名称" /></label></div>
          <label class="vocab-check"><input v-model="isPublic" type="checkbox" class="checkbox checkbox-sm" />公开多人房间</label>
        </details>
        <div class="vocab-actions">
          <button type="button" class="btn btn-primary" :disabled="busy || !catalog.total" @click="create(true)">{{ mode === 'battle' ? '单人打怪' : '单人开练 →' }}</button>
          <button type="button" class="btn" :disabled="busy || !catalog.total" @click="create(false)">创建多人房间</button>
        </div>
      </section>

      <section class="vocab-panel">
        <h2>多人房间</h2>
        <form class="vocab-join" @submit.prevent="join()">
          <input v-model="joinCode" aria-label="8位房间码" class="input input-sm" maxlength="8" placeholder="8位房间码" autocapitalize="characters" />
          <button class="btn btn-sm" :disabled="busy">加入</button>
        </form>
        <div class="vocab-section-title"><h3>可加入的房间</h3><button type="button" class="text-link" :disabled="roomsLoading" @click="pageError = ''; loadRooms()">{{ roomsLoading ? '刷新中…' : '刷新' }}</button></div>
        <div class="vocab-rooms">
          <button v-for="item in visibleRooms" :key="item.id" type="button" :disabled="busy" @click="join(item.code)">
            <span><strong>{{ item.name }}</strong><small>{{ modeName(item.mode) }} · {{ item.category || '全部词汇' }}</small></span>
            <span>{{ (item.mine || item.joined) && item.state === 'playing' ? '重连' : `${item.players}/${item.capacity || 8}` }} ›</span>
          </button>
          <p v-if="!visibleRooms.length" class="vocab-empty">{{ roomsLoading ? '正在加载…' : '暂无可加入的房间' }}</p>
        </div>
      </section>
    </section>

    <section v-else-if="tab === 'play' && room" class="vocab-active-room" :class="`mode-${room.mode}`">
      <header class="vocab-room-bar" :class="{ 'vocab-room-bar-live': gameActive }">
        <div class="vocab-room-title">
          <h1>{{ modeName(room.mode) }}</h1>
          <p v-if="!room.solo_practice && !arena?.practice"><span>{{ room.name }}</span><span>{{ room.code }}</span></p>
        </div>
        <div class="vocab-room-tools">
          <button v-if="!connected" type="button" class="btn btn-sm" @click="game.poll">重连</button>
          <button v-if="gameActive && hasScene" type="button" class="btn btn-sm vocab-jump-area" @click="questionPanel?.focus()">答题</button>
          <button v-if="gameActive" type="button" class="btn btn-sm" :aria-pressed="focusMode"
            @click="focusPreference = !focusMode">{{ focusMode ? '退出专注' : '专注模式' }}</button>
          <button v-if="!room.solo_practice && !arena?.practice" type="button" class="btn btn-sm" @click="invite">邀请</button>
          <button type="button" class="btn btn-sm" :disabled="busy" @click="leave()">退出</button>
          <button v-if="own && !(arena && !arena.practice && gameActive) && !focusMode" type="button" class="btn btn-sm" :disabled="busy" @click="leave(true)">删除房间</button>
        </div>
      </header>
      <p v-if="gameActive && (error || pageError)" class="vocab-alert" role="alert">{{ error || pageError }}</p>
      <p v-if="gameActive && notice" class="vocab-notice" role="status">
        {{ notice }} <button type="button" aria-label="关闭提示" @click="notice = ''">×</button>
      </p>
      <div class="vocab-game-grid" :class="{ 'vocab-stage-grid': hasScene, 'vocab-quiz-solo': !hasScene && playingSolo }">
        <section v-if="arena" ref="scenePanel" tabindex="-1" class="vocab-panel vocab-scene-slot vocab-battle-panel" aria-label="擂台画面">
          <VocabularyBattle :key="room.game_id" :arena="arena" :players="room.players" :user-id="user.id" :clock="clock"
            :active="room.state === 'playing'" :busy="busy" :moving="moving" :notice="battleNotice" @command="battleCommand" />
        </section>
        <section v-else-if="bossScene" ref="scenePanel" tabindex="-1" class="vocab-panel vocab-scene-slot vocab-boss-panel" aria-label="Boss 画面">
          <VocabularyBoss :key="room.game_id" :team="room.team" :players="room.players" :round="Math.min(room.round_index + 1, room.rounds)"
            :user-id="user.id" :answer="currentFeedback" :me-answered="allDone" :finished="room.state === 'finished'" />
        </section>
        <section v-else-if="sprintScene" ref="scenePanel" tabindex="-1" class="vocab-panel vocab-scene-slot vocab-sprint-panel" aria-label="渡河画面">
          <VocabularySprint :key="room.game_id" :progress="room.sprint" :goal="sprintGoal" :combo="me?.combo"
            :finished="room.state === 'finished'" />
        </section>
        <section ref="questionPanel" tabindex="-1" class="vocab-panel vocab-arena" aria-label="答题区">
          <header v-if="room.state === 'playing' && room.question" class="vocab-question-header">
            <div class="vocab-round-bar">
              <span>{{ room.mode === 'battle' ? `第 ${room.round_index + 1} 题` : `第 ${room.round_index + 1} / ${room.rounds} 轮` }}</span>
              <span v-if="arena?.first_id === user.id" class="vocab-combo">抢答 +2 经验、+2 词能</span>
              <span v-else-if="me?.combo > 1 && !sprintScene && !hasCustomQuiz" class="vocab-combo">{{ me.combo }} 连击</span>
              <strong :class="{urgent: remaining <= 5 && !room.question.revealing}">{{ room.question.revealing ? (revealRemaining ? `释义 · ${revealRemaining}s` : '同步中…') : `${remaining}s` }}</strong>
              <button v-if="hasScene" type="button" class="text-link vocab-jump-area" @click="scenePanel?.focus()">回到画面</button>
            </div>
            <div class="vocab-time-track" :class="{ 'time-low': remaining <= 5 && !room.question.revealing }" aria-hidden="true">
              <i :style="{width: `${room.question.revealing ? 0 : timePercent}%`}"></i>
            </div>
          </header>
          <VocabularyTrain v-if="trainMode && (room.state === 'playing' || room.state === 'finished')"
            :key="room.game_id" :question="room.question" :round-key="key" :can-answer="canAnswer"
            :correct-choice-id="correctChoice" :feedback="questionFeedback" :progress="room.train"
            :finished="room.state === 'finished'" @answer="answer" @hint="trainHint" />
          <template v-if="room.state === 'waiting'">
            <h2>等待开局</h2>
            <p v-if="room.mode !== 'battle'" class="vocab-muted">{{ room.rounds }} 轮 · 每轮 {{ room.seconds }} 秒</p>
            <p v-if="room.mode === 'battle' && room.players.length < 2" class="vocab-muted">邀请一名对手加入后开局。</p>
            <div class="vocab-actions">
              <button v-if="own" type="button" class="btn btn-primary" :disabled="busy || (room.mode === 'battle' && room.players.length < 2) || (room.mode !== 'battle' && room.players.some(player => player.id !== user.id && !player.ready))" @click="control('start')">{{ room.mode === 'battle' ? '开始对战' : '开始挑战' }}</button>
              <button v-else type="button" class="btn btn-primary" :disabled="busy" @click="control('ready', {ready: !me?.ready})">{{ me?.ready ? '取消准备' : '准备' }}</button>
            </div>
          </template>

          <template v-else-if="room.state === 'playing' && room.question">
            <VocabularyTreasure v-if="treasureMode" :key="room.game_id" :question="room.question" :round-key="key"
              :can-answer="canAnswer" :correct-choice-id="correctChoice" :feedback="questionFeedback"
              :round-index="room.round_index" :rounds="room.rounds" :progress="room.treasure" @answer="submitAnswer" />
            <template v-else-if="room.mode === 'pairs'">
              <div class="vocab-pair-progress">
                <span>已配对 {{ matchingLetters.size }}/{{ room.question.cards.length }}</span>
                <div aria-hidden="true"><i v-for="(_, index) in room.question.cards" :key="index" :class="{filled: index < matchingLetters.size}"></i></div>
              </div>
              <div class="vocab-pairs" :key="key">
                <div role="group" aria-label="英文牌">
                  <button v-for="(card, index) in room.question.cards" :key="card.id" type="button"
                    :class="{chosen: selectedWord === card.id, answered: done(card.id), correct: done(card.id)?.correct}"
                    :data-pair="done(card.id)?.correct ? pairsKeys[index] : undefined"
                    :aria-pressed="selectedWord === card.id" :aria-keyshortcuts="pairsKeys[index]"
                    :disabled="!!done(card.id) || !canAnswer" @click="selectedWord = card.id">
                    <kbd class="vocab-hotkey" aria-hidden="true">{{ pairsKeys[index] }}</kbd>
                    <span>{{ card.term }}</span><small v-if="done(card.id)" :aria-label="done(card.id).correct ? '正确' : '未答对'">{{ done(card.id).correct ? '✓' : '×' }}</small>
                  </button>
                </div>
                <div role="group" aria-label="中文释义牌">
                  <button v-for="(choice, index) in room.question.choices" :key="choice.id" type="button"
                    :class="{ correct: matchingLetters.has(choice.id) }" :data-pair="matchingLetters.get(choice.id)" :aria-keyshortcuts="String(index + 1)"
                    :disabled="!selectedWord || !canAnswer || matchingLetters.has(choice.id)" @click="answer(choice.id)">
                    <kbd class="vocab-hotkey" :aria-label="matchingLetters.has(choice.id) ? `已配对 ${matchingLetters.get(choice.id)}` : undefined">{{ matchingLetters.get(choice.id) || index + 1 }}</kbd>
                    <span>{{ choice.text }}</span>
                  </button>
                </div>
              </div>
            </template>

            <template v-else-if="!trainMode">
              <div class="vocab-question" :key="key">
                <span>{{ room.question.cards[0].part_of_speech }} {{ puzzle ? '· 选中文片段拼释义' : '· 选择中文释义' }}</span>
                <h2 :class="{'long-term': room.question.cards[0].term.length > 70}">{{ room.question.cards[0].term }}</h2>
              </div>
              <div v-if="puzzle" class="vocab-puzzle" :key="key">
                <div class="vocab-puzzle-slots" :class="{ 'vocab-puzzle-solved': currentFeedback?.correct }" aria-label="已选片段">
                  <template v-for="slot in puzzle.size" :key="slot">
                    <button v-if="puzzlePieces[slot-1]" type="button" :disabled="!canAnswer" :aria-label="`第 ${slot} 片 ${puzzlePieces[slot-1].text}`"
                      :aria-pressed="focusedPiece === puzzlePieces[slot-1].id" @click="focusedPiece = puzzlePieces[slot-1].id">{{ puzzlePieces[slot-1].text }}</button>
                    <span v-else aria-hidden="true">{{ slot }}</span>
                  </template>
                </div>
                <div class="vocab-puzzle-bank" aria-label="可选片段">
                  <button v-for="(piece, index) in puzzle.pieces" :key="piece.id" type="button"
                    :aria-keyshortcuts="String(index + 1)" :disabled="!canAnswer || selectedPieces.includes(piece.id) || selectedPieces.length >= puzzle.size" @click="addPiece(piece.id)">
                    <kbd class="vocab-hotkey" aria-hidden="true">{{ index + 1 }}</kbd>{{ piece.text }}
                  </button>
                </div>
                <div class="vocab-puzzle-tools">
                  <button type="button" class="btn btn-sm" :disabled="!canAnswer || focusedSlot <= 0" @click="shiftPiece(-1)">左移</button>
                  <button type="button" class="btn btn-sm" :disabled="!canAnswer || focusedSlot < 0 || focusedSlot >= selectedPieces.length - 1" @click="shiftPiece(1)">右移</button>
                  <button type="button" class="btn btn-sm" :disabled="!canAnswer || !selectedPieces.length"
                    aria-keyshortcuts="Backspace" @click="removePiece(focusedPiece ?? selectedPieces.at(-1))">移除</button>
                  <button type="button" class="btn btn-sm" :disabled="!canAnswer || !selectedPieces.length" @click="resetPieces">清空</button>
                  <button type="button" class="btn btn-sm btn-primary" :disabled="!canAnswer || selectedPieces.length !== puzzle.size"
                    aria-keyshortcuts="Enter" @click="submitAnswer({piece_ids: selectedPieces})">提交释义</button>
                </div>
              </div>
              <div v-else class="vocab-options" :key="key">
                <button v-for="(choice, index) in room.question.choices" :key="choice.id" type="button"
                  :class="{right: correctChoice === choice.id || (currentFeedback?.correct && currentFeedback?.choice_id === choice.id),
                    wrong: currentFeedback && !currentFeedback.correct && currentFeedback.choice_id === choice.id}"
                  :disabled="!canAnswer" :aria-keyshortcuts="String(index + 1)" @click="answer(choice.id)">
                  <span aria-hidden="true">{{ index + 1 }}</span>{{ choice.text }}
                </button>
              </div>
            </template>

            <div class="vocab-round-footer">
              <p v-if="answerHint && (!hasCustomQuiz || currentFeedback?.choice_id == null)" class="vocab-answer-feedback" :class="{'is-wrong': currentFeedback && !currentFeedback.correct}" role="status">{{ answerHint }}</p>
              <p v-else-if="previousCorrect && !hasCustomQuiz" class="vocab-answer-feedback vocab-previous-answer" role="status">
                <span aria-hidden="true">✓</span><span><b>{{ previousCorrect.term }}</b> 答对</span><strong>+{{ previousCorrect.points }} 分</strong>
              </p>
              <p v-if="allDone && !room.question.revealing" class="vocab-muted" role="status">等待其他玩家</p>
              <p v-else-if="room.question.revealing && !answerHint" class="vocab-muted" role="status">下一轮即将开始</p>
              <p v-else-if="!remaining && !answerHint" class="vocab-muted" role="status">时间到，等待同步</p>
              <button v-if="canAnswer && (room.mode !== 'pairs' || selectedWord)" type="button" class="text-link" @click="submitAnswer({skip: true})">{{ room.mode === 'pairs' ? '跳过此词' : '跳过' }}</button>
            </div>
            <div v-if="liveReview.length" class="vocab-feedback vocab-live-feedback" aria-live="polite">
              <div v-for="word in liveReview" :key="word.id">
                <strong>{{ word.term }}</strong>
                <p>{{ word.puzzle_translation || word.translation }}</p>
                <small v-if="word.hint">{{ word.hint }}</small>
              </div>
            </div>
          </template>

          <template v-else-if="room.state === 'playing' && arena">
            <h2>决胜阶段</h2>
            <p class="vocab-muted">答题已结束，用剩余词能完成对战。</p>
          </template>

          <template v-else-if="room.state === 'finished'">
            <h2 v-if="room.train">{{ room.train.cleared ? '抵达终点' : '本趟列车结束' }}</h2>
            <h2 v-else-if="room.treasure">{{ room.treasure.cleared ? '满载而归' : '探险结束' }}</h2>
            <h2 v-else>{{ arena ? battleOutcome : room.mode === 'boss' ? (room.team?.won ? '小队挑战成功' : '小队挑战结束') : room.mode === 'sprint' && sprintCleared ? '渡河成功' : '本局结束' }}</h2>
            <div class="vocab-result">
              <strong v-if="room.treasure">{{ room.treasure.gems }}/{{ room.treasure.goal }} <small>宝石</small></strong>
              <strong>{{ me?.score || 0 }} <small>得分</small></strong>
              <strong>{{ room.summary?.correct || 0 }}/{{ room.summary?.answered || 0 }} <small>正确</small></strong>
              <strong v-if="room.orbit">{{ room.orbit.best_streak }} <small>最高连击</small></strong>
              <strong v-if="room.team">{{ room.team.health }}/{{ room.team.max_hp }} <small>Boss剩余生命</small></strong>
            </div>
            <div class="vocab-actions">
              <button v-if="own" type="button" class="btn btn-primary" :disabled="busy" @click="control('rematch')">再来一局</button>
              <button v-if="room.review.length" type="button" class="btn" @click="practiceRoundMistakes">复习本局错词</button>
            </div>
            <details v-if="room.review.length" class="vocab-feedback" open>
              <summary>本局错词 · {{ room.review.length }}</summary>
              <div v-for="word in room.review" :key="word.id"><strong>{{ word.term }}</strong><p>{{ word.translation }}</p><small v-if="word.hint">{{ word.hint }}</small></div>
            </details>
          </template>
        </section>

        <aside v-if="(!hasScene && !playingSolo) || (sprintScene && room.players.length > 1)" class="vocab-panel vocab-scoreboard">
          <h3>{{ leaderboardTitle }} <small>{{ room.players.length }}/{{ room.capacity || 8 }}</small></h3>
          <ol>
            <li v-for="(player, index) in rankedPlayers" :key="player.id" :class="{self: player.id === user.id}">
              <span class="vocab-rank">{{ index + 1 }}</span>
              <div><strong>{{ player.name }} <small v-if="player.id === user.id">我</small></strong>
                <small>{{ player.id === room.owner_id ? '房主 · ' : '' }}{{ !player.online ? '离线' : room.state === 'waiting' ? (player.ready ? '已准备' : '未准备') : `${player.combo} 连击` }}</small></div>
              <strong v-if="room.state !== 'waiting'">{{ rankingValue(player) }}</strong>
              <button v-if="own && room.state === 'waiting' && player.id !== user.id" type="button" :disabled="busy" :aria-label="`移出${player.name}`" @click="control('kick', {user_id: player.id})">×</button>
            </li>
          </ol>
        </aside>
      </div>
    </section>

    <section v-else class="vocab-library">
      <section v-if="recallMode" class="vocab-recall vocab-panel" aria-label="主动回忆复习">
        <header class="vocab-recall-head">
          <h2>{{ recallFinished ? '本轮复习完成' : `第 ${recallIndex + 1} / ${recallQueue.length} 题` }}</h2>
          <button type="button" class="btn btn-sm" @click="stopRecall">返回词库</button>
        </header>
        <div class="vocab-recall-track" role="progressbar" :aria-valuenow="recallIndex" :aria-valuemax="recallQueue.length" aria-label="复习进度">
          <i :style="{width: `${recallPercent}%`}"></i>
        </div>

        <div v-if="!recallFinished && recallWord" class="vocab-recall-card">
          <div class="vocab-recall-meta"><span>{{ recallWord.category }}</span><span>{{ recallWord.part_of_speech }}</span></div>
          <h3>{{ recallWord.term }}</h3>
          <div v-if="revealed.has(recallWord.id)" class="vocab-recall-answer">
            <strong>{{ recallWord.translation }}</strong>
            <p v-if="recallWord.hint">{{ recallWord.hint }}</p>
            <blockquote v-if="recallWord.example">{{ recallWord.example }}<br />{{ recallWord.example_translation }}</blockquote>
          </div>
          <button v-if="!revealed.has(recallWord.id)" type="button" class="btn btn-primary vocab-recall-reveal" @click="flip(recallWord.id)">翻开释义 <kbd>空格</kbd></button>
          <div v-else class="vocab-recall-grade">
            <button type="button" class="btn vocab-recall-again" :disabled="recallBusy" @click="gradeRecall(false)">还不熟 <kbd>2</kbd></button>
            <button type="button" class="btn btn-primary" :disabled="recallBusy" @click="gradeRecall(true)">记住了 <kbd>1</kbd></button>
          </div>
          <p class="vocab-recall-score">本轮记住 {{ recallCorrect }} · 待复习 {{ recallWrong }}</p>
        </div>

        <div v-else class="vocab-recall-result">
          <p>已完成 {{ recallQueue.length }} 个词项</p>
          <div class="vocab-result">
            <strong>{{ recallCorrect }} <small>记住</small></strong>
            <strong>{{ recallWrong }} <small>需要复习</small></strong>
          </div>
          <div class="vocab-actions">
            <button v-if="recallMissed.length" type="button" class="btn btn-primary" @click="retryRecallMissed">再练错词 · {{ recallMissed.length }}</button>
            <button type="button" class="btn" @click="stopRecall">完成</button>
          </div>
        </div>
      </section>

      <template v-else>
      <div class="vocab-stats" aria-label="个人学习统计">
        <span>已练 <strong>{{ stats.studied || 0 }}</strong></span>
        <span>已掌握 <strong>{{ stats.mastered || 0 }}</strong></span>
        <span>正确率 <strong>{{ accuracy }}%</strong></span>
        <details v-if="catalog.source" class="vocab-source"><summary>词库来源</summary><p>{{ catalog.source }}</p></details>
      </div>
      <form class="vocab-library-filters" @submit.prevent="searchWords">
        <input v-model="wordQuery" class="input input-sm" aria-label="搜索英文、中文或提示" placeholder="搜索英文、中文或翻译提示" maxlength="100" />
        <button class="btn btn-sm" :disabled="wordsLoading">搜索</button>
        <select v-model="wordScope" class="select select-sm" aria-label="复习范围">
          <option value="all">全部词项</option><option value="weak">错词 · {{ stats.weak || 0 }}</option>
          <option value="due">到期复习 · {{ stats.due || 0 }}</option><option value="favorite">收藏 · {{ stats.favorites || 0 }}</option>
        </select>
        <select v-model="wordCategory" class="select select-sm" aria-label="词库分类">
          <option value="">所有分类</option>
          <option v-for="item in catalog.categories" :key="item.category" :value="item.category">{{ item.category }}</option>
        </select>
        <button type="button" class="btn btn-sm btn-primary" :disabled="wordsLoading || !words.length" @click="startRecall()">复习 {{ words.length }} 词</button>
      </form>
      <div class="vocab-word-grid">
        <article v-for="word in words" :key="word.id" class="vocab-panel vocab-word">
          <header>
            <span>{{ word.category }} · {{ word.part_of_speech }}</span>
            <button type="button" :aria-label="`${word.favorite ? '取消收藏' : '收藏'}${word.term}`" :aria-pressed="word.favorite" :disabled="favoriteBusy.has(word.id)" @click="favorite(word)">{{ word.favorite ? '★' : '☆' }}</button>
          </header>
          <h3>{{ word.term }}</h3>
          <button type="button" class="text-link" :aria-expanded="revealed.has(word.id)" @click="flip(word.id)">{{ revealed.has(word.id) ? '收起释义' : '显示释义' }}</button>
          <div v-if="revealed.has(word.id)" class="vocab-word-back">
            <strong>{{ word.translation }}</strong><p v-if="word.hint">{{ word.hint }}</p>
            <blockquote v-if="word.example">{{ word.example }}<br />{{ word.example_translation }}</blockquote>
          </div>
          <footer v-if="word.attempts">已练{{ word.attempts }}次 · 错{{ word.mistakes }}次 · 记忆{{ word.box }}/5</footer>
        </article>
      </div>
      <p v-if="wordsLoading" class="vocab-empty" role="status">正在加载词项…</p>
      <p v-else-if="!words.length && !pageError" class="vocab-empty">没有匹配的词项</p>
      <button v-if="wordsMore" type="button" class="btn btn-sm vocab-load-more" :disabled="wordsLoading" @click="loadWords(true)">加载更多</button>
      </template>
    </section>
  </main>
</template>

<style scoped src="./vocabulary.css"></style>
