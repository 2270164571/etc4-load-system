<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps<{
  left: number
  top: number
  width: number
  height: number
  isPlaying: boolean
  isRecording: boolean
  energy: number
  bands: number[]
}>()

const canvasRef = ref<HTMLCanvasElement | null>(null)

const BAR_COUNT = 31
const CENTER_IDX = (BAR_COUNT - 1) / 2
const IDLE_BARS = Array.from({ length: BAR_COUNT }, (_, idx) => {
  const norm = (idx - CENTER_IDX) / CENTER_IDX
  const bell = Math.exp(-norm * norm * 2.3)
  const ripple = 0.82 + 0.18 * Math.cos(idx * 1.15)
  return 12 + 40 * bell * ripple
})

const smoothedHeights = new Float32Array(IDLE_BARS)
let smoothedEnergy = 0
let rafId: number | null = null

function getWaveSpan(w: number) {
  const span = Math.min(w - 16, Math.max(200, Math.round(w * 0.86)))
  const startX = (w - span) / 2
  return { startX, span }
}

function sampleBandForBar(idx: number): number {
  const bands = props.bands
  if (!bands || bands.length === 0) return 0

  // Symmetrically map real frequency bands from center (vocal body) outward (harmonics & sibilants)
  const distNorm = Math.abs(idx - CENTER_IDX) / CENTER_IDX
  const bandFloat = distNorm * (bands.length - 1)
  const lo = Math.floor(bandFloat)
  const hi = Math.min(bands.length - 1, lo + 1)
  const frac = bandFloat - lo
  const bandVal = bands[lo] * (1 - frac) + bands[hi] * frac

  // Blend in overall RMS energy near center so spoken syllables bounce immediately
  const centerWeight = Math.exp(-distNorm * distNorm * 1.8)
  return Math.min(1, bandVal * 0.82 + props.energy * centerWeight * 0.35)
}

