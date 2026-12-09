<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps<{
  speed: number
}>()

const emit = defineEmits<{
  'update:speed': [value: number]
}>()

const MIN_SPEED = 0.5
const MAX_SPEED = 1.5
const SPEED_TICKS = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5]
const TICK_ANGLE_RAD = 0.34
const PX_PER_TICK = 16

const canvasRef = ref<HTMLCanvasElement | null>(null)
const dragging = ref(false)
const displaySpeed = ref(clampSpeed(props.speed))

let lastClientY = 0
let pointerDownY = 0
let dragMoved = false
let virtualSpeed = clampSpeed(props.speed)
let lastDetentStep = Math.round(clampSpeed(props.speed) * 10)
let animFrameId: number | null = null
let audioCtx: AudioContext | null = null

function clampSpeed(val: number): number {
  return Math.max(MIN_SPEED, Math.min(MAX_SPEED, val))
}

function snapSpeed(val: number): number {
  return Math.max(MIN_SPEED, Math.min(MAX_SPEED, Math.round(val * 10) / 10))
}

function playDetentClick() {
  try {
    if (!audioCtx && typeof window !== 'undefined') {
      const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (Ctx) audioCtx = new Ctx()
    }
    if (!audioCtx) return
    if (audioCtx.state === 'suspended') audioCtx.resume().catch(() => {})
    const osc = audioCtx.createOscillator()
    const gain = audioCtx.createGain()
    osc.type = 'triangle'
    osc.frequency.setValueAtTime(640, audioCtx.currentTime)
    osc.frequency.exponentialRampToValueAtTime(190, audioCtx.currentTime + 0.02)
    gain.gain.setValueAtTime(0.04, audioCtx.currentTime)
    gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + 0.02)
    osc.connect(gain)
    gain.connect(audioCtx.destination)
    osc.start()
    osc.stop(audioCtx.currentTime + 0.022)
  } catch {
    // ignore WebAudio restrictions
  }
}

function stopAnimation() {
  if (animFrameId !== null) {
    cancelAnimationFrame(animFrameId)
    animFrameId = null
  }
}

function animateToSpeed(targetRaw: number) {
  const target = snapSpeed(targetRaw)
  stopAnimation()
  if (typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    displaySpeed.value = target
    drawWheel()
    return
  }

  const start = displaySpeed.value
  const diff = target - start
  if (Math.abs(diff) < 0.001) {
    displaySpeed.value = target
    drawWheel()
    return
  }

  const durationMs = 135
  const startTime = performance.now()

  const tick = (now: number) => {
    const t = Math.min(1, (now - startTime) / durationMs)
    const eased = 1 - Math.pow(1 - t, 3)
    displaySpeed.value = start + diff * eased
    drawWheel()
    if (t < 1) {
      animFrameId = requestAnimationFrame(tick)
    } else {
      animFrameId = null
      displaySpeed.value = target
      drawWheel()
    }
  }

  animFrameId = requestAnimationFrame(tick)
}

function drawWheel() {
  const canvas = canvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const w = 40
  const h = 76
  const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr)
    canvas.height = Math.round(h * dpr)
  }

  ctx.save()
  ctx.scale(dpr, dpr)
  ctx.clearRect(0, 0, w, h)

  const radius = 38
  const centerY = h / 2
  const current = displaySpeed.value

  for (const tickVal of SPEED_TICKS) {
    // Higher values sit below center and rise into view on upward drag
    const stepDelta = (tickVal - current) * 10
    const theta = stepDelta * TICK_ANGLE_RAD
    if (Math.abs(theta) > Math.PI * 0.47 || Math.cos(theta) <= 0.06) continue

    const y = centerY + radius * Math.sin(theta)
    const depth = Math.cos(theta)
    const distFromCenter = Math.abs(stepDelta)
    const isActive = distFromCenter < 0.35
    const stepIdx = Math.round(tickVal * 10)
    // Strictly alternate long and short ticks per 0.1 step, centered horizontally
    const isLong = stepIdx % 2 === 0
    const isUnity = stepIdx === 10

    const baseWidth = isUnity ? 24 : isLong ? 20 : 11
    const tickWidth = baseWidth * (0.68 + 0.32 * depth)
    const tickHeight = isActive ? 2.5 : isLong ? 2.0 : 1.5
    const xStart = (w - tickWidth) / 2

    if (isActive) {
      ctx.fillStyle = `rgba(35, 91, 75, ${(0.95 * depth).toFixed(2)})`
    } else if (isLong) {
      ctx.fillStyle = `rgba(24, 60, 52, ${(0.24 + 0.56 * depth).toFixed(2)})`
    } else {
      ctx.fillStyle = `rgba(94, 113, 103, ${(0.16 + 0.4 * depth).toFixed(2)})`
    }

    ctx.beginPath()
    if (typeof ctx.roundRect === 'function') {
      ctx.roundRect(xStart, y - tickHeight / 2, tickWidth, tickHeight, 1.5)
    } else {
      ctx.rect(xStart, y - tickHeight / 2, tickWidth, tickHeight)
    }
    ctx.fill()
  }

  ctx.restore()
}

