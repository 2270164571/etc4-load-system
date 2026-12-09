import { computed, onBeforeUnmount, onMounted, ref, type Ref } from 'vue'
import type { ArcSlotLayout, ControlsDensity, OrbitGeometry } from '../types'

/**
 * 标题、波纹图案与音乐控件整体的水平中心位置比例（相对于舞台总宽度 w）。
 * - 0.50 = 宽度正中间
 * - 0.47 = 正中心向左偏移 3%（默认）
 */
export const ACOUSTIC_COLUMN_CENTER_RATIO = 0.47

/**
 * 音乐控件在下方可用垂直空间内的位置比例（0 贴近句卡，1 贴近底部安全边距）。
 */
export const CONTROLS_LOWER_VERTICAL_RATIO = 0.80

/**
 * 音乐控件宽度缩放系数（1.0 为基准，1.2 为加宽 20%）。
 */
export const CONTROLS_WIDTH_SCALE = 1.2

const BASE_OFFSETS = [
  { offset: -3, rRatio: -0.96, enSize: 14, opacity: 0.2 },
  { offset: -2, rRatio: -0.72, enSize: 16, opacity: 0.4 },
  { offset: -1, rRatio: -0.41, enSize: 19.5, opacity: 0.72 },
  { offset: 1, rRatio: 0.41, enSize: 19.5, opacity: 0.72 },
  { offset: 2, rRatio: 0.72, enSize: 16, opacity: 0.4 },
  { offset: 3, rRatio: 0.96, enSize: 14, opacity: 0.2 },
]

