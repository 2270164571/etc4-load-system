<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import type { OrbitGeometry, SpeechSentence } from '../types'

const props = defineProps<{
  geometry: OrbitGeometry
  items: Array<{ sentence: SpeechSentence; originalIndex: number }>
  activeIndex: number
  zhHidden: boolean
  fullArticleOpen?: boolean
}>()

const emit = defineEmits<{
  select: [originalIndex: number]
  step: [delta: number]
}>()

const STEP_PX = 34
const isDragging = ref(false)
let activePointerId: number | null = null
let dragStartY = 0
let lastStepY = 0
let didDrag = false
let prevBodyUserSelect = ''
let prevBodyWebkitUserSelect = ''

function preventSelect(ev: Event) {
  ev.preventDefault()
}

function restoreSelectionAndListeners() {
  window.removeEventListener('pointermove', onWindowPointerMove)
  window.removeEventListener('pointerup', onWindowPointerUp)
  window.removeEventListener('pointercancel', onWindowPointerUp)
  window.removeEventListener('selectstart', preventSelect)
  if (typeof document !== 'undefined') {
    document.body.style.userSelect = prevBodyUserSelect
    ;(document.body.style as unknown as Record<string, string>).webkitUserSelect = prevBodyWebkitUserSelect
  }
}

function onOrbitPointerDown(ev: PointerEvent) {
  if (ev.pointerType === 'mouse' && ev.button !== 0) return
  ev.preventDefault()
  activePointerId = ev.pointerId
  dragStartY = ev.clientY
  lastStepY = ev.clientY
  didDrag = false
  isDragging.value = true

  if (typeof document !== 'undefined') {
    prevBodyUserSelect = document.body.style.userSelect
    prevBodyWebkitUserSelect = (document.body.style as unknown as Record<string, string>).webkitUserSelect || ''
    document.body.style.userSelect = 'none'
    ;(document.body.style as unknown as Record<string, string>).webkitUserSelect = 'none'
  }

  window.addEventListener('pointermove', onWindowPointerMove)
  window.addEventListener('pointerup', onWindowPointerUp)
  window.addEventListener('pointercancel', onWindowPointerUp)
  window.addEventListener('selectstart', preventSelect)
}

function onWindowPointerMove(ev: PointerEvent) {
  if (activePointerId !== ev.pointerId) return
  if (!didDrag && Math.abs(ev.clientY - dragStartY) >= 6) {
    didDrag = true
  }
  let diff = ev.clientY - lastStepY
  while (Math.abs(diff) >= STEP_PX) {
    if (diff < 0) {
      emit('step', 1)
      lastStepY -= STEP_PX
      diff += STEP_PX
    } else {
      emit('step', -1)
      lastStepY += STEP_PX
      diff -= STEP_PX
    }
  }
}

function onWindowPointerUp(ev: PointerEvent) {
  if (activePointerId !== ev.pointerId) return
  activePointerId = null
  isDragging.value = false
  restoreSelectionAndListeners()
  window.setTimeout(() => {
    didDrag = false
  }, 0)
}

function handleArcItemClick(originalIndex: number) {
  if (didDrag) {
    didDrag = false
    return
  }
  emit('select', originalIndex)
}

onBeforeUnmount(() => {
  restoreSelectionAndListeners()
})

const activeListPos = computed(() => {
  const found = props.items.findIndex((i) => i.originalIndex === props.activeIndex)
  return found >= 0 ? found : 0
})

const outerPanelStyle = computed(() => {
  const { cx, cy, outerRadius } = props.geometry
  const rx = outerRadius
  const ry = Math.round(outerRadius * 1.08)
  return {
    left: `${cx - rx}px`,
    top: `${cy - ry}px`,
    width: `${rx * 2}px`,
    height: `${ry * 2}px`,
  }
})

const innerDashedStyle = computed(() => {
  const { cx, cy, innerRadius } = props.geometry
  const d = innerRadius * 2
  return {
    left: `${cx - innerRadius}px`,
    top: `${cy - innerRadius}px`,
    width: `${d}px`,
    height: `${d}px`,
  }
})

const renderedSlots = computed(() => {
  const list = props.items
  if (!list.length) return []
  if (list.length <= 1 && !props.fullArticleOpen) return []
  const centerPos = activeListPos.value

  const baseSlots = [...props.geometry.arcSlots]
  if (props.fullArticleOpen && props.geometry.width >= 600) {
    const { cx, cy, outerRadius, isCompact, width: stageW } = props.geometry
    const rightMargin = isCompact ? 14 : 26
    const x = Math.round(cx - outerRadius + (isCompact ? 12 : 18))
    const slotWidth = Math.max(150, stageW - x - rightMargin)
    const slotTextScale = Math.max(0.78, Math.min(1.04, outerRadius / 560))
    const enSize = Math.round(19.5 * slotTextScale * 10) / 10
    baseSlots.push({
      offset: 0,
      y: cy,
      x,
      width: slotWidth,
      enSize,
      zhSize: Math.max(11, Math.round((enSize - 5.5) * 10) / 10),
      opacity: 0.92,
    })
    baseSlots.sort((a, b) => a.offset - b.offset)
  }

  return baseSlots
    .map((slot) => {
      const targetPos = centerPos + slot.offset
      if (targetPos < 0 || targetPos >= list.length) return null
      const item = list[targetPos]
      return {
        ...slot,
        item,
      }
    })
    .filter((v): v is NonNullable<typeof v> => v !== null)
})
</script>

