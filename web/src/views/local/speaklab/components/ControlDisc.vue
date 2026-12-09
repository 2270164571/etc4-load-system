<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import type { OrbitGeometry, PlayMode, RepeatCount, SpeechSentence } from '../types'
import ThrottleSpeedWheel from './ThrottleSpeedWheel.vue'

const props = defineProps<{
  geometry: OrbitGeometry
  currentSentence: SpeechSentence | null
  isPlaying: boolean
  isRecording: boolean
  recordingElapsedSec: number
  restartCountdown?: number | null
  noSoundWarning?: boolean
  micError?: string | null
  progressRatio: number
  currentTimeSec: number
  durationSec: number
  speed: number
  slowActive: boolean
  playMode: PlayMode
  repeatCount: RepeatCount
  historyOpen?: boolean
  fullArticleOpen?: boolean
}>()

const emit = defineEmits<{
  togglePlay: []
  toggleRecord: []
  cancelRecord: []
  restartRecord: []
  toggleSlow: []
  togglePlayMode: []
  toggleFullArticle: []
  toggleHistory: []
  prevSentence: []
  nextSentence: []
  seekStart: []
  seek: [ratio: number]
  seekEnd: []
  'update:speed': [value: number]
  'update:repeatCount': [value: RepeatCount]
}>()

const RADIAL_OPTIONS: Array<{ label: string; shortLabel: string; badge: string; value: RepeatCount }> = [
  { label: '1遍循环', shortLabel: '单遍', badge: '1×', value: 1 },
  { label: '2遍循环', shortLabel: '两遍', badge: '2×', value: 2 },
  { label: '3遍循环', shortLabel: '三遍', badge: '3×', value: 3 },
  { label: '单句循环', shortLabel: '单句', badge: '∞', value: 'infinite' },
]

function buildArcSectorPath(cx: number, cy: number, rInner: number, rOuter: number, startDeg: number, endDeg: number): string {
  const a1 = (startDeg * Math.PI) / 180
  const a2 = (endDeg * Math.PI) / 180
  const x1o = cx + rOuter * Math.cos(a1)
  const y1o = cy + rOuter * Math.sin(a1)
  const x2o = cx + rOuter * Math.cos(a2)
  const y2o = cy + rOuter * Math.sin(a2)
  const x2i = cx + rInner * Math.cos(a2)
  const y2i = cy + rInner * Math.sin(a2)
  const x1i = cx + rInner * Math.cos(a1)
  const y1i = cy + rInner * Math.sin(a1)
  return [
    `M ${x1i.toFixed(2)} ${y1i.toFixed(2)}`,
    `L ${x1o.toFixed(2)} ${y1o.toFixed(2)}`,
    `A ${rOuter} ${rOuter} 0 0 1 ${x2o.toFixed(2)} ${y2o.toFixed(2)}`,
    `L ${x2i.toFixed(2)} ${y2i.toFixed(2)}`,
    `A ${rInner} ${rInner} 0 0 0 ${x1i.toFixed(2)} ${y1i.toFixed(2)}`,
    'Z',
  ].join(' ')
}

// Precompute 4 compact upper-semicircle SVG arc sectors centered on the play button (120, 120)
const radialSectors = computed(() => {
  const cx = 120
  const cy = 120
  const rOuter = 104
  const rInner = 66
  const startDeg = -176
  const endDeg = -4
  const gapDeg = 3
  const count = RADIAL_OPTIONS.length
  const arcDeg = (endDeg - startDeg - gapDeg * (count - 1)) / count

  return RADIAL_OPTIONS.map((opt, idx) => {
    const deg1 = startDeg + idx * (arcDeg + gapDeg)
    const deg2 = deg1 + arcDeg
    const d = buildArcSectorPath(cx, cy, rInner, rOuter, deg1, deg2)
    const mid = (((deg1 + deg2) / 2) * Math.PI) / 180
    const labelR = (rInner + rOuter) / 2
    return {
      ...opt,
      idx,
      d,
      lx: cx + labelR * Math.cos(mid),
      ly: cy + labelR * Math.sin(mid),
    }
  })
})

const currentLoopBadge = computed(() => {
  return RADIAL_OPTIONS.find((o) => o.value === props.repeatCount)?.badge ?? '1×'
})

const radialOpen = ref(false)
const radialHoverIdx = ref(-1)
const playBtnRef = ref<HTMLButtonElement | null>(null)
let longPressTimer: ReturnType<typeof setTimeout> | null = null
let didLongPress = false

function openRadial() {
  radialOpen.value = true
  didLongPress = true
  radialHoverIdx.value = -1
  window.addEventListener('pointermove', onWindowPointerMove)
  window.addEventListener('pointerup', onWindowPointerUp)
}

