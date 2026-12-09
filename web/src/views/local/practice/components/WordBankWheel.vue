<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { PreviewOption } from '../../../../api/types'

const props = defineProps<{
  open: boolean
  questionNumber: number | null
  x: number
  y: number
  options: PreviewOption[]
  currentValue: string
  usedLabels: Set<string>
}>()

const emit = defineEmits<{
  select: [label: string]
  close: []
}>()

const hoveredLabel = ref<string | null>(null)

const scaleFactor = computed(() => {
  if (typeof window === 'undefined') return 1
  const sx = (window.innerWidth - 40) / 740
  const sy = (window.innerHeight - 40) / 460
  return Math.min(1, Math.max(0.65, sx, sy))
})

const positioned = computed(() => {
  const list = props.options
  const count = list.length
  if (!count) return []
  const innerCount = count === 15 ? 7 : Math.min(7, Math.floor(count / 2))
  const outerCount = count - innerCount
  const s = scaleFactor.value
  const rxIn = 162 * s
  const ryIn = 136 * s
  const rxOut = 296 * s
  const ryOut = 206 * s

  return list.map((opt, idx) => {
    const isOuter = idx >= innerCount
    if (!isOuter) {
      const angle = (idx / Math.max(1, innerCount)) * Math.PI * 2 - Math.PI / 2
      return {
        opt,
        isOuter,
        tx: Math.round(Math.cos(angle) * rxIn),
        ty: Math.round(Math.sin(angle) * ryIn),
      }
    }
    const outerIdx = idx - innerCount
    const angle = (outerIdx / Math.max(1, outerCount)) * Math.PI * 2 - Math.PI / 2 + Math.PI / Math.max(1, outerCount)
    return {
      opt,
      isOuter,
      tx: Math.round(Math.cos(angle) * rxOut),
      ty: Math.round(Math.sin(angle) * ryOut),
    }
  })
})

const centerStyle = computed(() => {
  const vw = typeof window !== 'undefined' ? window.innerWidth : 1280
  const vh = typeof window !== 'undefined' ? window.innerHeight : 800
  const s = scaleFactor.value
  const padX = Math.min(vw / 2 - 10, 365 * s)
  const padY = Math.min(vh / 2 - 10, 228 * s)
  const cx = Math.min(Math.max(props.x, padX), vw - padX)
  const cy = Math.min(Math.max(props.y, padY), vh - padY)
  return { left: `${cx}px`, top: `${cy}px` }
})

const ringStyle = computed(() => {
  const s = scaleFactor.value
  return {
    inner: { width: `${Math.round(324 * s)}px`, height: `${Math.round(272 * s)}px` },
    outer: { width: `${Math.round(592 * s)}px`, height: `${Math.round(412 * s)}px` },
  }
})

function hitTestLabel(clientX: number, clientY: number): string | null {
  const el = document.elementFromPoint(clientX, clientY)
  const node = el?.closest?.('[data-wheel-label]') as HTMLElement | null
  return node?.dataset.wheelLabel || null
}

function onPointerMove(event: PointerEvent) {
  if (!props.open) return
  hoveredLabel.value = hitTestLabel(event.clientX, event.clientY)
}

function onPointerUp(event: PointerEvent) {
  if (!props.open) return
  const label = hitTestLabel(event.clientX, event.clientY) || hoveredLabel.value
  hoveredLabel.value = null
  if (label) {
    emit('select', label)
  } else {
    emit('close')
  }
}

onMounted(() => {
  window.addEventListener('pointermove', onPointerMove, true)
  window.addEventListener('pointerup', onPointerUp, true)
  window.addEventListener('pointercancel', onPointerUp, true)
})

onBeforeUnmount(() => {
  window.removeEventListener('pointermove', onPointerMove, true)
  window.removeEventListener('pointerup', onPointerUp, true)
  window.removeEventListener('pointercancel', onPointerUp, true)
})
</script>

<template>
  <Teleport to="body">
    <Transition name="pop-fade">
      <div
        v-if="open && questionNumber !== null"
      class="word-wheel-backdrop"
      role="dialog"
      aria-modal="true"
      :aria-label="`第 ${questionNumber} 空轮盘选词`"
      @pointerdown.prevent
      @contextmenu.prevent="emit('close')"
    >
      <div class="word-wheel-stage" :style="centerStyle">
        <div class="word-wheel-ring word-wheel-ring-outer" :style="ringStyle.outer" aria-hidden="true"></div>
        <div class="word-wheel-ring word-wheel-ring-inner" :style="ringStyle.inner" aria-hidden="true"></div>
        <div class="word-wheel-hub">
          <strong>第 {{ questionNumber }} 空</strong>
          <span v-if="hoveredLabel">松手填入 {{ hoveredLabel }}</span>
          <span v-else-if="currentValue">当前 {{ currentValue }}</span>
          <span v-else>滑动松手选词</span>
        </div>
        <div
          v-for="item in positioned"
          :key="item.opt.label"
          :data-wheel-label="item.opt.label"
          class="word-wheel-node"
          :class="{
            selected: currentValue === item.opt.label,
            hovered: hoveredLabel === item.opt.label,
            used: usedLabels.has(item.opt.label) && currentValue !== item.opt.label,
          }"
          :style="{ transform: `translate(calc(-50% + ${item.tx}px), calc(-50% + ${item.ty}px))` }"
        >
          <strong>{{ item.opt.label }}</strong>
          <span>{{ item.opt.content }}</span>
        </div>
      </div>
    </div>
    </Transition>
  </Teleport>
</template>
