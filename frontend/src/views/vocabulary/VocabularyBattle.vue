<script setup>
import {computed, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {arenaBearing, arenaDirections, arenaDistance, arenaPath} from '@/js/utils/vocabulary_battle_path.js'

const props = defineProps({
  arena: {type: Object, required: true},
  players: {type: Array, required: true},
  userId: {type: Number, required: true},
  clock: {type: Number, required: true},
  busy: Boolean,
  moving: Boolean,
  active: Boolean,
  notice: {type: String, default: ''},
})
const emit = defineEmits(['command'])
const zone = ref(null), direction = ref(''), destination = ref(null), approaching = ref(false)
const hoveredSkill = ref(''), focusedSkill = ref(''), pinnedSkill = ref('')
const self = computed(() => props.arena.fighters.find(player => player.id === props.userId))
const opponent = computed(() => props.arena.fighters.find(player => player.id !== props.userId))
const canSteer = computed(() => props.active && !!self.value?.hp)
const canAct = computed(() => canSteer.value && !props.busy)
const lastEvent = computed(() => props.arena.events.at(-1))
const distance = computed(() => self.value && opponent.value ? arenaDistance(self.value, opponent.value) : null)
const strikeRange = computed(() => props.arena.skills.strike?.range ?? 0)
const canApproach = computed(() => canAct.value && distance.value != null && distance.value > strikeRange.value)
const route = computed(() => {
  if (approaching.value && distance.value != null && distance.value <= strikeRange.value) return []
  const goal = approaching.value ? opponent.value : destination.value
  const path = arenaPath(self.value, goal, opponent.value, props.arena.width, props.arena.height)
  if (!approaching.value || !goal) return path
  const inRange = path.findIndex(step => arenaDistance(step, goal) <= strikeRange.value)
  return inRange < 0 ? path : path.slice(0, inRange + 1)
})
const destinationTile = computed(() => route.value.at(-1))
const moves = [{id:'up', symbol:'↑', label:'向上'}, {id:'left', symbol:'←', label:'向左'},
  {id:'down', symbol:'↓', label:'向下'}, {id:'right', symbol:'→', label:'向右'}]
const movementKeys = {w:'up', a:'left', s:'down', d:'right', arrowup:'up', arrowleft:'left', arrowdown:'down', arrowright:'right'}
const skillKeys = {j:'strike', p:'pulse', ' ':'dash', k:'dash', u:'guard', h:'heal', n:'nova'}
const shortcuts = {strike:'J', pulse:'P', dash:'Space', guard:'U', heal:'H', nova:'N'}
const order = ['strike', 'pulse', 'dash', 'guard', 'heal', 'nova']
const skillIcons = {strike:'◆', pulse:'⟐', dash:'➜', guard:'⬡', heal:'✚', nova:'✶'}
const effects = new Set(['strike', 'pulse', 'dash', 'guard', 'heal', 'nova', 'level', 'dodge'])
const attacks = new Set(['strike', 'pulse', 'nova'])
const activeSkill = computed(() => hoveredSkill.value || focusedSkill.value || pinnedSkill.value || (approaching.value ? 'strike' : ''))
const rangeHint = computed(() => {
  const player = self.value, skill = props.arena.skills[activeSkill.value]
  if (!props.active || !player || !skill?.range) return null
  const {width, height} = props.arena
  const x = Math.max(0, player.x - skill.range), y = Math.max(0, player.y - skill.range)
  return {
    style: {
      left: `${x / width * 100}%`, top: `${y / height * 100}%`,
      width: `${(Math.min(width - 1, player.x + skill.range) - x + 1) / width * 100}%`,
      height: `${(Math.min(height - 1, player.y + skill.range) - y + 1) / height * 100}%`,
    },
    withinRange: distance.value != null && distance.value <= skill.range,
  }
})
const visibleEffects = computed(() => props.arena.events.slice(-2))
const floatingEffects = computed(() => Object.fromEntries(props.arena.fighters.map(player => {
  const latest = visibleEffects.value.findLast(item => eventFloat(item, player.id))
  return [player.id, latest ? { ...latest, text: eventFloat(latest, player.id) } : null]
})))
const pressed = new Set()
let pointerDirection, queuedDirection, timer, moveSentAt = -Infinity, clockReceivedAt = 0
watch(() => props.clock, () => {clockReceivedAt = performance.now()}, {immediate:true, flush:'sync'})

function name(id) {
  if (id === props.userId) return '你'
  if (id === 0) return '记忆守卫'
  return props.players.find(player => player.id === id)?.name || '对手'
}

const status = computed(() => {
  if (props.notice) return props.notice
  const item = lastEvent.value
  if (!item) return '答对词义获取经验与词能'
  if (item.kind === 'level') return `${name(item.actor)}${item.first ? '抢答成功，' : ''}升到 Lv.${item.value} · +${item.energy || 0} 词能 · +${item.score || 0} 分`
  if (item.kind === 'answer') return `${name(item.actor)}${item.first ? '抢答成功' : '答对'} · +${item.value} 经验 · +${item.energy || 0} 词能 · +${item.score || 0} 分`
  const skillName = props.arena.skills[item.kind]?.label
  if (attacks.has(item.kind)) return `${name(item.actor)}的${skillName || '技能'}造成 ${item.value} 点伤害`
  if (item.kind === 'heal') return `${name(item.actor)}恢复了 ${item.value} 点生命`
  if (item.kind === 'dodge') return `${name(item.actor)}闪开了攻击`
  return skillName ? `${name(item.actor)}使用了${skillName}` : '答对词义获取经验与词能'
})

function act(command) {
  if (zone.value?.closest('[inert]')) return
  const found = skills.value.find(skill => skill.id === command)
  if (!found?.available) {
    if (found?.range) pinnedSkill.value = pinnedSkill.value === command ? '' : command
    return
  }
  const travel = command === 'dash' ? route.value[0]?.direction : null
  if (command === 'dash') {
    destination.value = null
    approaching.value = false
    queuedDirection = null
  }
  pinnedSkill.value = ''
  emit('command', {command, direction: travel || direction.value || self.value.facing})
}

function moveStep() {
  if (!pointerDirection && !pressed.size && !queuedDirection && !destination.value && !approaching.value) return
  if (!canAct.value || props.moving || zone.value?.closest('[inert]')) return
  const instant = performance.now()
  const readyAt = self.value.ready_at?.move || 0
  if (instant - moveSentAt < 125 || readyAt > props.clock + (instant - clockReceivedAt)) return
  let next = pointerDirection
  if (!next && pressed.size) {
    const [dx, dy] = [...new Set([...pressed].map(key => movementKeys[key]))].reduce(
      ([x,y], name) => [x + arenaDirections[name][0], y + arenaDirections[name][1]], [0,0])
    next = arenaBearing(dx, dy)
  }
  if (!next && !pressed.size) next = queuedDirection
  if (!next && (destination.value || approaching.value)) {
    next = route.value[0]?.direction
    if (!next) {
      destination.value = null
      approaching.value = false
    }
  }
  if (!next) return
  queuedDirection = null
  const [dx, dy] = arenaDirections[next]
  const {x, y} = self.value
  const nx = x + dx, ny = y + dy
  if (nx < 0 || ny < 0 || nx >= props.arena.width || ny >= props.arena.height || (nx === opponent.value?.x && ny === opponent.value?.y)) {
    destination.value = null
    approaching.value = false
    return
  }
  direction.value = next
  moveSentAt = instant
  emit('command', {command:'move', direction:next})
}

function chooseDestination(event) {
  if (!canAct.value) return
  const rect = event.currentTarget.getBoundingClientRect()
  const {width, height} = props.arena
  approaching.value = false
  queuedDirection = null
  destination.value = {
    x: Math.max(0, Math.min(width - 1, Math.floor((event.clientX - rect.left) * width / rect.width))),
    y: Math.max(0, Math.min(height - 1, Math.floor((event.clientY - rect.top) * height / rect.height))),
  }
  moveStep()
}

function toggleApproach() {
  if (zone.value?.closest('[inert]')) return
  if (approaching.value) {approaching.value = false; return}
  if (!canApproach.value) return
  destination.value = null
  queuedDirection = null
  approaching.value = true
  moveStep()
}

function holdDirection(event, value) {
  if (!canSteer.value || event.button !== 0) return
  event.currentTarget.setPointerCapture?.(event.pointerId)
  pointerDirection = value
  keyboardDirection(value)
}

function keyboardDirection(value) {
  if (!canSteer.value) return
  destination.value = null
  approaching.value = false
  queuedDirection = value
  direction.value = value
  moveStep()
}

function releaseInput() {
  pressed.clear()
  pointerDirection = null
  queuedDirection = null
  destination.value = null
  approaching.value = false
  pinnedSkill.value = ''
}

function onKey(event) {
  if (!props.active || zone.value?.closest('[inert]') || event.defaultPrevented || event.isComposing || event.ctrlKey || event.altKey || event.metaKey ||
      event.target?.closest?.('input, textarea, select, [contenteditable], dialog[open], [role="dialog"]')) return
  const key = event.key.toLowerCase(), move = movementKeys[key], skill = skillKeys[key]
  if (key === 'f' && !event.repeat && (canApproach.value || approaching.value)) {
    event.preventDefault()
    toggleApproach()
    return
  }
  if (!move && !skill) return
  if (key === ' ' && event.target?.closest?.('button, summary, a')) return
  event.preventDefault()
  if (move) {
    pressed.add(key)
    keyboardDirection(move)
  }
  else if (!event.repeat) act(skill)
}
function releaseKey(event) {pressed.delete(event.key.toLowerCase())}
onMounted(() => {
  window.addEventListener('keydown', onKey)
  window.addEventListener('keyup', releaseKey)
  window.addEventListener('blur', releaseInput)
  timer = window.setInterval(moveStep, 65)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey)
  window.removeEventListener('keyup', releaseKey)
  window.removeEventListener('blur', releaseInput)
  window.clearInterval(timer)
})
watch(() => props.active, active => {if (!active) releaseInput()})
watch([distance, strikeRange], ([gap, range]) => {if (gap == null || gap <= range) approaching.value = false})
watch([() => props.moving, () => props.busy], ([moving, busy]) => {if (!moving && !busy) moveStep()})

