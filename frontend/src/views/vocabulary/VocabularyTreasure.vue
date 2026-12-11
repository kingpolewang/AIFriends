<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  question: { type: Object, required: true },
  roundKey: { type: String, required: true },
  roundIndex: { type: Number, default: 0 },
  rounds: { type: Number, default: 0 },
  canAnswer: Boolean,
  feedback: { type: Object, default: null },
  correctChoiceId: { type: Number, default: null },
  progress: { type: Object, default: null },
})
const emit = defineEmits(['answer'])

const routeDetails = {
  supply: { label: '补给站', key: 'Q', icon: '✚' },
  trail: { label: '林间小道', key: 'W', icon: '◆' },
  deep: { label: '深处遗迹', key: 'E', icon: '♜' },
}
const landmarks = ['苔石入口', '沉雾森林', '碎石栈道', '沉没古殿', '藏宝室']
const routes = computed(() => (props.progress?.paths ?? [])
  .filter(path => Object.hasOwn(routeDetails, path.id))
  .map(path => ({ ...path, ...routeDetails[path.id] })))
const stage = computed(() => Math.min(landmarks.length - 1,
  Math.floor(props.roundIndex * landmarks.length / Math.max(1, props.rounds))))
const card = computed(() => props.question.cards?.[0])
const choices = computed(() => props.question.choices ?? [])
const currentAnswer = computed(() => props.feedback?.roundKey === props.roundKey ? props.feedback : null)
const move = computed(() => props.progress?.last_move)
const healthPercent = computed(() => Math.min(100, Math.max(0,
  (props.progress?.hp ?? 0) * 100 / (props.progress?.max_hp || 1))))
const selectedRoute = ref('trail')
const pendingRound = ref(null)
const enabled = computed(() => props.canAnswer && pendingRound.value === null)

function choosePath(path) {
  if (enabled.value) selectedRoute.value = path
}

async function answer(choice) {
  if (!enabled.value) return
  const round = props.roundKey
  pendingRound.value = round
  emit('answer', { choice_id: choice.id, path: selectedRoute.value })
  await nextTick()
  if (pendingRound.value === round && props.canAnswer) pendingRound.value = null
}

function onKey(event) {
  if (!enabled.value || event.defaultPrevented || event.repeat || event.isComposing ||
      event.ctrlKey || event.altKey || event.metaKey || event.shiftKey ||
      event.target?.closest?.('input, textarea, select, [contenteditable], dialog[open]')) return
  const route = routes.value.find(item => item.key === event.key.toUpperCase())
  if (route) {
    event.preventDefault()
    choosePath(route.id)
    return
  }
  const choice = choices.value[['1', '2', '3', '4'].indexOf(event.key)]
  if (choice) {
    event.preventDefault()
    void answer(choice)
  }
}

watch(() => props.roundKey, () => {
  selectedRoute.value = 'trail'
  pendingRound.value = null
})
watch(() => props.canAnswer, value => {
  if (value) pendingRound.value = null
})
const shownRoute = computed(() => currentAnswer.value?.path ||
  (move.value?.round_index === props.roundIndex ? move.value.path : selectedRoute.value))

const moveReceipt = computed(() => {
  if (!move.value) return ''
  const { correct, gems_delta: gems, hp_delta: hp, rescued } = move.value
  const parts = [rescued ? '已返回营地' : correct ? '找到宝藏' : '遭遇陷阱']
  if (gems) parts.push(`宝石 ${gems > 0 ? '+' : '−'}${Math.abs(gems)}`)
  if (!rescued && hp) parts.push(`生命 ${hp > 0 ? '+' : '−'}${Math.abs(hp)}`)
  return parts.join(' · ')
})

onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <section class="treasure" aria-label="迷雾寻宝">
    <header v-if="card" class="treasure-prompt">
      <span>{{ card.part_of_speech || '英译汉' }}</span>
      <h2>{{ card.term }}</h2>
    </header>
    <div class="treasure-map" :data-stage="stage">
      <header class="treasure-hud">
        <span class="treasure-zone" :key="stage">{{ landmarks[stage] }}</span>
        <dl v-if="progress" class="treasure-pack">
          <div class="treasure-health">
            <dt>生命</dt>
            <dd>{{ progress.hp }}<span>/{{ progress.max_hp }}</span></dd>
            <i aria-hidden="true"><b :style="{ width: `${healthPercent}%` }"></b></i>
          </div>
          <div class="treasure-gems" :class="{ 'treasure-goal': progress.cleared }">
            <dt>宝石</dt>
            <dd>{{ progress.gems }}<span>/{{ progress.goal }}</span></dd>
          </div>
        </dl>
      </header>

      <ol class="treasure-track" aria-label="地图进度">
        <li v-for="(landmark, index) in landmarks" :key="landmark"
          :class="{ 'treasure-visited': index <= stage }" :aria-current="index === stage ? 'step' : undefined"
          :title="landmark">
          <span aria-hidden="true">{{ index === landmarks.length - 1 ? '◆' : '•' }}</span>
          <span class="sr-only">{{ landmark }}</span>
        </li>
      </ol>

      <div v-if="routes.length" class="treasure-routes" role="group" aria-label="选择本题路线">
        <button v-for="route in routes" :key="route.id" type="button" class="treasure-route"
          :data-treasure-path="route.id" :aria-pressed="shownRoute === route.id" :aria-keyshortcuts="route.key"
          :disabled="!enabled" @click="choosePath(route.id)">
          <span class="treasure-route-title"><i aria-hidden="true">{{ route.icon }}</i>{{ route.label }}<kbd>{{ route.key }}</kbd></span>
          <span class="treasure-route-buffs">答对 <strong>+{{ route.reward }} 宝石</strong><strong v-if="route.heal">+{{ route.heal }} 生命</strong></span>
          <span class="treasure-route-risk">答错 −{{ route.damage }} 生命</span>
        </button>
      </div>
    </div>

    <div class="treasure-options" role="group" aria-label="选择中文释义">
      <button v-for="(choice, index) in choices" :key="roundKey + ':' + choice.id" type="button"
        :data-treasure-choice="choice.id" :aria-keyshortcuts="String(index + 1)" :disabled="!enabled"
        :class="{
          'treasure-right': choice.id === correctChoiceId || (currentAnswer?.correct && currentAnswer.choice_id === choice.id),
          'treasure-wrong': currentAnswer && !currentAnswer.correct && currentAnswer.choice_id === choice.id,
        }" @click="answer(choice)">
        <kbd aria-hidden="true">{{ index + 1 }}</kbd><span>{{ choice.text }}</span>
      </button>
    </div>

    <div class="treasure-status" role="status">
      <span v-if="pendingRound !== null && !currentAnswer && !question.revealing">正在结算…</span>
      <span v-else-if="moveReceipt" :key="move.round_index"
        :class="move.correct ? 'treasure-status-success' : 'treasure-status-failure'">{{ moveReceipt }}</span>
    </div>
  </section>
</template>