function closeRadial(commit: boolean) {
  if (!radialOpen.value) return
  if (commit && radialHoverIdx.value >= 0) {
    const chosen = RADIAL_OPTIONS[radialHoverIdx.value]
    if (chosen) emit('update:repeatCount', chosen.value)
  }
  radialOpen.value = false
  radialHoverIdx.value = -1
  window.removeEventListener('pointermove', onWindowPointerMove)
  window.removeEventListener('pointerup', onWindowPointerUp)
}

function onWindowPointerMove(ev: PointerEvent) {
  if (!radialOpen.value) return
  const hit = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('[data-radial-idx]')
  if (hit) {
    const idx = Number(hit.getAttribute('data-radial-idx'))
    radialHoverIdx.value = Number.isNaN(idx) ? -1 : idx
  } else {
    radialHoverIdx.value = -1
  }
}

function onWindowPointerUp() {
  if (longPressTimer) {
    clearTimeout(longPressTimer)
    longPressTimer = null
  }
  if (radialOpen.value) {
    closeRadial(true)
  }
}

function onPlayPointerDown(ev: PointerEvent) {
  if (ev.button !== 0 && ev.pointerType === 'mouse') return
  didLongPress = false
  if (longPressTimer) clearTimeout(longPressTimer)
  longPressTimer = setTimeout(() => {
    openRadial()
  }, 280)
  window.addEventListener('pointerup', cancelPendingLongPress, { once: true })
}

function cancelPendingLongPress() {
  if (longPressTimer) {
    clearTimeout(longPressTimer)
    longPressTimer = null
  }
}

function onPlayClick() {
  if (didLongPress) {
    didLongPress = false
    return
  }
  emit('togglePlay')
}

// Progress slider drag
const sliderDragging = ref(false)
const sliderRef = ref<HTMLElement | null>(null)

function updateProgressFromClientX(clientX: number) {
  if (!sliderRef.value) return
  const rect = sliderRef.value.getBoundingClientRect()
  if (!rect.width) return
  const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width))
  emit('seek', ratio)
}

function onSliderPointerDown(ev: PointerEvent) {
  sliderDragging.value = true
  ;(ev.currentTarget as HTMLElement).setPointerCapture(ev.pointerId)
  emit('seekStart')
  updateProgressFromClientX(ev.clientX)
}

function onSliderPointerMove(ev: PointerEvent) {
  if (!sliderDragging.value) return
  updateProgressFromClientX(ev.clientX)
}

function onSliderPointerUp(ev: PointerEvent) {
  if (!sliderDragging.value) return
  sliderDragging.value = false
  try {
    ;(ev.currentTarget as HTMLElement).releasePointerCapture(ev.pointerId)
  } catch {
    // ignore
  }
  emit('seekEnd')
}

function formatSeconds(sec: number): string {
  const s = Math.max(0, Math.round(sec))
  const mins = Math.floor(s / 60)
  const rem = s % 60
  return `${mins}:${rem < 10 ? '0' : ''}${rem}`
}

const pctStr = computed(() => `${(props.progressRatio * 100).toFixed(1)}%`)
const report = computed(() => props.currentSentence?.lastReport ?? null)
const hasMetrics = computed(() => Boolean(report.value))
const hasBest = computed(() => props.currentSentence?.bestScore !== null && props.currentSentence?.bestScore !== undefined)

const isIconOnly = computed(() => props.geometry.controlsWidth < 780)
const isNarrowRow = computed(() => props.geometry.controlsWidth < 620)
const isCompactRow = computed(() => props.geometry.controlsWidth < 460)
const isFlexRow = computed(() => {
  const w = props.geometry.controlsWidth
  return (w >= 780 && w < 920) || (w >= 460 && w < 560)
})

const containerStyle = computed(() => {
  return {
    left: `${props.geometry.controlsLeft}px`,
    top: `${props.geometry.lowerTop}px`,
    width: `${props.geometry.controlsWidth}px`,
  }
})

onBeforeUnmount(() => {
  if (longPressTimer) clearTimeout(longPressTimer)
  window.removeEventListener('pointermove', onWindowPointerMove)
  window.removeEventListener('pointerup', onWindowPointerUp)
})
</script>