function tile(player) {
  return {'--x': `${(player.x + .5) / props.arena.width * 100}%`, '--y': `${(player.y + .5) / props.arena.height * 100}%`}
}

const skills = computed(() => order.flatMap(id => {
  const player = self.value, skill = props.arena.skills[id]
  if (!skill) return []
  const left = Math.max(0, (player?.ready_at?.[id] || 0) - props.clock)
  const cooldown = skill.cooldown > 0 ? Math.min(100, left / skill.cooldown * 100) : 0
  let blocked = ''
  if (!player || player.level < skill.level) blocked = `Lv.${skill.level} 解锁`
  else if (left) blocked = `冷却 ${(Math.ceil(left / 100) / 10).toFixed(1)}秒`
  else if (id === 'heal' && player.hp >= player.max_hp) blocked = '生命已满'
  else if (player.energy < skill.energy) blocked = `还需 ${skill.energy - player.energy} 词能`
  else if (skill.range && distance.value != null && distance.value > skill.range) blocked = `还差 ${distance.value - skill.range} 格`
  const hint = {dash:'位移 2 格 · 短暂免伤', guard:'减伤', heal:'回复生命'}[id] || `${skill.range} 格`
  return [{...skill, id, cooldown, available: canAct.value && !blocked, blocked,
    hint: skill.energy ? `${hint} · ${skill.energy} 词能` : hint}]
}))