export function useOrbitGeometry(
  stageRef: Ref<HTMLElement | null>,
  capsuleHeightRef?: Ref<number>,
) {
  const width = ref(1200)
  const height = ref(720)
  let observer: ResizeObserver | null = null

  function measure() {
    const el = stageRef.value
    if (!el) return
    width.value = el.clientWidth || 1200
    height.value = el.clientHeight || 720
  }

  onMounted(() => {
    measure()
    if (typeof ResizeObserver !== 'undefined' && stageRef.value) {
      observer = new ResizeObserver(measure)
      observer.observe(stageRef.value)
    }
    window.addEventListener('resize', measure)
  })

  onBeforeUnmount(() => {
    observer?.disconnect()
    window.removeEventListener('resize', measure)
  })

  const geometry = computed<OrbitGeometry>(() => {
    const w = width.value
    const h = height.value
    const isCompact = w < 860
    const isNarrow = w < 1040
    const sidebarWidth = 0

    const contentLeft = isCompact ? 16 : 24
    const cy = Math.round(h * (h < 660 ? 0.48 : 0.5))
    const cx = w

    // Right semicircle wheel: keep consistent arc curvature across 4:3, 16:10, and 16:9
    const outerRadius = isCompact
      ? Math.round(Math.max(220, Math.min(h * 0.48, w * 0.36)))
      : Math.round(Math.max(290, Math.min(h * 0.535, w * 0.37, 600)))
    const innerRadius = Math.round(outerRadius * 0.9)
    const wheelLeftEdge = cx - outerRadius

    // Zone B Header anchor
    const zoneBLeft = contentLeft
    const availableLeftSpan = Math.max(320, wheelLeftEdge - zoneBLeft - 24)
    const zoneBWidth = isCompact
      ? Math.max(280, w - zoneBLeft - 16)
      : Math.round(Math.max(380, Math.min(520, availableLeftSpan)))

    // Measured center capsule height protects upper waveform & lower controls from overlap
    const defaultCapsuleH = h < 660 ? 94 : 112
    const rawCapsuleH = capsuleHeightRef?.value || defaultCapsuleH
    const capsuleHalfH = Math.ceil(Math.max(84, rawCapsuleH) / 2)

    // Responsive density for ControlDisc (native flex/grid sizing instead of CSS transform scaling)
    const willWrapControls = w < 680
    let controlsDensity: ControlsDensity = 'spacious'
    let controlsTargetHeight = 252
    if (isCompact || w < 960 || h < 650) {
      controlsDensity = 'dense'
      controlsTargetHeight = willWrapControls ? 216 : 186
    } else if (w < 1340 || h < 820) {
      controlsDensity = 'regular'
      controlsTargetHeight = 218
    }

    // Vertical placement for lower audio controls with guaranteed bottom & capsule clearance
    const minGapBelowCapsule = h < 660 ? 24 : 44
    const minLowerTop = cy + capsuleHalfH + minGapBelowCapsule
    const bottomSafePad = Math.max(10, Math.min(36, Math.round(h * 0.03)))
    const maxLowerTop = Math.max(minLowerTop, h - controlsTargetHeight - bottomSafePad)
    const freeLower = Math.max(0, h - minLowerTop - controlsTargetHeight - bottomSafePad)
    const lowerTop = Math.min(
      maxLowerTop,
      Math.round(minLowerTop + freeLower * CONTROLS_LOWER_VERTICAL_RATIO),
    )

    // Left acoustic column horizontal sizing bounded by the closest semicircle arc point along ControlDisc
    const lowerTopDy = Math.max(0, lowerTop - cy)
    const lowerMidDy = Math.max(0, lowerTop + controlsTargetHeight * 0.46 - cy)
    const lowerArcDy = Math.min(outerRadius * 0.85, Math.min(lowerTopDy, lowerMidDy))
    const lowerWheelLeft = cx - Math.sqrt(Math.max(0, outerRadius * outerRadius - lowerArcDy * lowerArcDy))

    // Keep ControlDisc strictly inside [sideMargin, rightControlLimit] so it never overlaps right-side arc sentences
    const idealCenterX = Math.round(w * ACOUSTIC_COLUMN_CENTER_RATIO)
    const rightControlGap = isCompact ? 16 : 24
    const sideMargin = isCompact ? 16 : Math.round(Math.max(24, Math.min(80, w * 0.04)))
    const rightControlLimit =
      w < 600
        ? w - sideMargin
        : Math.min(w - sideMargin, Math.round(lowerWheelLeft - rightControlGap))
    const availControlsSpan = Math.max(260, rightControlLimit - sideMargin)
    const maxDesktopControlsW = Math.round(820 * CONTROLS_WIDTH_SCALE)
    const controlsWidth = Math.max(260, Math.min(maxDesktopControlsW, availControlsSpan))
    const minControlsLeft = sideMargin
    const maxControlsLeft = Math.max(minControlsLeft, rightControlLimit - controlsWidth)
    const controlsLeft = Math.round(
      Math.max(minControlsLeft, Math.min(maxControlsLeft, idealCenterX - controlsWidth / 2)),
    )
    const controlsCenterX = Math.round(controlsLeft + controlsWidth / 2)
    const controlsScale = 1

    // Upper Waveform: coaxial with controlsCenterX, positioned cleanly between header and capsule
    const upperStart = h < 660 ? 48 : 54
    const upperGapAboveCapsule = h < 660 ? 12 : 20
    const upperEnd = Math.max(upperStart + 96, cy - capsuleHalfH - upperGapAboveCapsule)
    const upperAvail = upperEnd - upperStart
    const waveformHeight = Math.min(246, Math.max(96, Math.round(upperAvail * 0.84)))
    const waveformTop = upperStart + Math.round((upperAvail - waveformHeight) / 2)

    const waveCenterDy = Math.min(outerRadius * 0.85, Math.max(0, cy - (waveformTop + waveformHeight / 2)))
    const upperWheelLeft = cx - Math.sqrt(Math.max(0, outerRadius * outerRadius - waveCenterDy * waveCenterDy))
    const minWaveSideMargin = waveformTop < 70 ? 78 : isCompact ? 16 : 24
    const maxHalfWaveW = Math.max(
      110,
      Math.min(controlsCenterX - minWaveSideMargin, w - minWaveSideMargin - controlsCenterX),
    )
    const maxWaveByStage = maxHalfWaveW * 2
    const symWaveAvail = Math.round(2 * (upperWheelLeft - controlsCenterX - 20))
    const maxWaveSpan = isCompact
      ? maxWaveByStage
      : Math.min(maxWaveByStage, Math.max(260, symWaveAvail))
    const waveformWidth = Math.round(
      Math.min(640, Math.max(260, Math.round(controlsWidth * 0.8)), maxWaveSpan),
    )
    const waveformLeft = Math.round(controlsCenterX - waveformWidth / 2)

    // Separated Current Sentence Capsule (Layer 6A) + Learning Progress Card (Layer 6B)
    const rightMargin = isCompact ? 14 : 26
    const progressCardWidth = isCompact ? 98 : w < 1180 ? 116 : 136
    const cardGap = isCompact ? 10 : 18
    const progressCardLeft = Math.max(zoneBLeft + 240, w - rightMargin - progressCardWidth)

    const idealCapsuleLeft = isCompact
      ? zoneBLeft + 22
      : Math.max(
          zoneBLeft + 90,
          Math.round(controlsLeft + controlsWidth * 0.24),
          Math.round(progressCardLeft - cardGap - 1160),
        )
    const minCapsuleW = isCompact ? 200 : 320
    const capsuleLeft = Math.min(idealCapsuleLeft, progressCardLeft - cardGap - minCapsuleW)
    const capsuleWidth = Math.max(minCapsuleW, progressCardLeft - cardGap - capsuleLeft)
    const capsuleFontSize = Math.round(
      Math.max(17, Math.min(26, Math.min(w * 0.0145, h * 0.028))),
    )

    // Circle equation for the 6 non-current sentences along the right semicircle arc
    const maxArcVertical = Math.max(140, Math.min(outerRadius * 0.86, cy - 24))
    const slotTextScale = Math.max(0.78, Math.min(1.04, outerRadius / 560))
    const arcSlots: ArcSlotLayout[] =
      w < 600
        ? []
        : BASE_OFFSETS.map((slot) => {
      const dy = Math.round(maxArcVertical * slot.rRatio)
      const y = cy + dy
      const dx = Math.sqrt(Math.max(0, outerRadius * outerRadius - dy * dy))
      const x = Math.round(cx - dx + (isCompact ? 12 : 18))
      const slotWidth = Math.max(150, w - x - rightMargin)
      const enSize = Math.round(slot.enSize * slotTextScale * 10) / 10
      return {
        offset: slot.offset,
        y,
        x,
        width: slotWidth,
        enSize,
        zhSize: Math.max(11, Math.round((enSize - 5.5) * 10) / 10),
        opacity: slot.opacity,
      }
    })

    return {
      width: w,
      height: h,
      isCompact,
      isNarrow,
      sidebarWidth,
      cx,
      cy,
      outerRadius,
      innerRadius,
      zoneBLeft,
      zoneBWidth,
      controlsLeft,
      controlsWidth,
      controlsScale,
      controlsCenterX,
      controlsDensity,
      controlsTargetHeight,
      waveformLeft,
      waveformWidth,
      waveformTop,
      waveformHeight,
      capsuleLeft,
      capsuleWidth,
      capsuleFontSize,
      progressCardLeft,
      progressCardWidth,
      lowerTop,
      arcSlots,
    }
  })

  return { geometry }
}