<template>
  <section
    class="sl-lower-controls"
    :class="[
      `density-${geometry.controlsDensity}`,
      {
        'icon-only': isIconOnly,
        'narrow-row': isNarrowRow,
        'flex-row': isFlexRow,
        'compact-row': isCompactRow,
      },
    ]"
    :style="containerStyle"
    aria-label="音频播放与跟读控制"
  >
    <!-- 1. Clickable Shadowing Score Bar (opens upper-right history & feedback card) -->
    <div
      class="sl-score-bar"
      :class="{ active: historyOpen }"
      role="button"
      tabindex="0"
      :aria-expanded="Boolean(historyOpen)"
      aria-label="查看或收起跟读历史记录与评语"
      title="点击展开或收起跟读历史记录与评语"
      @click.stop="$emit('toggleHistory')"
      @keydown.enter.prevent="$emit('toggleHistory')"
      @keydown.space.prevent="$emit('toggleHistory')"
    >
      <div class="sl-score-group">
        <span class="sl-score-item">
          准确 <strong class="sl-score-val" :class="{ empty: !hasMetrics }">{{ report ? report.accuracy : '--' }}</strong>
        </span>
        <span class="sl-dot-sep">·</span>
        <span class="sl-score-item">
          流利 <strong class="sl-score-val" :class="{ empty: !hasMetrics }">{{ report ? report.fluency : '--' }}</strong>
        </span>
        <span class="sl-dot-sep">·</span>
        <span class="sl-score-item">
          音量 <strong class="sl-score-val" :class="{ empty: !hasMetrics }">{{ report ? report.volume : '--' }}</strong>
        </span>
      </div>
      <div class="sl-score-group">
        <span class="sl-score-item">
          历史最佳 <strong class="sl-score-val" :class="{ empty: !hasBest }">{{ hasBest ? currentSentence?.bestScore : '--' }}</strong>
        </span>
        <span class="sl-dot-sep">·</span>
        <span class="sl-score-item">
          尝试 <strong class="sl-score-val" :class="{ empty: !(currentSentence && currentSentence.attempts > 0) }">{{ currentSentence?.attempts ?? 0 }} 次</strong>
        </span>
        <svg class="sl-score-chevron" :class="{ open: historyOpen }" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="m18 15-6-6-6 6" />
        </svg>
      </div>
    </div>

    <!-- Recording Mode Panel vs Playback Controls -->
    <Transition name="sl-disc-swap" mode="out-in">
      <div
        v-if="isRecording || restartCountdown !== null && restartCountdown !== undefined"
        key="recording-pane"
        class="sl-disc-mode-pane"
      >
        <div class="sl-rec-status-row" role="status" aria-live="polite">
          <template v-if="restartCountdown !== null && restartCountdown !== undefined">
            <span class="sl-rec-badge">
              <span class="sl-rec-dot countdown" aria-hidden="true" />
              <span>准备重新录制</span>
            </span>
            <span class="sl-rec-timer">{{ restartCountdown }}s</span>
            <span class="sl-rec-hint">请做好准备，{{ restartCountdown }} 秒后自动开始录音</span>
          </template>
          <template v-else>
            <span class="sl-rec-badge">
              <span class="sl-rec-dot" aria-hidden="true" />
              <span>正在跟读录音</span>
            </span>
            <span class="sl-rec-timer">{{ formatSeconds(recordingElapsedSec) }}</span>
            <span v-if="micError" class="sl-rec-hint error">{{ micError }}</span>
            <span v-else-if="noSoundWarning" class="sl-rec-hint warn">未检测到声音，请靠近麦克风朗读</span>
            <span v-else class="sl-rec-hint">点击麦克风或按 R 结束并评分</span>
          </template>
        </div>

        <div class="sl-rec-actions-row">
          <button
            type="button"
            class="sl-rec-side-btn"
            title="取消本次录音（不评分）"
            @click="$emit('cancelRecord')"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
            <span>取消</span>
          </button>

          <button
            v-if="restartCountdown !== null && restartCountdown !== undefined"
            type="button"
            class="sl-rec-mic-btn countdown"
            disabled
            aria-label="准备倒计时"
          >
            <span :key="restartCountdown" class="sl-rec-countdown-num">{{ restartCountdown }}</span>
          </button>

          <button
            v-else
            type="button"
            class="sl-rec-mic-btn"
            title="结束跟读并生成评分 (R)"
            aria-label="结束跟读并生成评分"
            @click="$emit('toggleRecord')"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
              <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
              <line x1="12" y1="19" x2="12" y2="22" />
            </svg>
          </button>

          <button
            type="button"
            class="sl-rec-side-btn"
            title="重新开始 3 秒倒计时录制"
            @click="$emit('restartRecord')"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
              <path d="M3 3v5h5" />
            </svg>
            <span>重录</span>
          </button>
        </div>
      </div>

      <div v-else key="playback-pane" class="sl-disc-mode-pane">
    <!-- 2. Progress Bar Row -->
    <div class="sl-progress-row">
      <span class="sl-time-label">{{ formatSeconds(currentTimeSec) }}</span>
      <div
        ref="sliderRef"
        class="sl-slider-wrap"
        :class="{ dragging: sliderDragging }"
        role="slider"
        aria-label="播放进度"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="Math.round(progressRatio * 100)"
        @pointerdown="onSliderPointerDown"
        @pointermove="onSliderPointerMove"
        @pointerup="onSliderPointerUp"
        @pointercancel="onSliderPointerUp"
      >
        <div class="sl-slider-bg">
          <div class="sl-slider-fill" :style="{ width: pctStr }" />
        </div>
        <div class="sl-slider-thumb" :style="{ left: pctStr }" />
      </div>
      <span class="sl-time-label sl-time-right">{{ formatSeconds(durationSec) }}</span>
    </div>

    <!-- 3. Unified Playback Control Row -->
    <div class="sl-playback-row">
      <!-- Left Slot: 0.7x Slow Speed + Shadowing Record Pill -->
      <div class="sl-slot-left">
        <button
          type="button"
          class="sl-option-pill sl-slow-pill"
          :class="{ active: slowActive }"
          title="0.7× 慢速重听 (L)"
          aria-label="0.7× 慢速重听"
          @click="$emit('toggleSlow')"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M12 13l4-4" />
            <path d="M3.34 19a10 10 0 1 1 17.32 0" />
            <circle cx="12" cy="14" r="1.5" fill="currentColor" stroke="none" />
          </svg>
          <span class="sl-btn-label">0.7× 慢速</span>
        </button>

        <button
          type="button"
          class="sl-record-pill"
          :class="{ recording: isRecording }"
          :title="isRecording ? '停止跟读并评分 (R)' : '开始跟读录音 (R)'"
          :aria-label="isRecording ? '停止跟读并评分' : '开始跟读录音'"
          @click="$emit('toggleRecord')"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
            <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
            <line x1="12" y1="19" x2="12" y2="22" />
          </svg>
          <span class="sl-btn-label">{{ isRecording ? '跟读中…' : '跟读 (R)' }}</span>
        </button>
      </div>

      <!-- Center Slot: Prev / Play+RadialLoop / Next -->
      <div class="sl-slot-center">
        <button
          type="button"
          class="sl-circle-btn sl-circle-secondary"
          title="上一句 (←)"
          aria-label="上一句"
          @click="$emit('prevSentence')"
        >
          <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path d="M6 6h2v12H6zm3.5 6 8.5 6V6z" />
          </svg>
        </button>

        <div class="sl-play-wrap">
          <!-- Upper-Semicircle Radial Loop Menu (Long-Press on Play) -->
          <div
            class="sl-radial-dial"
            :class="{ open: radialOpen }"
            role="menu"
            aria-label="循环次数选择圆盘"
          >
            <svg class="sl-radial-svg" viewBox="0 0 240 126" xmlns="http://www.w3.org/2000/svg">
              <path
                v-for="sec in radialSectors"
                :key="sec.idx"
                :d="sec.d"
                :data-radial-idx="sec.idx"
                class="sl-radial-sector"
                :class="{
                  active: radialHoverIdx === sec.idx,
                  current: repeatCount === sec.value,
                }"
              />
            </svg>
            <div
              v-for="sec in radialSectors"
              :key="`lbl-${sec.idx}`"
              class="sl-radial-label"
              :class="{
                active: radialHoverIdx === sec.idx,
                current: repeatCount === sec.value,
              }"
              :style="{ left: `${sec.lx.toFixed(1)}px`, top: `${sec.ly.toFixed(1)}px` }"
            >
              <span class="sl-radial-badge">{{ sec.badge }}</span>
            </div>
          </div>

          <button
            ref="playBtnRef"
            type="button"
            class="sl-circle-btn sl-circle-primary"
            title="点击播放 / 暂停 (Space)，长按呼出循环圆盘"
            :aria-label="isPlaying ? '暂停' : '播放'"
            @pointerdown="onPlayPointerDown"
            @click.stop="onPlayClick"
          >
            <svg v-if="isPlaying" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M6 5h4v14H6zm8 0h4v14h-4z" />
            </svg>
            <svg v-else viewBox="0 0 24 24" fill="currentColor" style="margin-left: 2px;" aria-hidden="true">
              <path d="M8 5v14l11-7z" />
            </svg>
          </button>

          <span :key="currentLoopBadge" class="sl-loop-badge" :class="{ multi: repeatCount !== 1 }">
            {{ currentLoopBadge }}
          </span>
        </div>

        <button
          type="button"
          class="sl-circle-btn sl-circle-secondary"
          title="下一句 (→)"
          aria-label="下一句"
          @click="$emit('nextSentence')"
        >
          <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path d="m6 18 8.5-6L6 6v12zM16 6v12h2V6h-2z" />
          </svg>
        </button>
      </div>

      <!-- Right Slot: Single / Full Mode Toggle + Throttle Speed Wheel -->
      <div class="sl-slot-right">
        <button
          type="button"
          class="sl-option-pill sl-mode-pill"
          :class="{ active: playMode === 'continuous' }"
          :aria-pressed="playMode === 'continuous'"
          :aria-label="playMode === 'continuous' ? '整篇连读' : '单句精听'"
          title="切换播放模式：单句精听 / 整篇连读"
          @click="$emit('togglePlayMode')"
        >
          <svg
            v-if="playMode === 'continuous'"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M4 6h16M4 12h16M4 18h10" />
            <path d="m17 16 3 2-3 2" />
          </svg>
          <svg
            v-else
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M17 2l4 4-4 4" />
            <path d="M3 11v-1a4 4 0 0 1 4-4h14" />
            <path d="M7 22l-4-4 4-4" />
            <path d="M21 13v1a4 4 0 0 1-4 4H3" />
          </svg>
          <span class="sl-btn-label">{{ playMode === 'continuous' ? '整篇连读' : '单句精听' }}</span>
        </button>

        <button
          type="button"
          class="sl-option-pill sl-full-article-pill"
          :class="{ active: fullArticleOpen }"
          :aria-pressed="Boolean(fullArticleOpen)"
          :aria-label="fullArticleOpen ? '收起全文' : '完整文章'"
          title="显示或关闭完整文章窗口"
          @click="$emit('toggleFullArticle')"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="M4 5h16" />
            <path d="M4 10h16" />
            <path d="M4 15h12" />
            <path d="M4 20h9" />
          </svg>
          <span class="sl-btn-label">{{ fullArticleOpen ? '收起全文' : '完整文章' }}</span>
        </button>

        <ThrottleSpeedWheel
          :speed="speed"
          @update:speed="$emit('update:speed', $event)"
        />
      </div>
    </div>
      </div>
    </Transition>
  </section>
