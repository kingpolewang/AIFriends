<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  question: { type: Object, default: null },
  roundKey: { type: String, required: true },
  canAnswer: Boolean,
  feedback: { type: Object, default: null },
  correctChoiceId: { type: Number, default: null },
  progress: { type: Object, default: null },
  finished: Boolean,
})
const emit = defineEmits(['answer', 'hint'])

const scene = ref(null)
const selectedChoice = ref(null)
const pendingRound = ref(null)
const card = computed(() => props.question?.cards?.[0])
const choices = computed(() => props.question?.choices ?? [])
const distance = computed(() => props.progress?.distance ?? 0)
const goal = computed(() => Math.max(1, props.progress?.goal ?? 1))
const progressValue = computed(() => Math.min(distance.value, goal.value))
const travel = computed(() => `${100 * progressValue.value / goal.value}%`)
const streak = computed(() => props.progress?.streak ?? 0)
const expressCharge = computed(() => streak.value ? (streak.value - 1) % 3 + 1 : 0)
const signals = computed(() => props.progress?.signals ?? 0)
const closedChoice = computed(() => props.progress?.eliminated_choice_id ?? null)
const availableChoices = computed(() => choices.value.filter(choice => choice.id !== closedChoice.value))
const currentAnswer = computed(() => props.feedback?.roundKey === props.roundKey ? props.feedback : null)
const move = computed(() => props.progress?.last_move)
const enabled = computed(() => !!card.value && props.canAnswer && !props.finished && pendingRound.value === null)
const canSignal = computed(() => enabled.value && signals.value > 0 && closedChoice.value === null)
const outcomeLabels = { closed: '已关闭', right: '正确站台', wrong: '已选' }
const receipt = computed(() => {
  if (props.finished && props.progress?.cleared) return '列车到站'
  if (!move.value) return ''
  if (move.value.express) return `连对加速 · 前进 ${move.value.distance_delta} 格`
  if (move.value.correct) return `送达货箱 · 前进 ${move.value.distance_delta} 格`
  return currentAnswer.value?.choice_id === null ? '本题未送达 · 列车等候' : '未送达 · 列车暂留'
})

async function request(action, ...args) {
  // Lock synchronously so keyboard and pointer cannot submit together before the parent rerenders.
  if (!enabled.value) return
  const round = props.roundKey
  pendingRound.value = round
  emit(action, ...args)
  await nextTick()
  if (pendingRound.value === round && props.canAnswer) pendingRound.value = null
}

function deliver(id) {
  if (availableChoices.value.some(choice => choice.id === id)) void request('answer', id)
}

function signal() {
  if (canSignal.value) void request('hint')
}

function outcome(id) {
  if (id === closedChoice.value) return 'closed'
  if (id === props.correctChoiceId || (currentAnswer.value?.choice_id === id && currentAnswer.value.correct)) return 'right'
  return currentAnswer.value?.choice_id === id ? 'wrong' : null
}

function switchPlatform(step, focusedPlatform) {
  const platforms = availableChoices.value
  if (!platforms.length) return
  const currentIndex = platforms.findIndex(choice => choice.id === selectedChoice.value)
  const nextIndex = currentIndex === -1
    ? (step < 0 ? platforms.length - 1 : 0)
    : (currentIndex + step + platforms.length) % platforms.length
  const nextChoice = platforms[nextIndex].id
  selectedChoice.value = nextChoice
  if (focusedPlatform) scene.value?.querySelector?.(`[data-train-choice="${nextChoice}"]`)?.focus()
}

function onKey(event) {
  if (!enabled.value || event.repeat || event.defaultPrevented || event.isComposing ||
      event.ctrlKey || event.altKey || event.metaKey || event.shiftKey ||
      event.target?.closest?.('input, textarea, select, [contenteditable], dialog[open], [role="dialog"]')) return

  const key = event.key ?? ''
  const choice = choices.value[['1', '2', '3', '4'].indexOf(key)]
  if (choice) {
    event.preventDefault()
    deliver(choice.id)
    return
  }
  if (key.toLowerCase() === 'h' && canSignal.value) {
    event.preventDefault()
    signal()
    return
  }
  const control = event.target?.closest?.('button, a, summary, [role="button"]')
  const focusedPlatform = control?.matches?.('[data-train-choice]')
  if (key.startsWith('Arrow') && (!control || focusedPlatform)) {
    event.preventDefault()
    switchPlatform(key === 'ArrowLeft' || key === 'ArrowUp' ? -1 : 1, focusedPlatform)
  } else if ((key === 'Enter' || key === ' ' || event.code === 'Space') && !control && selectedChoice.value !== null) {
    event.preventDefault()
    deliver(selectedChoice.value)
  }
}

