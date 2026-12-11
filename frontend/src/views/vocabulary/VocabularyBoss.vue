<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from 'vue'

const props = defineProps({
  team: { type: Object, required: true },
  players: { type: Array, default: () => [] },
  round: { type: Number, default: 1 },
  userId: { type: Number, default: 0 },
  answer: { type: Object, default: null },
  meAnswered: Boolean,
  finished: Boolean,
})

const artId = useId()
const armorId = `${artId}-armor`
const coreId = `${artId}-core`
const maxHealth = computed(() => Math.max(1, Number(props.team.max_hp) || 100))
const health = computed(() => Math.min(maxHealth.value, Math.max(0, props.team.health ?? maxHealth.value)))
const healthRatio = computed(() => health.value / maxHealth.value)
const phase = computed(() => {
  if (props.team.won) return 'clear'
  if (health.value === 0) return 'exhausted'
  return healthRatio.value > 2 / 3 ? 'shield' : healthRatio.value > 1 / 3 ? 'armor' : 'core'
})
const phaseLabel = computed(() => {
  if (props.finished && !props.team.won) return '挑战结束'
  return { shield: '护盾完整', armor: '护盾破裂', core: '核心暴露', exhausted: '等待队友达标', clear: '核心击破' }[phase.value]
})
const target = computed(() => Math.max(1, Number(props.team.member_target) || 1))
const party = computed(() => props.players.map(player => {
  const hits = Number(props.team.member_hits?.[player.id]) || 0
  return { ...player, hits, reachedTarget: hits >= target.value }
}))
const readyCount = computed(() => party.value.filter(player => player.reachedTarget).length)
const personalRemaining = computed(() => Math.max(0, target.value - (Number(props.team.member_hits?.[props.userId]) || 0)))
const nextObjective = computed(() => {
  if (props.team.won) return '小队已达标'
  if (props.finished) return ''
  if (personalRemaining.value) return `你还需命中 ${personalRemaining.value} 次`
  if (health.value === 0) return `等待 ${party.value.length - readyCount.value} 名队友达标`
  return '你已达标 · 继续削减 Boss 生命'
})
const turnLabel = computed(() => {
  if (props.finished) return ''
  if (!props.meAnswered) return '轮到你作答'
  return props.answer?.correct ? '已命中，等队友作答' : '已作答，等待下一题'
})
const effect = ref(null)
const latestEvent = computed(() => props.team.last_event || effect.value)
const eventLabel = computed(() => {
  const event = latestEvent.value
  if (!event) return '等待首击'
  const actor = event.player_id === props.userId ? '你' : (party.value.find(player => player.id === event.player_id)?.name || '')
  if (event.kind === 'combo') return event.delta < 0 ? `全员连击 · −${hpText(-event.delta)} HP` : '全员连击'
  if (event.kind === 'heal') return event.delta > 0 ? `${actor}失误 · Boss +${hpText(event.delta)} HP` : `${actor}失误 · Boss 生命已满`
  return event.delta < 0 ? `${actor}命中 · −${hpText(-event.delta)} HP` : `${actor}命中核心`
})

function hpText(value) {
  const rounded = Math.round(value * 10) / 10
  return Number.isFinite(rounded) ? String(rounded) : '0'
}

let hideEffect
let effectSequence = 0

function playEffect(kind, delta) {
  effect.value = { id: ++effectSequence, kind, delta }
  clearTimeout(hideEffect)
  hideEffect = setTimeout(() => { effect.value = null }, 1500)
}

watch(() => [props.team.last_event?.id, props.team.hits, props.team.misses, health.value], (next, previous) => {
  const [eventId, hits, misses, currentHp] = next
  const [previousId, previousHits, previousMisses, previousHp] = previous
  if (eventId === previousId && hits === previousHits && misses === previousMisses) return
  if (eventId != null && eventId !== previousId) {
    const event = props.team.last_event
    if (['hit', 'heal', 'combo'].includes(event.kind)) playEffect(event.kind, Number(event.delta) || 0)
    return
  }
  // Older room responses can still show the actual net HP change.
  if (props.team.last_event == null) {
    const delta = currentHp - previousHp
    const heal = delta > 0 || (delta === 0 && misses > previousMisses && hits === previousHits)
    playEffect(heal ? 'heal' : 'hit', delta)
  }
})
onBeforeUnmount(() => clearTimeout(hideEffect))
</script>