</template>

<style scoped>
.sl-lower-controls {
  --sl-play-size: 90px;
  --sl-play-icon: 36px;
  --sl-step-size: 66px;
  --sl-step-icon: 27px;
  --sl-pill-h: 42px;
  --sl-pill-px: 18px;
  --sl-pill-font: 13.5px;
  --sl-center-gap: 24px;
  position: absolute;
  z-index: 5;
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 4px 4px 10px;
}
.sl-lower-controls.density-regular {
  --sl-play-size: 78px;
  --sl-play-icon: 32px;
  --sl-step-size: 56px;
  --sl-step-icon: 24px;
  --sl-pill-h: 38px;
  --sl-pill-px: 15px;
  --sl-pill-font: 13px;
  --sl-center-gap: 20px;
  gap: 14px;
  padding: 2px 4px 8px;
}
.sl-lower-controls.density-dense {
  --sl-play-size: 66px;
  --sl-play-icon: 28px;
  --sl-step-size: 48px;
  --sl-step-icon: 20px;
  --sl-pill-h: 34px;
  --sl-pill-px: 12px;
  --sl-pill-font: 12px;
  --sl-center-gap: 14px;
  gap: 10px;
  padding: 2px 2px 6px;
}

/* 1. Shadowing Score Bar (clickable to open upper-right history card) */
.sl-score-bar {
  height: 50px;
  padding: 0 28px;
  border-radius: 15px;
  background: rgba(255, 254, 250, 0.92);
  border: 1px solid var(--line);
  box-shadow: 0 3px 12px rgba(24, 60, 52, 0.04);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  font-size: 14.5px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  user-select: none;
  transition: border-color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}