function commitStep(nextRaw: number, animate = true) {
  const snapped = snapSpeed(nextRaw)
  virtualSpeed = snapped
  const step = Math.round(snapped * 10)
  if (step !== lastDetentStep) {
    lastDetentStep = step
    playDetentClick()
  }
  if (animate) {
    animateToSpeed(snapped)
  } else {
    stopAnimation()
    displaySpeed.value = snapped
    drawWheel()
  }
  if (snapped !== props.speed) {
    emit('update:speed', snapped)
  }
}

function onPointerDown(ev: PointerEvent) {
  stopAnimation()
  dragging.value = true
  dragMoved = false
  pointerDownY = ev.clientY
  lastClientY = ev.clientY
  virtualSpeed = clampSpeed(props.speed)
  ;(ev.currentTarget as HTMLElement).setPointerCapture(ev.pointerId)
}

function onPointerMove(ev: PointerEvent) {
  if (!dragging.value) return
  if (Math.abs(ev.clientY - pointerDownY) >= 4) {
    dragMoved = true
  }
  const dy = lastClientY - ev.clientY
  lastClientY = ev.clientY
  if (dy === 0) return

  virtualSpeed = clampSpeed(virtualSpeed + (dy / PX_PER_TICK) * 0.1)
  displaySpeed.value = virtualSpeed
  drawWheel()

  const snapped = snapSpeed(virtualSpeed)
  const step = Math.round(snapped * 10)
  if (step !== lastDetentStep) {
    lastDetentStep = step
    playDetentClick()
    if (snapped !== props.speed) {
      emit('update:speed', snapped)
    }
  }
}

function onPointerUp(ev: PointerEvent) {
  if (!dragging.value) return
  dragging.value = false
  try {
    ;(ev.currentTarget as HTMLElement).releasePointerCapture(ev.pointerId)
  } catch {
    // ignore
  }

  if (!dragMoved && canvasRef.value) {
    const rect = canvasRef.value.getBoundingClientRect()
    const relY = ev.clientY - rect.top - rect.height / 2
    if (Math.abs(relY) > 6) {
      commitStep(props.speed + (relY > 0 ? 0.1 : -0.1), true)
      return
    }
  }
  commitStep(virtualSpeed, true)
}

function onWheel(ev: WheelEvent) {
  ev.preventDefault()
  ev.stopPropagation()
  const dir = ev.deltaY < 0 ? 1 : -1
  commitStep(props.speed + dir * 0.1, true)
}

function onKeyDown(ev: KeyboardEvent) {
  if (ev.key === 'ArrowUp') {
    ev.preventDefault()
    commitStep(props.speed + 0.1, true)
  } else if (ev.key === 'ArrowDown') {
    ev.preventDefault()
    commitStep(props.speed - 0.1, true)
  } else if (ev.key === 'Home') {
    ev.preventDefault()
    commitStep(MIN_SPEED, true)
  } else if (ev.key === 'End') {
    ev.preventDefault()
    commitStep(MAX_SPEED, true)
  }
}

function resetNormalSpeed() {
  commitStep(1.0, true)
}

