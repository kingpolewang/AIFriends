<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps({
  progress: { type: Object, default: () => ({ correct: 0, wrong: 0 }) },
  goal: { type: Number, required: true },
  combo: { type: Number, default: 0 },
  finished: Boolean,
})

const correct = computed(() => Math.max(0, Number(props.progress?.correct) || 0))
const wrong = computed(() => Math.max(0, Number(props.progress?.wrong) || 0))
const jumps = computed(() => Math.max(1, props.goal))
const padIndex = computed(() => Math.min(correct.value, jumps.value))
const halfway = computed(() => Math.ceil(jumps.value / 2))
const left = computed(() => jumps.value - padIndex.value)
const crossed = computed(() => left.value === 0)
const ratio = computed(() => padIndex.value / jumps.value)
const trail = [41, 61, 49, 70]
const pads = computed(() => Array.from({ length: jumps.value + 1 }, (_, index) => ({
  x: 8 + 84 * index / jumps.value,
  y: index === 0 || index === jumps.value ? 69 : trail[(index - 1) % trail.length],
})))
const position = computed(() => {
  const pad = pads.value[padIndex.value]
  return { '--x': `${pad.x}%`, '--y': `${pad.y}%` }
})
const zone = computed(() => crossed.value ? 'shore' : ratio.value >= .5 ? 'lotus' : 'pond')
const effect = ref(null)
let timer
let eventId = 0

function celebrate(kind) {
  effect.value = { id: ++eventId, kind }
  clearTimeout(timer)
  timer = setTimeout(() => { effect.value = null }, 630)
}

watch([correct, wrong], ([right, mistakes], [lastRight, lastMistakes]) => {
  if (right > lastRight) {
    if (right >= jumps.value) {
      if (lastRight < jumps.value) celebrate('arrival')
    } else {
      celebrate(lastRight < halfway.value && right >= halfway.value ? 'checkpoint' : 'hop')
    }
  } else if (mistakes > lastMistakes) celebrate('splash')
})
onBeforeUnmount(() => clearTimeout(timer))
</script>

<template>
  <section class="sprint-scene" :data-zone="zone" aria-label="青蛙渡河">
    <header class="sprint-label">
      <strong>{{ crossed ? '已抵达对岸' : '青蛙渡河' }}</strong>
      <span v-if="combo > 1" class="streak">{{ combo }} 连击</span>
    </header>
    <div class="sprint-pond" :class="{'dense-trail': jumps > 9}" aria-hidden="true">
      <div class="pond-glow"></div>
      <div class="pond-bank pond-bank-start"></div><div class="pond-bank pond-bank-finish"></div>
      <div class="pond-finish-flag" :class="{ reached: crossed }"></div>
      <span v-for="(pad, index) in pads" :key="index" class="lily-pad"
        :class="{ passed: index <= padIndex, next: index === padIndex + 1, checkpoint: index === halfway, finish: index === jumps }"
        :style="{ left: `${pad.x}%`, top: `${pad.y}%` }"><i></i></span>
      <div class="frog-position" :style="position">
        <span v-if="effect" :key="`ring-${effect.id}`" class="frog-ring" :class="effect.kind"></span>
        <span :key="effect?.id ?? 0" class="frog-sprite" :class="effect?.kind">
          <i class="frog-eye"></i><i class="frog-eye"></i><i class="frog-mouth"></i>
        </span>
      </div>
    </div>
    <footer class="sprint-hud">
      <div class="sprint-hud-text">
        <strong>{{ crossed ? `答对 ${correct} 题` : `荷叶 ${padIndex} / ${jumps}` }}</strong>
        <span v-if="!crossed">{{ finished ? '距对岸' : '还差' }} {{ left }} 题</span>
        <span v-else>失误 {{ wrong }} 次</span>
      </div>
      <div class="sprint-progress" role="progressbar" aria-label="渡河进度" :aria-valuenow="padIndex" :aria-valuemax="jumps">
        <i :style="{ width: `${ratio * 100}%` }"></i>
      </div>
      <p class="sprint-receipt" role="status" :class="{'is-splash': effect?.kind === 'splash'}">
        {{ {hop: '答对 · 向前一跳', checkpoint: '已到河中央', arrival: '成功渡河', splash: '失误 · 留在当前荷叶'}[effect?.kind] || (finished && crossed ? '成功渡河' : '') }}
      </p>
    </footer>
  </section>