.density-regular .sl-score-bar {
  height: 44px;
  padding: 0 20px;
  border-radius: 13px;
  font-size: 13.5px;
  gap: 12px;
}
.density-dense .sl-score-bar {
  height: 40px;
  padding: 0 14px;
  border-radius: 12px;
  font-size: 12.5px;
  gap: 8px;
}
.sl-score-bar:hover {
  border-color: #bdcfb7;
  background: rgba(255, 254, 250, 0.98);
  box-shadow: 0 6px 18px rgba(24, 60, 52, 0.08);
}
.sl-score-bar.active {
  border-color: var(--green);
  background: #f5f9f2;
  box-shadow: 0 6px 20px rgba(35, 91, 75, 0.12);
}
.sl-score-chevron {
  width: 17px;
  height: 17px;
  color: var(--muted);
  margin-left: 2px;
  transition: transform 180ms ease, color 160ms ease;
}
.sl-score-chevron.open {
  transform: rotate(180deg);
  color: var(--green);
}
.sl-score-group {
  display: flex;
  align-items: center;
  gap: 14px;
  white-space: nowrap;
}
.density-regular .sl-score-group {
  gap: 11px;
}
.density-dense .sl-score-group,
.narrow-row .sl-score-group {
  gap: 8px;
}
.sl-score-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.sl-score-val {
  font-weight: 700;
  color: var(--ink);
}
.sl-score-val.empty {
  color: #94a399;
  font-weight: 500;
}
.sl-dot-sep {
  color: #cbd5c5;
}