watch(
  () => props.speed,
  (val) => {
    const snapped = snapSpeed(val)
    lastDetentStep = Math.round(snapped * 10)
    if (!dragging.value) {
      virtualSpeed = snapped
      animateToSpeed(snapped)
    }
  },
)

onMounted(drawWheel)

onBeforeUnmount(() => {
  stopAnimation()
})
</script>

<template>
  <div
    class="sl-throttle"
    :class="{ dragging }"
    role="slider"
    tabindex="0"
    aria-label="播放倍速 (0.5× — 1.5×，每刻度 0.1×)"
    aria-valuemin="0.5"
    aria-valuemax="1.5"
    :aria-valuenow="speed.toFixed(1)"
    title="上下拨动或滚动滚轮按 0.1× 刻度调节，双击数值恢复 1.0×"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="onPointerUp"
    @pointercancel="onPointerUp"
    @wheel.prevent.stop="onWheel"
    @keydown="onKeyDown"
  >
    <div class="sl-drum-shell">
      <div class="sl-drum-needle" />
      <canvas ref="canvasRef" class="sl-drum-canvas" />
    </div>
    <span class="sl-throttle-val" @dblclick.stop="resetNormalSpeed">
      {{ speed.toFixed(1) }}×
    </span>
  </div>
</template>

<style scoped>
.sl-throttle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 2px 4px;
  border: none;
  background: transparent;
  cursor: ns-resize;
  user-select: none;
  outline: none;
}
.sl-throttle:focus-visible .sl-drum-shell {
  background: linear-gradient(
    180deg,
    rgba(35, 91, 75, 0) 0%,
    rgba(35, 91, 75, 0.08) 34%,
    rgba(35, 91, 75, 0.14) 50%,
    rgba(35, 91, 75, 0.08) 66%,
    rgba(35, 91, 75, 0) 100%
  );
}
.sl-drum-shell {
  position: relative;
  width: 40px;
  height: 76px;
  border-radius: 999px;
  border: none;
  background: linear-gradient(
    180deg,
    rgba(35, 91, 75, 0) 0%,
    rgba(35, 91, 75, 0.035) 34%,
    rgba(35, 91, 75, 0.07) 50%,
    rgba(35, 91, 75, 0.035) 66%,
    rgba(35, 91, 75, 0) 100%
  );
  overflow: hidden;
  transition: background 180ms ease;
}
.sl-throttle:hover .sl-drum-shell,
.sl-throttle.dragging .sl-drum-shell {
  background: linear-gradient(
    180deg,
    rgba(35, 91, 75, 0) 0%,
    rgba(35, 91, 75, 0.065) 32%,
    rgba(35, 91, 75, 0.12) 50%,
    rgba(35, 91, 75, 0.065) 68%,
    rgba(35, 91, 75, 0) 100%
  );
}
.sl-drum-needle {
  position: absolute;
  left: 2px;
  right: 2px;
  top: 50%;
  height: 2px;
  transform: translateY(-50%);
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    rgba(35, 91, 75, 0) 0%,
    rgba(35, 91, 75, 0.78) 50%,
    rgba(35, 91, 75, 0) 100%
  );
  pointer-events: none;
  z-index: 2;
}
.sl-drum-canvas {
  display: block;
  width: 40px;
  height: 76px;
  -webkit-mask-image: linear-gradient(
    180deg,
    transparent 0%,
    rgba(0, 0, 0, 0.42) 18%,
    #000 38%,
    #000 62%,
    rgba(0, 0, 0, 0.42) 82%,
    transparent 100%
  );
  mask-image: linear-gradient(
    180deg,
    transparent 0%,
    rgba(0, 0, 0, 0.42) 18%,
    #000 38%,
    #000 62%,
    rgba(0, 0, 0, 0.42) 82%,
    transparent 100%
  );
}
.sl-throttle-val {
  min-width: 42px;
  font-size: 18px;
  font-weight: 700;
  line-height: 1;
  color: var(--green);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
  transition: color 160ms ease, transform 160ms ease;
}
.sl-throttle:hover .sl-throttle-val,
.sl-throttle.dragging .sl-throttle-val {
  color: var(--ink);
}
</style>