function fighterEffects(player) {
  const states = []
  if (player.guard_until > props.clock) states.push('护盾')
  if (player.evade_until > props.clock) states.push('免伤')
  return states
}

function eventFloat(item, playerId) {
  if (item.target === playerId && item.kind === 'heal') return `+${item.value}`
  if (item.target === playerId && attacks.has(item.kind)) return `−${item.value}`
  if (item.actor !== playerId) return ''
  if (item.kind === 'dodge') return '闪避'
  if (item.kind === 'level') return `升至 Lv.${item.value}`
  if (item.kind === 'answer' && item.energy) return `+${item.energy} 词能`
  return ''
}
</script>

<template>
  <section ref="zone" class="battle" aria-label="词汇擂台战场">
    <header class="battle-hud">
      <div v-for="player in arena.fighters" :key="player.id" class="battle-player" :class="{ opponent: player.id !== userId }">
        <div class="battle-player-label">
          <strong><i aria-hidden="true"></i>{{ name(player.id) }}</strong>
          <span v-if="player.id !== 0" class="battle-level">Lv.{{ player.level }}</span>
        </div>
        <progress :aria-label="`${name(player.id)}的生命值`" :value="player.hp" :max="player.max_hp"></progress>
        <div class="battle-player-stats">
          <span>生命 <b>{{ player.hp }}</b> / {{ player.max_hp }}</span>
          <span v-if="player.id !== 0" class="battle-energy">词能 <b>{{ player.energy }}</b><template v-if="arena.max_energy"> / {{ arena.max_energy }}</template></span>
        </div>
      </div>
    </header>

    <div class="battle-map" :class="{ 'battle-map-active': active }" :style="{'--cols':arena.width, '--rows':arena.height}" @click="chooseDestination">
      <div class="battle-center" aria-hidden="true"></div>
      <div class="battle-lane battle-lane-start" aria-hidden="true"></div>
      <div class="battle-lane battle-lane-end" aria-hidden="true"></div>
      <div v-if="rangeHint" class="battle-range" :class="{ 'target-in-range': rangeHint.withinRange }" :style="rangeHint.style" aria-hidden="true"></div>
      <i v-for="step in route.slice(0, -1)" :key="`${step.x}-${step.y}`" class="battle-step" :style="tile(step)" aria-hidden="true"></i>
      <div v-if="destinationTile" class="battle-destination" :style="tile(destinationTile)" aria-hidden="true"></div>
      <div v-for="player in arena.fighters" :key="player.id" class="battle-unit" :style="tile(player)"
        :class="{ opponent: player.id !== userId, monster: player.id === 0, defeated: !player.hp, shielded: player.guard_until > clock,
          evading: player.evade_until > clock, 'near-top': player.y === 0, 'near-left': player.x === 0,
          'near-right': player.x === arena.width - 1 }" aria-hidden="true">
        <div v-if="player.hp" class="battle-marker">{{ player.id === userId ? '我' : player.id === 0 ? '守' : '敌' }}</div>
        <div class="battle-unit-foot"></div>
        <div class="battle-sprite"><i></i><b></b></div>
        <template v-for="item in visibleEffects" :key="item.id">
          <div v-if="item.actor === player.id && effects.has(item.kind)" class="battle-effect" :class="`effect-${item.kind}`"></div>
          <div v-if="item.target === player.id && attacks.has(item.kind)" class="battle-impact" :class="`impact-${item.kind}`"></div>
        </template>
        <div v-if="floatingEffects[player.id]" :key="floatingEffects[player.id].id" class="battle-float"
          :class="`float-${floatingEffects[player.id].kind}`">{{ floatingEffects[player.id].text }}</div>
      </div>
    </div>

    <div class="battle-status">
      <p role="status" :class="{ 'first-answer': arena.first_id === userId }">{{ status }}</p>
      <div class="battle-progress">
        <small v-if="rangeHint" class="battle-state-chip battle-range-chip" :class="{ 'within-range': rangeHint.withinRange }">
          {{ rangeHint.withinRange ? '目标在范围内' : '目标在范围外' }}
        </small>
        <small v-else-if="active && distance != null" class="battle-state-chip">距离 {{ distance }} 格</small>
        <template v-if="self">
          <small v-for="effect in fighterEffects(self)" :key="effect" class="battle-state-chip">{{ effect }}</small>
          <small>{{ arena.next_xp == null ? '满级' : `经验 ${self.xp}/${arena.next_xp}` }}</small>
        </template>
      </div>
    </div>

    <div v-if="active" class="battle-controls">
      <div class="battle-control-group">
        <div class="battle-move-heading">
          <strong class="battle-control-label">移动</strong>
          <button type="button" class="battle-button battle-approach" aria-keyshortcuts="F" :aria-pressed="approaching"
            :disabled="!approaching && !canApproach" @click="toggleApproach">
            {{ approaching ? '停止' : '接近' }} <kbd>F</kbd>
          </button>
        </div>
        <div class="battle-moves" role="group" aria-label="移动方向">
          <button v-for="move in moves" :key="move.id" type="button" class="battle-button" :class="[`move-${move.id}`, {'direction-active': direction === move.id}]"
            :aria-label="move.label" :aria-disabled="!canSteer" @pointerdown="holdDirection($event, move.id)"
            @pointerup="pointerDirection = null" @pointercancel="pointerDirection = null" @lostpointercapture="pointerDirection = null"
            @click="event => {if (event.detail === 0) keyboardDirection(move.id)}">{{ move.symbol }}</button>
        </div>
      </div>
      <div class="battle-control-group">
        <strong class="battle-control-label">技能</strong>
        <div class="battle-skills" role="group" aria-label="战斗技能">
          <button v-for="skill in skills" :key="skill.id" type="button" class="battle-button battle-skill"
            :class="[`skill-${skill.id}`, {'skill-available': skill.available, 'skill-preview': activeSkill === skill.id}]"
            :aria-disabled="!skill.available ? 'true' : undefined" :aria-keyshortcuts="shortcuts[skill.id]"
            @pointerenter="hoveredSkill = skill.id" @pointerleave="hoveredSkill = ''"
            @focus="focusedSkill = skill.id" @blur="focusedSkill = ''" @click="act(skill.id)">
            <b class="battle-skill-icon" aria-hidden="true">{{ skillIcons[skill.id] }}</b>
            <span class="battle-skill-main">
              <span class="battle-skill-title">{{ skill.label }} <kbd>{{ shortcuts[skill.id] }}</kbd></span>
              <small>{{ skill.blocked || skill.hint }}</small>
            </span>
            <span v-if="skill.cooldown" class="battle-cooldown" :style="{width: skill.cooldown + '%'}" aria-hidden="true"></span>
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped src="./vocabulary-battle.css"></style>
<style scoped>
.battle-move-heading { display: flex; align-items: center; justify-content: space-between; gap: .25rem; }
.battle-approach { min-height: 1.6rem; font-size: .72rem; white-space: nowrap; }
.battle-approach[aria-pressed="true"] { border-color: var(--ui-primary); }
.battle-approach:disabled { color: var(--ui-muted); cursor: default; }
.battle-approach kbd { font: inherit; margin-inline-start: .2rem; }
@media (pointer: coarse) {
  .battle-approach { min-height: 2.6rem; }
  .battle-approach kbd { display: none; }
}
</style>