/* 2. Progress Bar Row */
.sl-progress-row {
  height: 36px;
  padding: 0 4px;
  display: flex;
  align-items: center;
  gap: 16px;
}
.density-regular .sl-progress-row {
  height: 32px;
  gap: 14px;
}
.density-dense .sl-progress-row {
  height: 28px;
  gap: 10px;
}
.sl-time-label {
  font-size: 14.5px;
  font-variant-numeric: tabular-nums;
  color: var(--muted);
  font-weight: 600;
  min-width: 44px;
}
.density-regular .sl-time-label {
  font-size: 13.5px;
  min-width: 40px;
}
.density-dense .sl-time-label {
  font-size: 12.5px;
  min-width: 36px;
}
.sl-time-right {
  text-align: right;
}
.sl-slider-wrap {
  position: relative;
  flex: 1;
  height: 36px;
  display: flex;
  align-items: center;
  cursor: pointer;
}
.density-dense .sl-slider-wrap {
  height: 28px;
}
.sl-slider-bg {
  width: 100%;
  height: 7px;
  border-radius: 999px;
  background: #dce3d5;
  position: relative;
  overflow: hidden;
}
.density-dense .sl-slider-bg {
  height: 6px;
}
.sl-slider-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--green);
}
.sl-slider-thumb {
  position: absolute;
  top: 50%;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--paper);
  border: 3.5px solid var(--green);
  box-shadow: 0 3px 9px rgba(35, 91, 75, 0.34);
  transform: translate(-50%, -50%);
  transition: transform 120ms ease, box-shadow 120ms ease;
}
.density-dense .sl-slider-thumb {
  width: 18px;
  height: 18px;
  border-width: 3px;
}
.sl-slider-wrap:hover .sl-slider-thumb,
.sl-slider-wrap.dragging .sl-slider-thumb {
  transform: translate(-50%, -50%) scale(1.16);
  box-shadow: 0 4px 13px rgba(35, 91, 75, 0.45);
}

/* 3. Unified Playback Control Row */
.sl-playback-row {
  min-height: 106px;
  padding-top: 4px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  gap: 16px;
}
.density-regular .sl-playback-row {
  min-height: 88px;
  gap: 12px;
}
.density-dense .sl-playback-row {
  min-height: 76px;
  padding-top: 2px;
  gap: 8px;
}
.sl-slot-left {
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 10px;
}
.sl-slot-center {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--sl-center-gap);
}
.sl-slot-right {
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}
.narrow-row .sl-slot-left,
.narrow-row .sl-slot-right {
  gap: 6px;
}
.flex-row .sl-playback-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.flex-row .sl-slot-left,
.flex-row .sl-slot-right {
  flex: 0 0 auto;
}
.icon-only .sl-btn-label {
  display: none;
}
.icon-only .sl-option-pill,
.icon-only .sl-record-pill {
  width: var(--sl-pill-h);
  padding: 0;
  gap: 0;
}
.icon-only .sl-option-pill svg,
.icon-only .sl-record-pill svg {
  width: 17px;
  height: 17px;
  flex-shrink: 0;
}
.compact-row .sl-playback-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  row-gap: 10px;
}
.compact-row .sl-slot-center {
  order: -1;
  flex-basis: 100%;
}
.compact-row .sl-slot-left,
.compact-row .sl-slot-right {
  flex: 0 1 auto;
}
.compact-row .sl-score-bar {
  height: auto;
  min-height: 36px;
  padding: 6px 12px;
  flex-wrap: wrap;
  justify-content: center;
}

.sl-option-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: var(--sl-pill-h);
  padding: 0 var(--sl-pill-px);
  border-radius: 999px;
  font-size: var(--sl-pill-font);
  line-height: 1.2;
  font-weight: 600;
  background: var(--paper);
  color: var(--muted);
  border: 1.5px solid var(--line);
  white-space: nowrap;
  box-shadow: 0 3px 10px rgba(24, 60, 52, 0.05);
  transition: all 150ms ease;
}
.sl-option-pill svg {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
}
.sl-option-pill:hover {
  border-color: #c5d4be;
  color: var(--ink);
  background: #f3f6ee;
}
.sl-option-pill.active {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
  box-shadow: 0 6px 16px -3px rgba(35, 91, 75, 0.34);
}

.sl-circle-btn {
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1.5px solid var(--line);
  background: var(--paper);
  color: var(--ink);
  box-shadow: 0 3px 10px rgba(24, 60, 52, 0.06);
  transition: transform 150ms ease, background-color 150ms ease, border-color 150ms ease;
}
.sl-circle-btn:hover {
  background: #f2f5ed;
  border-color: #c5d4be;
  transform: translateY(-1px);
}
.sl-circle-btn:active {
  transform: translateY(0) scale(0.96);
}
.sl-circle-secondary {
  width: var(--sl-step-size);
  height: var(--sl-step-size);
}
.sl-circle-secondary svg {
  width: var(--sl-step-icon);
  height: var(--sl-step-icon);
}
.sl-circle-primary {
  width: var(--sl-play-size);
  height: var(--sl-play-size);
  background: var(--green);
  border-color: var(--green);
  color: #fff;
  box-shadow: 0 12px 28px -6px rgba(35, 91, 75, 0.44);
}
.sl-circle-primary:hover {
  background: #1d4e40;
  border-color: #1d4e40;
}
.sl-circle-primary svg {
  width: var(--sl-play-icon);
  height: var(--sl-play-icon);
}