<template>
  <section class="boss-scene" :class="`phase-${phase}`" aria-label="遗忘核心协作战场">
    <header class="boss-header">
      <div>
        <h3>遗忘核心</h3>
        <p v-if="!finished">第 {{ round }} 题 <span aria-hidden="true">·</span> {{ turnLabel }}</p>
      </div>
      <span class="boss-phase">{{ phaseLabel }}</span>
    </header>

    <section class="boss-health" aria-label="Boss 生命">
      <div class="boss-health-label">
        <span>Boss 生命</span>
        <strong>{{ hpText(health) }} / {{ hpText(maxHealth) }} HP</strong>
      </div>
      <div class="boss-health-track" role="progressbar" aria-label="Boss 剩余生命"
        :aria-valuemin="0" :aria-valuemax="maxHealth" :aria-valuenow="health">
        <div class="boss-health-fill" :style="{ width: `${healthRatio * 100}%` }"></div>
        <span aria-hidden="true"></span>
      </div>
    </section>

    <div class="boss-field">
      <div class="boss-ground" aria-hidden="true"></div>
      <div class="boss-monster" aria-hidden="true">
        <svg viewBox="0 0 250 190" focusable="false">
          <defs>
            <linearGradient :id="armorId" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stop-color="#b9bbff" />
              <stop offset=".46" stop-color="#6459c8" />
              <stop offset="1" stop-color="#27254c" />
            </linearGradient>
            <radialGradient :id="coreId">
              <stop stop-color="#fffdde" />
              <stop offset=".52" stop-color="var(--boss-energy)" />
              <stop offset="1" stop-color="#a24b82" />
            </radialGradient>
          </defs>
          <g class="boss-shield">
            <path d="M 69 29 A 77 77 0 0 1 182 29 M 198 50 A 82 82 0 0 1 197 124 M 177 148 A 76 76 0 0 1 73 148 M 51 123 A 82 82 0 0 1 51 52" />
            <path d="M 31 85 H 44 M 206 85 H 219 M 125 10 V 23 M 125 153 V 166" />
          </g>
          <g class="boss-fragments">
            <path d="m35 76 16-16 1 30-10 13Zm176 0-16-16-1 30 10 13Z" />
            <path d="m63 140 15 2-7 15-13-3Zm125 0-15 2 7 15 13-3Z" />
          </g>
          <ellipse cx="125" cy="173" rx="63" ry="8" fill="#0d1129" fill-opacity=".75" />
          <g class="boss-armor" :fill="`url(#${armorId})`">
            <path d="m75 60-9-34 33 18m76 16 9-34-33 18" />
            <path d="m68 75 17-26 40-14 40 14 17 26-5 43-22 27-30 13-30-13-22-27Z" />
            <path class="boss-inlay" d="M83 92 105 55 125 47 145 55 167 92 151 123 125 145 99 123Z" />
          </g>
          <g class="boss-eye">
            <path d="m91 77 21 8-20 6-8-10Zm68 0-21 8 20 6 8-10Z" />
          </g>
          <g class="boss-core">
            <path class="boss-core-frame" d="m125 88 22 23-22 26-22-26Z" />
            <path :fill="`url(#${coreId})`" d="m125 95 15 16-15 18-15-18Z" />
            <path d="m125 96 3 12 12 3-12 3-3 14-3-14-12-3 12-3Z" fill="#fffbe8" />
          </g>
        </svg>
      </div>
      <div v-if="effect" :key="effect.id" class="boss-impact" :class="`impact-${effect.kind}`" aria-hidden="true">
        <i></i><b></b>
      </div>
      <span v-if="team.won" class="boss-clear-mark" aria-hidden="true">✓</span>
    </div>

    <div class="boss-summary">
      <p class="boss-event" role="status" :class="latestEvent && `is-${latestEvent.kind}`">{{ eventLabel }}</p>
      <p class="boss-counts">
        <span>命中 <strong>{{ team.hits || 0 }}</strong></span>
        <span>失误 <strong>{{ team.misses || 0 }}</strong></span>
        <span v-if="team.combo_bonus">全员连击 <strong>{{ team.combos || 0 }}</strong></span>
      </p>
    </div>

    <div class="boss-party">
      <div class="boss-party-title">
        <strong>小队贡献 <span>{{ readyCount }}/{{ party.length }} 人达标</span></strong>
        <small>{{ nextObjective || `每人目标 ${target} 题` }}</small>
      </div>
      <ul>
        <li v-for="player in party" :key="player.id" :class="{ 'is-self': player.id === userId }">
          <span class="boss-member-name" :title="player.name">{{ player.name }}</span>
          <small v-if="player.id === userId">我</small>
          <small v-if="player.online === false">离线</small>
          <span class="boss-member-progress" :class="{ 'is-ready': player.reachedTarget }"
            :aria-label="`${player.name}答对 ${player.hits} 题，目标 ${target} 题`">
            {{ player.reachedTarget ? '✓ ' : '' }}{{ player.hits }}/{{ target }}
          </span>
          <span class="boss-member-meter" aria-hidden="true"><i :style="{ width: `${Math.min(1, player.hits / target) * 100}%` }"></i></span>
        </li>
      </ul>
    </div>

  </section>