</template>

<style scoped>
.sprint-scene {
  --pond-sky: #6baab0;
  --pond-horizon: #90c7a2;
  --pond-water: #256d70;
  --pond-depth: #133d50;
  container: sprint-scene / inline-size;
  display: grid;
  gap: .55rem;
  min-width: 0;
  color: var(--ui-text);
}
.sprint-scene[data-zone="lotus"] {
  --pond-sky: #857fba; --pond-horizon: #a4c5b7; --pond-water: #327478; --pond-depth: #173a57;
}
.sprint-scene[data-zone="shore"] {
  --pond-sky: #ab8d66; --pond-horizon: #ddcf91; --pond-water: #3b7b65; --pond-depth: #153e49;
}
.sprint-label, .sprint-hud-text {
  display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap;
  gap: .2rem .65rem; font-size: .77rem; line-height: 1.45;
}
.sprint-label strong { font-size: clamp(1.05rem, 3cqi, 1.4rem); font-weight: 750; }
.streak {
  padding: .2rem .5rem; border: 1px solid var(--ui-border); border-radius: 999px;
  background: var(--ui-control); color: var(--ui-text); font-variant-numeric: tabular-nums;
}
.sprint-hud {
  display: grid; gap: .35rem; padding: .45rem .6rem;
  border: 1px solid var(--ui-border); border-radius: .55rem; background: var(--ui-control);
  font-variant-numeric: tabular-nums;
}
.sprint-hud-text > span { color: var(--ui-muted); }
.sprint-receipt { min-block-size: 1.2em; margin: 0; color: var(--ui-text); font-size: .73rem; font-weight: 650; }
.sprint-receipt.is-splash { text-decoration: underline; text-decoration-thickness: 2px; text-underline-offset: .2em; }
.sprint-progress { height: .43rem; overflow: hidden; border-radius: 999px; background: var(--ui-border); }
.sprint-progress i {
  display: block; height: 100%; border-radius: inherit; background: var(--ui-primary);
  transition: width .35s ease;
}
.sprint-pond {
  position: relative;
  isolation: isolate;
  height: clamp(235px, 53vw, 445px);
  height: clamp(192px, 59cqi, 445px);
  overflow: hidden;
  border: 1px solid #537e7b;
  border-radius: .85rem;
  background:
    radial-gradient(ellipse at 50% 30%, #d9ffd557, transparent 62%),
    linear-gradient(var(--pond-sky), var(--pond-horizon) 21%, var(--pond-water) 23%, var(--pond-depth));
  box-shadow: inset 0 0 38px #172c4358;
}
.sprint-pond::after {
  position: absolute; inset: 29% -15% -38%; z-index: -1;
  border-radius: 45%; content: "";
  background: repeating-radial-gradient(ellipse at 43% 14%, transparent 0 15px, #b5f4e625 16px 17px, transparent 18px 30px);
}
.pond-glow {
  position: absolute; inset: 0; z-index: -1;
  background:
    radial-gradient(circle at 72% 17%, #fff2b9bc 0 6px, #ffe8ae21 7px 26px, transparent 45px),
    radial-gradient(ellipse at 15% 23%, #4a8465 0 9%, transparent 9.2%),
    radial-gradient(ellipse at 86% 25%, #4a8465 0 10%, transparent 10.2%);
}
.pond-bank {
  pointer-events: none; position: absolute; top: 40%; bottom: -35%; width: 22%;
  border: .65rem solid #8fb56a; border-radius: 49%; background: linear-gradient(145deg,#4d7a55,#214d4c);
  box-shadow: 0 0 0 .45rem #acf08026, inset 0 0 1.4rem #c0f29a27;
}
.pond-bank-start { left: -12%; rotate: -11deg; }
.pond-bank-finish { right: -12%; rotate: 11deg; }
.pond-finish-flag {
  position: absolute; bottom: 34%; right: 4%; height: clamp(2.15rem, 12cqi, 4.7rem);
  border-left: 2px solid #f5e4b4; opacity: .8;
}
.pond-finish-flag::before {
  content: ""; position: absolute; top: 0; left: 0; width: clamp(.9rem, 4cqi, 1.7rem); height: 40%;
  background: #ffe29a; clip-path: polygon(0 0, 100% 30%, 20% 100%, 0 100%);
}
.pond-finish-flag.reached { opacity: 1; filter: drop-shadow(0 0 8px #ffe6b3); }
.lily-pad {
  position: absolute; width: clamp(23px, 8cqi, 60px); height: clamp(14px, 4cqi, 31px);
  border: 1px solid #a7d499; border-radius: 50%; translate: -50% -50%; rotate: -10deg; background: #45966d;
  box-shadow: 0 5px #0b394e66; opacity: .82;
}
.lily-pad.passed { background:#9ac872; opacity:1; }
.lily-pad.next { outline: 2px solid #f1ffe2; outline-offset: 3px; filter: drop-shadow(0 0 5px #ccffe6aa); }
.dense-trail .lily-pad { width: clamp(18px, 5.4cqi, 44px); height: clamp(10px, 3.5cqi, 25px); }
.lily-pad i { position:absolute; inset:24% 2% 20% 50%; border-top:1px solid #377860; rotate:-13deg; }
.lily-pad.checkpoint::after { content:''; position:absolute; top:-5px; left:70%; width:clamp(8px,2cqi,15px); aspect-ratio:1; border-radius:50%; background:#ffd2ba; box-shadow:3px -2px #ffb5b5; }
.lily-pad.finish { outline:1px dashed #f5dc9c; outline-offset:3px; }
.frog-position { position:absolute; z-index:2; top:var(--y); left:var(--x); translate:-50% -88%; transition:left .48s cubic-bezier(.23,.8,.33,1), top .48s cubic-bezier(.23,.8,.33,1); }
.frog-sprite { display:block; position:relative; width:clamp(31px,8.2cqi,61px); height:clamp(24px,6.1cqi,45px); border:2px solid #c9ed94; border-radius:55% 55% 46% 46%; background:radial-gradient(ellipse at 56% 75%,#83bd61,#326d51); box-shadow:0 6px 9px #1232448c; }
.frog-eye { position:absolute; top:-6px; left:3px; width:11px; height:12px; border:1px solid #b2d67f; border-radius:50%; background:#f4ffdd; }
.frog-eye:nth-child(2) { left:auto; right:3px; }
.frog-eye::after { content:''; position:absolute; inset:3px 2px auto auto; width:3px; height:4px; border-radius:50%; background:#1c3d33; }
.frog-mouth { position:absolute; bottom:3px; left:34%; width:32%; height:5px; border-bottom:1px solid #f2ffd2; border-radius:50%; }
.frog-sprite.hop, .frog-sprite.checkpoint, .frog-sprite.arrival { animation:sprint-hop .5s ease-in-out; }
.frog-sprite.splash { animation:sprint-slip .38s ease-in-out; }
.frog-ring { position:absolute; inset:auto -5px -4px; height:12px; border:2px solid #d8fff2; border-radius:50%; pointer-events:none; animation:sprint-ripple .6s ease-out both; }
.frog-ring.arrival, .frog-ring.checkpoint { border-color:#ffefad; }
@keyframes sprint-hop { 45% { translate:0 -.65em; scale:1.12; rotate:-7deg; } }
@keyframes sprint-slip { 30% { rotate:-15deg; } 65% { rotate:11deg; } }
@keyframes sprint-ripple { from { scale:.65; opacity:.9; } to { scale:1.9; opacity:0; } }
@container sprint-scene (min-width: 440px) { .frog-sprite { font-size: 1.45rem; } }
@media (prefers-reduced-motion: reduce) {
  .frog-position, .sprint-progress i { transition: none; }
  .frog-sprite, .frog-ring { animation: none; }
}
</style>