.sl-play-wrap {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
}
.sl-loop-badge {
  position: absolute;
  top: -4px;
  right: -8px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--ink);
  color: #fff;
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1.35;
  border: 2px solid var(--paper);
  pointer-events: none;
  box-shadow: 0 3px 8px rgba(24, 60, 52, 0.22);
}
.density-dense .sl-loop-badge {
  font-size: 11px;
  padding: 1px 7px;
}
.sl-loop-badge.multi {
  background: var(--green);
}

/* Upper-Semicircle Radial Loop Menu */
.sl-radial-dial {
  position: absolute;
  left: 50%;
  top: calc(50% - 120px);
  width: 240px;
  height: 126px;
  transform: translateX(-50%) scale(0.86);
  transform-origin: 50% 120px;
  opacity: 0;
  pointer-events: none;
  z-index: 30;
  transition: opacity 180ms cubic-bezier(0.22, 1, 0.36, 1), transform 200ms cubic-bezier(0.22, 1, 0.36, 1);
  filter: drop-shadow(0 12px 24px rgba(24, 60, 52, 0.14));
}
.sl-radial-dial.open {
  opacity: 1;
  transform: translateX(-50%) scale(1);
  pointer-events: auto;
}
.sl-radial-svg {
  width: 100%;
  height: 100%;
  overflow: visible;
  pointer-events: none;
}
.sl-radial-sector {
  fill: rgba(255, 254, 250, 0.97);
  stroke: #c5d4be;
  stroke-width: 1.25;
  stroke-linejoin: round;
  cursor: pointer;
  pointer-events: auto;
  transform-origin: 120px 120px;
  transition: fill 130ms ease, stroke 130ms ease, transform 140ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-radial-sector.current {
  fill: #eaf2e6;
  stroke: #8bb096;
}
.sl-radial-sector.active {
  fill: var(--green);
  stroke: var(--green);
  transform: scale(1.035);
}
.sl-radial-label {
  position: absolute;
  transform: translate(-50%, -50%);
  display: flex;
  flex-direction: row;
  align-items: baseline;
  justify-content: center;
  gap: 3px;
  color: var(--ink);
  pointer-events: none;
  white-space: nowrap;
  transition: color 130ms ease, transform 130ms ease;
}
.sl-radial-badge {
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}
.sl-radial-name {
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
  color: var(--muted);
}
.sl-radial-label.current .sl-radial-badge,
.sl-radial-label.current .sl-radial-name {
  color: var(--green);
}
.sl-radial-label.active {
  transform: translate(-50%, -50%) scale(1.05);
}
.sl-radial-label.active .sl-radial-badge,
.sl-radial-label.active .sl-radial-name {
  color: #fff;
}

/* Compact Shadowing Record Pill (warm amber matching current theme) */
.sl-record-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: var(--sl-pill-h);
  padding: 0 var(--sl-pill-px);
  border-radius: 999px;
  border: 1.5px solid #e4cfa9;
  background: #fdf8ef;
  color: var(--amber);
  font-size: var(--sl-pill-font);
  font-weight: 600;
  white-space: nowrap;
  transition: all 150ms ease;
  box-shadow: 0 3px 10px rgba(170, 107, 32, 0.1);
}
.sl-record-pill svg {
  width: 16px;
  height: 16px;
}
.sl-record-pill:hover {
  background: #f8efe1;
  border-color: #d8ba84;
  transform: translateY(-1px);
}
.sl-record-pill.recording {
  background: var(--amber);
  border-color: var(--amber);
  color: #fff;
  box-shadow: 0 0 0 4px rgba(170, 107, 32, 0.18), 0 6px 16px -2px rgba(170, 107, 32, 0.36);
  animation: slRecordPulse 1.2s infinite ease-in-out;
}
.density-dense :deep(.sl-drum-shell) {
  height: 64px;
}
.density-dense :deep(.sl-drum-canvas) {
  height: 64px;
}
.density-dense :deep(.sl-throttle-val) {
  font-size: 16px;
  min-width: 36px;
}
@keyframes slRecordPulse {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.03); }
}