</template>

<style scoped>
.boss-scene {
  --boss-energy: #87ebfd;
  --boss-ready: #42ba93;
  container: boss-scene / inline-size;
  display: flex;
  flex-direction: column;
  gap: .55rem;
  min-width: 0;
  color: var(--ui-text);
}
.boss-scene.phase-armor { --boss-energy: #c0a6ff; }
.boss-scene.phase-core { --boss-energy: #ff9da6; }
.boss-scene.phase-exhausted, .boss-scene.phase-clear { --boss-energy: #f6d68e; }
.boss-header, .boss-health-label, .boss-party-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: .6rem;
}
.boss-header > div { min-width: 0; overflow-wrap: anywhere; }
.boss-header h3 { font-size: clamp(1.05rem, 2.8cqi, 1.45rem); font-weight: 750; }
.boss-header p { margin: .15rem 0 0; font-size: .72rem; color: var(--ui-muted); }
.boss-phase {
  flex: none;
  padding: .2rem .5rem;
  border: 1px solid var(--ui-border);
  border-radius: 999px;
  color: var(--ui-text);
  background: var(--ui-control);
  font-size: .69rem;
}
.boss-field {
  position: relative;
  isolation: isolate;
  height: clamp(255px, 62vw, 500px);
  height: clamp(212px, 65cqi, 500px);
  overflow: hidden;
  border: 1px solid #8e9cbd71;
  border-radius: clamp(.6rem, 1.5cqi, 1rem);
  background:
    radial-gradient(ellipse at 50% 45%, color-mix(in srgb, var(--boss-energy) 26%, #171d37), transparent 64%),
    repeating-linear-gradient(90deg, transparent 0 47px, #c5c9ff16 48px 49px, transparent 50px 95px),
    linear-gradient(165deg, #242848 0%, #121829 65%, #171a31 100%);
  box-shadow: inset 0 0 40px #080b18a0;
}
.boss-field::before {
  position: absolute;
  inset: -5% 12% 16%;
  background: conic-gradient(from 166deg at 50% 0%, transparent, #dbdcff24 13deg, transparent 28deg);
  content: "";
  pointer-events: none;
}
.boss-ground {
  position: absolute;
  inset: 30% -20% -35%;
  border: 1px solid #cacaf92b;
  border-radius: 50%;
  background:
    repeating-radial-gradient(ellipse at center, #bed4ff1e 0 1px, transparent 1px 20px),
    repeating-conic-gradient(from 5deg, #d5e5ff19 0 1deg, transparent 1deg 15deg);
  transform: perspective(360px) rotateX(48deg);
}
.boss-monster { position: absolute; inset: 8% 9% 4%; display: grid; place-items: center; }
.boss-monster svg {
  display: block; width: 100%; height: 100%; max-width: 560px;
  overflow: visible; filter: drop-shadow(0 10px 16px #0a1023c8);
}
.boss-shield {
  fill: none;
  stroke: var(--boss-energy);
  stroke-width: 2;
  stroke-linecap: round;
  opacity: .75;
  transition: opacity .2s;
}
.boss-armor { stroke: #b3abff; stroke-width: 2.6; stroke-linejoin: round; }
.boss-inlay { fill: #140f357c; stroke: #d6d3ff55; stroke-width: 1.5; }
.boss-eye, .boss-fragments { fill: var(--boss-energy); }
.boss-fragments { opacity: .65; }
.boss-core-frame { fill: #202547; stroke: var(--boss-energy); stroke-width: 2; }
.boss-core { transform-box: fill-box; transform-origin: center; transition: scale .25s; }
.phase-armor .boss-shield { opacity: .35; stroke-dasharray: 17 10; }
.phase-core .boss-shield { opacity: .13; stroke-dasharray: 8 14; }
.phase-core .boss-core { scale: 1.19; }
.phase-exhausted .boss-shield, .phase-clear .boss-shield { opacity: .10; }
.phase-exhausted .boss-monster { opacity: .64; }
.phase-clear .boss-monster { opacity: .32; }
.boss-clear-mark {
  position: absolute;
  top: 45%;
  left: 50%;
  translate: -50% -50%;
  display: grid;
  place-items: center;
  width: 3.6rem;
  aspect-ratio: 1;
  border: 1px solid #ffe5a7;
  border-radius: 50%;
  color: #ffe5a7;
  background: #182d29;
  font-size: 1.7rem;
}
.boss-impact {
  --impact: #ffdd9e;
  position: absolute;
  top: 53%;
  left: 50%;
  width: clamp(4rem, 35cqi, 12rem);
  aspect-ratio: 1;
  pointer-events: none;
  translate: -50% -50%;
  color: var(--impact);
}
.impact-heal { --impact: #92efd1; }
.impact-combo { --impact: #bcabff; }
.boss-impact i, .boss-impact b {
  position: absolute;
  inset: 0;
  border: 2px solid currentColor;
  border-radius: 50%;
  animation: boss-impact .62s ease-out both;
}
.boss-impact b { inset: 18%; animation-delay: .08s; }
.impact-combo i { border-radius: 24%; rotate: 45deg; }
@keyframes boss-impact {
  0% { scale: .54; opacity: .92; }
  100% { scale: 1.65; opacity: 0; }
}
.boss-health {
  min-width: 0;
  padding: .42rem .6rem;
  border: 1px solid var(--ui-border);
  border-radius: .55rem;
  color: var(--ui-text);
  background: var(--ui-control);
  font-size: .74rem;
}
.boss-health-label strong { font-variant-numeric: tabular-nums; }
.boss-health-track {
  position: relative;
  height: .48rem;
  margin-top: .3rem;
  overflow: hidden;
  border-radius: 999px;
  background: #343b58;
}
.boss-health-fill {
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, #92b8ff, var(--boss-energy));
  transition: width .32s ease-out;
}
.boss-health-track > span {
  position: absolute;
  inset: 0;
  background: linear-gradient(90deg, transparent 33%, #141b32b0 33% 34%, transparent 34% 66%, #141b32b0 66% 67%, transparent 67%);
}
.boss-summary { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .25rem .65rem; min-height: 1.4rem; font-size: .74rem; }
.boss-event { min-height: 1em; min-width: 0; color: var(--ui-text); font-weight: 700; overflow-wrap: anywhere; }
.boss-event.is-hit, .boss-event.is-combo { text-decoration: underline; text-decoration-color: var(--ui-primary); text-underline-offset: .2em; }
.boss-event.is-heal { text-decoration: underline; text-decoration-color: #dc6363; text-underline-offset: .2em; }
.boss-counts { display: flex; flex-wrap: wrap; gap: .65rem; margin-left: auto; color: var(--ui-muted); }
.boss-counts strong { color: var(--ui-text); font-variant-numeric: tabular-nums; }
.boss-party-title { margin-bottom: .35rem; font-size: .74rem; }
.boss-party-title :is(small, span) { color: var(--ui-muted); font-size: .68rem; font-weight: 500; }
.boss-party-title span { margin-inline-start: .25rem; }
.boss-party ul {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 8.2rem), 1fr));
  gap: .35rem;
  padding: 0;
  margin: 0;
  list-style: none;
}
.boss-party li {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: .25rem;
  min-width: 0;
  padding: .31rem .45rem;
  border: 1px solid var(--ui-border);
  border-radius: .5rem;
  color: var(--ui-text);
  background: var(--ui-control);
  font-size: .7rem;
}
.boss-party li.is-self { border-color: color-mix(in srgb, var(--ui-primary) 64%, var(--ui-border)); }
.boss-member-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.boss-party li small { color: var(--ui-muted); font-size: .62rem; }
.boss-member-progress { flex: none; font-variant-numeric: tabular-nums; }
.boss-member-progress.is-ready { font-weight: 750; }
.boss-member-meter { flex: 0 0 100%; height: .19rem; overflow: hidden; border-radius: 99px; background: var(--ui-border); }
.boss-member-meter i { display: block; height: 100%; border-radius: inherit; background: var(--boss-ready); transition: width .25s ease-out; }
@container boss-scene (max-width: 350px) {
  .boss-party ul { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .boss-phase { max-width: 45%; white-space: normal; text-align: center; }
}
@media (prefers-reduced-motion: reduce) {
  .boss-impact { display: none; }
  .boss-shield, .boss-core, .boss-health-fill, .boss-member-meter i { transition: none; }
}
</style>