<style scoped>
.treasure { display: grid; gap: .58rem; min-inline-size: 0; container: treasure / inline-size; color: var(--ui-text); }
.treasure-map {
  --map-sand: #ffdf98;
  --map-fern: #a6e8bc;
  --map-pine: #263e37;
  position: relative;
  isolation: isolate;
  display: grid;
  gap: .55rem;
  overflow: hidden;
  padding: clamp(.55rem, 2cqi, 1.05rem);
  border: 1px solid #6d7863;
  border-radius: var(--ui-radius);
  color: #fbf7ed;
  background:
    radial-gradient(ellipse at 52% 5%, #a08341a1, transparent 65%),
    radial-gradient(ellipse at 10% 30%, #36705f94, transparent 60%),
    linear-gradient(145deg, #243c31, #172d2a 58%, #28392f);
}
.treasure-map::before,
.treasure-map::after {
  content: '';
  position: absolute;
  z-index: -1;
  pointer-events: none;
}
.treasure-map::before {
  inset: 0 -15%;
  background: repeating-radial-gradient(ellipse at 59% -32%, transparent 0 10px, #d5ddbc3b 11px 12px, transparent 13px 26px);
  mask-image: linear-gradient(#0009, #0005 69%, transparent);
}
.treasure-map::after {
  inset: 35% -35% -68%;
  transform: rotate(-8deg);
  border-radius: 48%;
  box-shadow: 0 -1.5rem 4rem #b8d6b173;
  background: linear-gradient(156deg, #4b6c5b90, #25383650);
}
.treasure-map[data-stage='4'] { border-color: #dabc73; box-shadow: inset 0 0 1.3rem #efc8743b; }
.treasure-hud { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .3rem .7rem; }
.treasure-zone { max-inline-size: 100%; color: #fff2cb; font-size: clamp(.88rem, 2.5cqi, 1.15rem); font-weight: 760; }
.treasure-pack { display: flex; flex-wrap: wrap; align-items: center; gap: .3rem; margin: 0; }
.treasure-pack > div {
  display: flex; gap: .2rem; align-items: center; padding: .2rem .38rem; border: 1px solid #778879;
  border-radius: .4rem; background: #162b24; font-size: .73rem;
}
.treasure-pack dd { margin: 0; font-weight: 750; font-variant-numeric: tabular-nums; }
.treasure-pack dd span { font-weight: 500; color: #d1dfd5; }
.treasure-pack .treasure-gems { color: var(--map-sand); }
.treasure-pack .treasure-goal { border-color: var(--map-sand); box-shadow: inset 0 0 .55rem #ebcf601f; }
.treasure-health i { background: #617267; border-radius: 999px; width: clamp(.85rem, 3cqi, 1.9rem); height: .25rem; }
.treasure-health b { display: block; border-radius: inherit; height: 100%; background: var(--map-fern); transition: width .24s ease-out; }
.treasure-track {
  display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); align-items: center; justify-items: center;
  position: relative; margin: 0; padding: .12rem 0; list-style: none;
}
.treasure-track::before { position: absolute; inset: 50% 10% auto; border-top: 2px dashed #e6d9ae8c; content: ''; }
.treasure-track li {
  position: relative; display: grid; place-items: center; width: 1.08rem; height: 1.08rem;
  border: 1px solid #aaa78f; border-radius: 50%; background: #263d33; color: #bbc9bd; font-size: .73rem;
}
.treasure-track li.treasure-visited { color: var(--map-sand); border-color: #e2c786; }
.treasure-track li[aria-current='step'] { background: var(--map-sand); color: #342a18; box-shadow: 0 0 0 3px #f7dc9954; }
.treasure-routes { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: clamp(.22rem, 1.1cqi, .6rem); }
.treasure-route {
  display: flex;
  flex-direction: column;
  align-items: start;
  justify-content: start;
  gap: .12rem;
  min-inline-size: 0;
  padding: clamp(.23rem, 1.25cqi, .7rem);
  border: 1px solid #738873;
  border-radius: .5rem;
  text-align: start;
  background: #1d352c;
  color: #fbf7ed;
  overflow-wrap: anywhere;
}
.treasure-route[data-treasure-path='deep'] { border-color: #ac877a; background: #392e2c; }
.treasure-route[aria-pressed='true'] {
  border-color: var(--map-sand); box-shadow: inset 0 0 0 1px var(--map-sand); background: #394437;
}
.treasure-route:not(:disabled):hover { border-color: var(--map-sand); }
.treasure-route-title {
  display: flex; align-items: center; flex-wrap: wrap; gap: .1rem .28rem;
  font-size: clamp(.7rem, 2.2cqi, 1rem); font-weight: 760; line-height: 1.28;
}
.treasure-route-title i { font-style: normal; color: var(--map-sand); }
.treasure kbd {
  display: inline-grid; place-items: center; min-inline-size: 1.05rem; min-block-size: 1.05rem;
  padding-inline: .13rem; border: 1px solid currentColor; border-radius: .22rem; font: inherit; font-size: .62rem;
}
.treasure-route-title kbd { color: #e5d9b7; }
.treasure-route-buffs, .treasure-route-risk { font-size: clamp(.63rem, 1.75cqi, .78rem); line-height: 1.5; }
.treasure-route-buffs { display: flex; flex-wrap: wrap; column-gap: .27rem; color: #dae6d8; }
.treasure-route-buffs strong { color: var(--map-fern); font-weight: 600; white-space: nowrap; }
.treasure-route-risk { color: #ffd8ca; }
.treasure-prompt { min-inline-size: 0; }
.treasure-prompt > span { color: var(--ui-muted); font-size: .73rem; }
.treasure-prompt h2 {
  margin: .05rem 0 0; color: var(--ui-text); font-size: clamp(1.25rem, 4.6cqi, 2.5rem);
  line-height: 1.15; font-weight: 760; overflow-wrap: anywhere;
}
.treasure-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .36rem; }
.treasure-options button {
  display: flex; align-items: baseline; gap: .36rem; min-inline-size: 0; min-block-size: 2.75rem;
  padding: .36rem .5rem; border: 1px solid var(--ui-border); border-radius: .48rem;
  background: var(--ui-control); color: var(--ui-text); font-size: clamp(.75rem, 2.4cqi, .96rem);
  line-height: 1.42; text-align: left; overflow-wrap: anywhere;
}
.treasure-options kbd { flex: none; color: var(--ui-muted); }
.treasure-options button:not(:disabled):hover { border-color: var(--ui-primary); }
.treasure-options button.treasure-right { border-color: #38835c; box-shadow: inset 0 0 0 1px #38835c; }
.treasure-options button.treasure-wrong { border-color: #c85a54; box-shadow: inset 0 0 0 1px #c85a54; }
.treasure-route:focus-visible { outline: 2px solid var(--map-sand); outline-offset: 1px; }
.treasure-status {
  min-block-size: 1.15rem; max-inline-size: 100%; color: var(--ui-muted);
  font-size: .76rem; line-height: 1.5; overflow-wrap: anywhere;
}
.treasure-status > span { display: inline-block; animation: treasure-receipt 280ms ease-out both; }
.treasure-status-success, .treasure-status-failure { color: var(--ui-text); font-weight: 650; }
@keyframes treasure-receipt { from { opacity: .2; transform: translateY(.22rem); } to { opacity: 1; transform: none; } }
@container treasure (max-width: 390px) {
  .treasure-route-title i { display: none; }
  .treasure-route-title { align-items: baseline; }
}
@container treasure (max-width: 260px) {
  .treasure-map { padding-inline: .35rem; }
  .treasure-route-title kbd { display: none; }
  .treasure-options { grid-template-columns: 1fr; }
}
@media (prefers-reduced-motion: reduce) {
  .treasure-health b { transition: none; }
  .treasure-status > span { animation: none; }
}
</style>