/* Recording Mode Panel */
.sl-rec-status-row {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 6px 14px;
  border-radius: 999px;
  background: rgba(253, 248, 239, 0.92);
  border: 1px solid #ead8b8;
  align-self: center;
}
.sl-rec-badge {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  font-weight: 700;
  color: #9e6b21;
}
.sl-rec-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #c84b31;
  box-shadow: 0 0 0 3px rgba(200, 75, 49, 0.22);
  animation: slRecDotPulse 1.1s infinite ease-in-out;
}
@keyframes slRecDotPulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.45; transform: scale(0.82); }
}
.sl-rec-timer {
  font-size: 15px;
  font-weight: 700;
  color: #1f2e28;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.02em;
}
.sl-rec-hint {
  font-size: 12px;
  color: var(--muted);
}
.sl-rec-hint.warn {
  color: #b45309;
  font-weight: 600;
}
.sl-rec-hint.error {
  color: #b91c1c;
  font-weight: 600;
}
.sl-rec-actions-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 28px;
  padding-top: 2px;
}
.sl-rec-mic-btn {
  width: var(--sl-play-size);
  height: var(--sl-play-size);
  border-radius: 50%;
  border: 2px solid rgba(200, 75, 49, 0.32);
  background: linear-gradient(145deg, #d9623b 0%, #b84426 100%);
  color: #fff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow:
    0 0 0 6px rgba(200, 75, 49, 0.14),
    0 12px 26px -6px rgba(184, 68, 38, 0.45);
  animation: slRecMicRipple 1.6s infinite ease-in-out;
  transition: transform 150ms ease, box-shadow 150ms ease;
}
.sl-rec-mic-btn:hover {
  transform: scale(1.04);
}
.sl-rec-mic-btn svg {
  width: var(--sl-play-icon);
  height: var(--sl-play-icon);
}
.sl-rec-mic-btn.countdown {
  background: linear-gradient(145deg, #b8822e 0%, #94631c 100%);
  border-color: rgba(184, 130, 46, 0.35);
  box-shadow: 0 0 0 6px rgba(184, 130, 46, 0.14), 0 10px 22px -6px rgba(148, 99, 28, 0.38);
  animation: none;
  cursor: default;
}
.sl-rec-countdown-num {
  font-size: 28px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}
.sl-rec-dot.countdown {
  background: #b8822e;
  box-shadow: 0 0 0 3px rgba(184, 130, 46, 0.22);
}
@keyframes slRecMicRipple {
  0%, 100% {
    box-shadow: 0 0 0 6px rgba(200, 75, 49, 0.14), 0 12px 26px -6px rgba(184, 68, 38, 0.45);
  }
  50% {
    box-shadow: 0 0 0 12px rgba(200, 75, 49, 0.08), 0 14px 28px -6px rgba(184, 68, 38, 0.5);
  }
}
.sl-rec-side-btn {
  height: var(--sl-pill-h);
  padding: 0 18px;
  border-radius: 999px;
  border: 1.5px solid #d5ddd0;
  background: rgba(255, 254, 250, 0.94);
  color: #36473f;
  font-size: var(--sl-pill-font);
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
  transition: all 150ms ease;
  box-shadow: 0 3px 10px rgba(24, 60, 52, 0.07);
}
.sl-rec-side-btn:hover {
  border-color: #9cb3a4;
  background: #fff;
  transform: translateY(-1px);
}
.sl-rec-side-btn svg {
  width: 15px;
  height: 15px;
}
.sl-disc-mode-pane {
  display: flex;
  flex-direction: column;
  gap: inherit;
}
.sl-disc-swap-enter-active {
  transition:
    opacity 160ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 170ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-disc-swap-leave-active {
  transition:
    opacity 90ms ease,
    transform 90ms ease;
}
.sl-disc-swap-enter-from {
  opacity: 0;
  transform: translateY(6px);
}
.sl-disc-swap-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
.sl-rec-countdown-num {
  display: inline-block;
  animation: slCountdownPop 260ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-loop-badge {
  animation: slLoopBadgePop 150ms cubic-bezier(0.16, 1, 0.3, 1);
}
@keyframes slCountdownPop {
  0% {
    opacity: 0.45;
    transform: scale(1.18);
  }
  100% {
    opacity: 1;
    transform: scale(1);
  }
}
@keyframes slLoopBadgePop {
  0% {
    transform: scale(0.84);
  }
  100% {
    transform: scale(1);
  }
}
@media (prefers-reduced-motion: reduce) {
  .sl-rec-badge,
  .sl-rec-dot,
  .sl-rec-mic-btn,
  .sl-rec-countdown-num,
  .sl-loop-badge {
    animation: none;
  }
  .sl-disc-swap-enter-active,
  .sl-disc-swap-leave-active {
    transition: opacity 110ms ease;
  }
  .sl-disc-swap-enter-from,
  .sl-disc-swap-leave-to {
    transform: none;
  }
}
</style>