function drawFrame() {
  const canvas = canvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1
  const w = Math.max(220, Math.round(props.width))
  const h = Math.max(96, Math.round(props.height))

  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr)
    canvas.height = Math.round(h * dpr)
  }

  const active = props.isPlaying || props.isRecording
  const rawEnergy = active ? Math.max(0, Math.min(1, props.energy)) : 0
  // Fast attack on audio peaks, smooth natural release during word pauses
  smoothedEnergy += (rawEnergy - smoothedEnergy) * (rawEnergy > smoothedEnergy ? 0.38 : 0.16)

  const reducedMotion =
    typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

  ctx.save()
  ctx.scale(dpr, dpr)
  ctx.clearRect(0, 0, w, h)

  const cx = w / 2
  const cy = h / 2
  const pulseRadius = smoothedEnergy * 7
  const rOuter = Math.round(Math.min(w * 0.28, h * 0.46) + pulseRadius)
  const rInner = Math.round(rOuter * 0.62 + smoothedEnergy * 3.5)

  // Concentric acoustic rings reacting purely to real audio energy
  ctx.save()
  const ringAlpha = active ? 0.17 + smoothedEnergy * 0.22 : 0.16
  ctx.strokeStyle = props.isRecording
    ? `rgba(170, 107, 32, ${ringAlpha.toFixed(2)})`
    : `rgba(35, 91, 75, ${ringAlpha.toFixed(2)})`
  ctx.lineWidth = active ? 1.45 : 1.15

  ctx.beginPath()
  ctx.arc(cx, cy, rInner, 0, Math.PI * 2)
  ctx.stroke()

  ctx.beginPath()
  ctx.arc(cx, cy, rOuter, 0, Math.PI * 2)
  ctx.stroke()

  const { startX, span } = getWaveSpan(w)
  ctx.strokeStyle = props.isRecording
    ? 'rgba(170, 107, 32, 0.1)'
    : 'rgba(94, 113, 103, 0.11)'
  ctx.lineWidth = 1
  ctx.beginPath()
  ctx.moveTo(startX, cy)
  ctx.lineTo(startX + span, cy)
  ctx.stroke()
  ctx.restore()

  // 31 music-reactive acoustic bars scaled cleanly to larger canvas
  const step = span / (BAR_COUNT - 1)
  const maxBarH = h * 0.84
  const scaleH = Math.min(1.38, h / 145)

  ctx.lineCap = 'round'
  ctx.lineWidth = Math.max(4.4, Math.min(6, step * 0.38))

  let maxDelta = 0

  for (let idx = 0; idx < BAR_COUNT; idx++) {
    const distNorm = Math.abs(idx - CENTER_IDX) / CENTER_IDX
    const centerWeight = Math.exp(-distNorm * distNorm * 1.75)
    const idleH = IDLE_BARS[idx] * scaleH

    let targetH = idleH
    if (active) {
      const bandAmp = reducedMotion ? rawEnergy * 0.55 : sampleBandForBar(idx)
      targetH = idleH * 0.72 + bandAmp * maxBarH * (0.45 + 0.55 * centerWeight)
    }

    targetH = Math.max(12, Math.min(maxBarH, targetH))
    const prevH = smoothedHeights[idx]
    const attack = targetH > prevH ? 0.42 : 0.18
    const nextH = prevH + (targetH - prevH) * attack
    smoothedHeights[idx] = nextH
    maxDelta = Math.max(maxDelta, Math.abs(nextH - idleH))

    const x = startX + idx * step
    const halfH = nextH / 2
    const intensity = Math.max(0, Math.min(1, (nextH - idleH * 0.72) / (maxBarH * 0.65)))

    if (props.isRecording) {
      const alpha = active ? 0.36 + 0.6 * (0.3 * centerWeight + 0.7 * intensity) : 0.3
      ctx.strokeStyle = `rgba(170, 107, 32, ${alpha.toFixed(2)})`
    } else if (active) {
      const alpha = 0.28 + 0.68 * (0.32 * centerWeight + 0.68 * intensity)
      ctx.strokeStyle = `rgba(35, 91, 75, ${alpha.toFixed(2)})`
    } else {
      const alpha = 0.22 + 0.22 * centerWeight
      ctx.strokeStyle = `rgba(35, 91, 75, ${alpha.toFixed(2)})`
    }

    ctx.beginPath()
    ctx.moveTo(x, cy - halfH)
    ctx.lineTo(x, cy + halfH)
    ctx.stroke()
  }

  ctx.restore()

  // Keep refreshing while playing/recording or settling gently down to idle baseline
  if (active || smoothedEnergy > 0.01 || maxDelta > 0.45) {
    rafId = requestAnimationFrame(drawFrame)
  } else {
    rafId = null
  }
}

function ensureAnimationLoop() {
  if (rafId === null) {
    rafId = requestAnimationFrame(drawFrame)
  }
}

onMounted(() => {
  drawFrame()
  if (props.isPlaying || props.isRecording) {
    ensureAnimationLoop()
  }
})

watch(
  () => [props.width, props.height, props.isPlaying, props.isRecording, props.energy, props.bands],
  () => {
    ensureAnimationLoop()
  },
)

onBeforeUnmount(() => {
  if (rafId !== null) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
})
</script>

<template>
  <div
    class="sl-waveform-wrap"
    aria-hidden="true"
    :style="{
      left: `${left}px`,
      top: `${top}px`,
      width: `${width}px`,
      height: `${height}px`,
    }"
  >
    <canvas
      ref="canvasRef"
      class="sl-waveform-canvas"
      :style="{ width: `${width}px`, height: `${height}px` }"
    />
  </div>
</template>

<style scoped>
.sl-waveform-wrap {
  position: absolute;
  z-index: 3;
  pointer-events: none;
}
.sl-waveform-canvas {
  display: block;
}
</style>