<template>
  <!-- Layer 2: Right Semicircular Wheel Panel & Inner Concentric Dashed Circle -->
  <div
    class="sl-semicircle-panel"
    :class="{ dragging: isDragging }"
    :style="outerPanelStyle"
    aria-hidden="true"
    @pointerdown="onOrbitPointerDown"
  />
  <div class="sl-semicircle-dashed" :style="innerDashedStyle" aria-hidden="true" />

  <!-- Layer 5: 6 Non-Current Sentences along the Arc -->
  <TransitionGroup
    name="sl-arc-slot"
    tag="section"
    class="sl-arc-layer"
    :class="{ dragging: isDragging }"
    aria-label="上下文句子轮盘"
  >
    <button
      v-for="slot in renderedSlots"
      :key="slot.item.sentence.id"
      type="button"
      class="sl-arc-item"
      :style="{
        top: `${slot.y}px`,
        left: `${slot.x}px`,
        width: `${slot.width}px`,
        opacity: slot.opacity,
      }"
      title="点击切换或上下拖动轮盘切换句子"
      @pointerdown="onOrbitPointerDown"
      @click="handleArcItemClick(slot.item.originalIndex)"
    >
      <span class="sl-arc-dot" aria-hidden="true" />
      <span class="sl-arc-text">
        <span class="sl-arc-en" :style="{ fontSize: `${slot.enSize}px` }">
          {{ slot.item.sentence.en }}
        </span>
        <span
          v-if="!zhHidden && slot.item.sentence.zh"
          class="sl-arc-zh"
          :style="{ fontSize: `${slot.zhSize}px` }"
        >
          {{ slot.item.sentence.zh }}
        </span>
      </span>
    </button>
  </TransitionGroup>
</template>

<style scoped>
.sl-semicircle-panel {
  position: absolute;
  border-radius: 50%;
  background: linear-gradient(135deg, rgba(255, 254, 250, 0.94) 0%, rgba(242, 245, 237, 0.88) 100%);
  border: 1.5px solid #c5d4be;
  box-shadow: inset 18px 0 42px rgba(24, 60, 52, 0.035);
  z-index: 2;
  pointer-events: auto;
  cursor: grab;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
}
.sl-semicircle-panel.dragging {
  cursor: grabbing;
}
.sl-semicircle-dashed {
  position: absolute;
  border-radius: 50%;
  border: 1.5px dashed #cad5c3;
  z-index: 2;
  pointer-events: none;
}
.sl-arc-layer {
  position: absolute;
  inset: 0;
  z-index: 4;
  pointer-events: none;
  user-select: none;
  -webkit-user-select: none;
}
.sl-arc-layer.dragging .sl-arc-item {
  cursor: grabbing;
}
.sl-arc-item {
  position: absolute;
  transform: translateY(-50%);
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: flex-start;
  gap: 11px;
  text-align: left;
  border: 0;
  background: transparent;
  padding: 4px 8px 4px 4px;
  border-radius: 10px;
  cursor: pointer;
  pointer-events: auto;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
  transition:
    top 320ms cubic-bezier(0.16, 1, 0.3, 1),
    left 320ms cubic-bezier(0.16, 1, 0.3, 1),
    width 320ms cubic-bezier(0.16, 1, 0.3, 1),
    opacity 240ms ease,
    transform 320ms cubic-bezier(0.16, 1, 0.3, 1),
    background-color 160ms ease;
}
.sl-arc-slot-enter-active {
  transition:
    opacity 240ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 280ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-arc-slot-leave-active {
  transition:
    opacity 150ms ease,
    transform 180ms ease;
  pointer-events: none;
}
.sl-arc-slot-enter-from {
  opacity: 0 !important;
  transform: translateY(-50%) scale(0.95);
}
.sl-arc-slot-leave-to {
  opacity: 0 !important;
  transform: translateY(-50%) scale(0.95);
}
@media (prefers-reduced-motion: reduce) {
  .sl-arc-item {
    transition: opacity 160ms ease, background-color 160ms ease;
  }
  .sl-arc-slot-enter-active,
  .sl-arc-slot-leave-active {
    transition: opacity 140ms ease;
  }
  .sl-arc-slot-enter-from,
  .sl-arc-slot-leave-to {
    transform: translateY(-50%);
  }
}
.sl-arc-item:hover {
  opacity: 0.96 !important;
  background: rgba(237, 242, 230, 0.65);
}
.sl-arc-dot {
  flex-shrink: 0;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: rgba(94, 113, 103, 0.55);
  transition: background-color 160ms ease, transform 160ms ease, box-shadow 160ms ease;
}
.sl-arc-item:hover .sl-arc-dot {
  background: var(--green);
  transform: scale(1.18);
  box-shadow: 0 0 0 3px rgba(35, 91, 75, 0.14);
}
.sl-arc-text {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}
.sl-arc-en {
  font-family: Georgia, 'Times New Roman', serif;
  font-weight: 500;
  color: var(--ink);
  line-height: 1.28;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}
.sl-arc-zh {
  margin-top: 3px;
  color: var(--muted);
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 100%;
}
</style>