watch(() => props.roundKey, () => {
  selectedChoice.value = null
  pendingRound.value = null
})
watch(() => props.canAnswer, value => { if (value) pendingRound.value = null })
watch(closedChoice, value => { if (value === selectedChoice.value) selectedChoice.value = null })
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <section ref="scene" class="train-game" aria-label="词义列车">
    <div class="train-landscape" :class="{ 'train-arrived': progress?.cleared }" :style="{ '--travel': travel }">
      <div class="train-hills" aria-hidden="true"></div>
      <div class="train-hud">
        <div class="train-distance" role="progressbar" aria-label="列车行程" :aria-valuenow="progressValue"
          :aria-valuemax="goal" :aria-valuetext="`已行驶 ${distance} 格，目标 ${goal} 格`" :data-train-distance="distance">
          <span>行程</span> <strong>{{ distance }}</strong><span>/{{ goal }} 格</span>
        </div>
        <div class="train-streak" role="group" :aria-label="`连续答对 ${streak} 题，每连对三题加速`">
          <span>{{ streak ? `${streak} 连对` : '连对加速' }}</span>
          <i v-for="charge in 3" :key="charge" :class="{ 'train-lit': charge <= expressCharge }" aria-hidden="true"></i>
        </div>
      </div>

      <div class="train-rails" aria-hidden="true">
        <div class="train-departure"></div>
        <span class="train-stop" :class="{ 'train-stop-reached': progress?.cleared }"></span>
        <div class="train-position">
          <div class="train-vehicle">
            <span class="train-carrier"><i></i></span>
            <span class="train-engine"><i></i></span>
            <span class="train-wheel train-wheel-back"></span><span class="train-wheel train-wheel-middle"></span><span class="train-wheel train-wheel-front"></span>
          </div>
          <div v-if="move?.correct" :key="move.round_index" class="train-trail" :class="{ 'train-express': move.express }">
            <i></i><i></i><i></i>
          </div>
        </div>
      </div>
      <p class="train-receipt" data-train-receipt role="status">
        <span v-if="receipt" :key="move?.round_index" :class="{ 'train-bonus': move?.express || (finished && progress?.cleared) }">{{ receipt }}</span>
      </p>
    </div>

    <template v-if="card && !finished">
      <div class="train-cargo-bar">
        <header class="train-cargo">
          <span>{{ card.part_of_speech || '英语货箱' }}</span>
          <h2 :class="{ 'train-long-term': card.term.length > 65 }">{{ card.term }}</h2>
        </header>
        <button type="button" class="train-signal" :disabled="!canSignal" data-train-hint aria-keyshortcuts="H"
          title="关闭一个错误站台。每答对三题补充一次。" @click="signal">
          <span class="train-signal-icon" aria-hidden="true"></span>
          <span>{{ closedChoice === null ? '道岔提示' : '提示已用' }}</span>
          <strong>{{ signals }}</strong><kbd aria-hidden="true">H</kbd>
        </button>
      </div>

      <div class="train-platforms" role="group" aria-label="选择中文站台">
        <button v-for="(choice, index) in choices" :key="roundKey + ':' + choice.id" type="button"
          :data-train-choice="choice.id" :disabled="!enabled || choice.id === closedChoice"
          :aria-keyshortcuts="String(index + 1)" :aria-pressed="selectedChoice === choice.id"
          :class="outcome(choice.id) ? `train-${outcome(choice.id)}` : null"
          @focus="selectedChoice = choice.id" @click="deliver(choice.id)">
          <kbd aria-hidden="true">{{ index + 1 }}</kbd>
          <span><span>{{ choice.text }}</span><small v-if="outcome(choice.id)">{{ outcomeLabels[outcome(choice.id)] }}</small></span>
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.train-game { display: grid; gap: .52rem; min-width: 0; container: train-game / inline-size; color: var(--ui-text); }
.train-landscape {
  --train-gold: #ffdc91;
  --train-size: clamp(3rem, 8cqi, 5.8rem);
  --runway-inset: calc(var(--train-size) / 2 + .72rem);
  position: relative;
  isolation: isolate;
  min-height: clamp(7.65rem, 21cqi, 10.4rem);
  overflow: hidden;
  border: 1px solid #708a83;
  border-radius: var(--ui-radius);
  background:
    radial-gradient(circle at 80% 31%, #ffe2a4 0 8px, #fbcb863f 9px 32px, transparent 58px),
    linear-gradient(#365d71 0%, #779591 41%, #b5a889 61%, #536f61 65%, #213d42 100%);
  color: #fff7e8;
}
.train-landscape.train-arrived { border-color: #c9a970; box-shadow: 0 0 0 1px #c9a97045; }
.train-hills, .train-hills::before, .train-hills::after { position: absolute; z-index: -1; pointer-events: none; }
.train-hills { inset: 0; }
.train-hills::before, .train-hills::after { content: ''; inset: 23% 0 20%; }
.train-hills::before {
  background: #406b72;
  clip-path: polygon(0 69%, 11% 45%, 22% 56%, 37% 7%, 45% 28%, 60% 77%, 77% 35%, 94% 74%, 100% 53%, 100% 100%, 0 100%);
}
.train-hills::after {
  inset-block-start: 36%; background: #315653;
  clip-path: polygon(0 48%, 16% 71%, 30% 45%, 46% 62%, 58% 36%, 75% 84%, 90% 55%, 100% 31%, 100% 100%, 0 100%);
}
.train-hud { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .28rem .6rem; padding: .5rem .65rem; }
.train-distance, .train-streak {
  display: flex; gap: .28rem; align-items: center; padding: .2rem .45rem; border-radius: .4rem;
  border: 1px solid #c3d8ca80; background: #1c353e; color: #e7f0ed;
  font-size: .72rem; line-height: 1.45; font-variant-numeric: tabular-nums;
}
.train-distance strong, .train-bonus { color: var(--train-gold); }
.train-streak i { width: .32rem; height: .32rem; border: 1px solid #b5c8c0; border-radius: 50%; }
.train-streak .train-lit { border-color: var(--train-gold); background: var(--train-gold); box-shadow: 0 0 .4rem #ffe19c80; }
.train-rails { position: absolute; inset: auto var(--runway-inset) 1.65rem; height: .58rem; }
.train-rails::before {
  position: absolute; inset: 0 calc(var(--runway-inset) * -1); content: '';
  border-block: 2px solid #adbfbc; box-shadow: 0 .22rem #1c3338; background: repeating-linear-gradient(90deg, #455a55 0 5px, #253e42 5px 13px);
}
.train-departure { position: absolute; inset: 1px auto 1px 0; width: var(--travel); background: var(--train-gold); box-shadow: 0 0 .6rem #ffcd8660; transition: width .7s ease; }
.train-position {
  position: absolute; bottom: .45rem; left: var(--travel); width: var(--train-size); height: calc(var(--train-size) * .46);
  translate: -50% 0; transition: left .7s cubic-bezier(.25, .72, .35, 1);
}
.train-vehicle { position: absolute; inset: 0; }
.train-carrier, .train-engine { position: absolute; bottom: 15%; height: 60%; border-bottom: 2px solid #ffda91; box-shadow: 0 .14rem #13323a; }
.train-carrier { left: 0; width: 49%; border-radius: .22rem .22rem .1rem .1rem; background: #52858a; }
.train-carrier i {
  position: absolute; inset: 13% 12% 19%; border: 1px solid #a4c1b9; border-radius: .14rem;
  background: repeating-linear-gradient(90deg, #dcc48f 0 14%, #806e4e 14% 20%);
}
.train-engine { right: 0; width: 48%; height: 77%; border-radius: .38rem 65% .12rem .12rem; background: #d56d44; }
.train-engine i { position: absolute; inset: 14% 27% 41% 17%; border-radius: .18rem .42rem .11rem .11rem; background: #d6f2eb; box-shadow: 0 0 0 1px #334c4c; }
.train-engine::after { position: absolute; inset: 57% 4% auto auto; width: .29rem; height: .22rem; border-radius: .2rem; content: ''; background: #fff0c2; box-shadow: .2rem 0 .52rem #ffe0aa; }
.train-wheel {
  position: absolute; bottom: 0; width: 13%; aspect-ratio: 1; border: 1px solid #a3bfb7; border-radius: 50%;
  background: radial-gradient(circle, #afbbb8 0 19%, #243e43 22% 67%);
}
.train-wheel-back { left: 7%; }
.train-wheel-middle { left: 32%; }
.train-wheel-front { right: 14%; }
.train-stop { position: absolute; right: 0; bottom: 40%; height: 1.8rem; width: .17rem; translate: 50% 0; border-radius: .18rem; background: #c6d4b9; }
.train-stop::before {
  position: absolute; inset: 0 auto auto 100%; width: .72rem; height: .55rem; content: '';
  background: repeating-conic-gradient(#ffe3a6 0% 25%, #394e50 0% 50%) 50% / .42rem .42rem;
}
.train-stop-reached { box-shadow: 0 0 .68rem var(--train-gold); }
.train-trail { position: absolute; inset: 32% 83% auto auto; display: grid; gap: .18rem; width: 66%; pointer-events: none; animation: train-speed .65s ease-out both; }
.train-trail i { height: 1px; border-radius: 1rem; background: #d8e7d6; }
.train-trail i:nth-child(2) { width: 66%; }
.train-trail i:nth-child(3) { width: 42%; }
.train-trail.train-express { width: 112%; }
.train-express i { height: 2px; background: var(--train-gold); box-shadow: 0 0 .4rem var(--train-gold); }
@keyframes train-speed { from { opacity: .95; translate: .2rem 0; } to { opacity: 0; translate: -.8rem 0; } }
.train-receipt { position: absolute; right: .5rem; bottom: .18rem; left: .5rem; text-align: center; min-height: 1.1rem; margin: 0; color: #fff7e8; font-size: .72rem; font-weight: 650; }
.train-receipt span { display: inline-block; animation: train-receipt .28s ease both; }
@keyframes train-receipt { from { opacity: .25; translate: 0 .2rem; } to { opacity: 1; translate: 0 0; } }
.train-cargo-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .35rem .7rem; }
.train-cargo { flex: 1 1 9rem; min-width: 0; }
.train-cargo > span { display: block; color: var(--ui-muted); font-size: .72rem; }
.train-cargo h2 { margin: .06rem 0 0; color: var(--ui-text); font-size: clamp(1.15rem, 4.3cqi, 2.1rem); line-height: 1.18; font-weight: 760; overflow-wrap: anywhere; }
.train-cargo .train-long-term { font-size: clamp(.96rem, 3.5cqi, 1.5rem); }
.train-signal, .train-platforms button {
  min-height: 2.65rem; border: 1px solid var(--ui-border); border-radius: .5rem; background: var(--ui-control);
  color: var(--ui-text); text-align: start; touch-action: manipulation;
}
.train-signal {
  display: inline-flex; flex: 0 0 auto; gap: .35rem; align-items: center; padding: .28rem .48rem;
  font-size: .76rem; line-height: 1.25;
}
.train-signal:not(:disabled) { border-color: var(--ui-primary); background: color-mix(in srgb, var(--ui-primary) 13%, var(--ui-control)); }
.train-signal:disabled { color: var(--ui-muted); }
.train-signal strong { color: var(--ui-text); font-variant-numeric: tabular-nums; }
.train-signal-icon { display: block; width: .42rem; height: .85rem; border: 1px solid currentColor; border-radius: .28rem; background: radial-gradient(circle, #6da77f 0 22%, transparent 25%) center top / 100% 50%; }
.train-platforms { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .32rem; }
.train-platforms button {
  display: flex; gap: .35rem; align-items: baseline; min-width: 0; padding: .38rem .5rem;
  font-size: clamp(.75rem, 2.5cqi, .96rem); line-height: 1.4; overflow-wrap: anywhere;
}
.train-game kbd { display: inline-grid; place-items: center; flex: none; min-width: 1.05rem; min-height: 1.05rem; border: 1px solid var(--ui-border); border-radius: .22rem; padding-inline: .14rem; color: var(--ui-muted); font: inherit; font-size: .62rem; }
.train-platforms button:not(:disabled):is(:hover, [aria-pressed='true']) { border-color: var(--ui-primary); background: color-mix(in srgb, var(--ui-primary) 13%, var(--ui-control)); }
.train-platforms button.train-closed { color: var(--ui-muted); border-style: dashed; }
.train-platforms button.train-closed > span > span { text-decoration: line-through; }
.train-platforms button small { display: inline-block; margin-inline-start: .28rem; padding-inline: .25rem; border: 1px solid currentColor; border-radius: .2rem; font-size: .65rem; }
.train-platforms .train-right { border-color: #4c9b66; box-shadow: inset 0 0 0 1px #4c9b66; }
.train-platforms .train-wrong { border-color: #c36058; box-shadow: inset 0 0 0 1px #c36058; }
.train-game button:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: 2px; }
@container train-game (max-width: 270px) {
  .train-platforms { grid-template-columns: 1fr; }
  .train-cargo { flex-basis: 100%; }
}
@media (prefers-reduced-motion: reduce) {
  .train-position, .train-departure { transition: none; }
  .train-receipt span { animation: none; }
  .train-trail { display: none; animation: none; }
}
</style>
