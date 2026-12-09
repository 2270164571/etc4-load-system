<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { AttemptHistoryItem, OrbitGeometry, PendingDraftRecord, SpeechSentence } from '../types'

const props = defineProps<{
  open: boolean
  geometry: OrbitGeometry
  leftCardOpen?: boolean
  sentence: SpeechSentence | null
  sentenceIndex: number
  pendingAudioUrl: string | null
  pendingForCurrent: boolean
  pendingDraft: PendingDraftRecord | null
  evaluating?: boolean
}>()

defineEmits<{
  close: []
  savePendingAudio: []
  dismissPendingAudio: []
}>()

const records = computed<AttemptHistoryItem[]>(() => {
  const sent = props.sentence
  const saved: AttemptHistoryItem[] = []
  if (sent) {
    if (sent.history && sent.history.length > 0) {
      saved.push(...sent.history)
    } else if (sent.lastReport && sent.hasSavedAudio) {
      saved.push({
        id: `persisted-${sent.lastReport.timestamp}`,
        report: sent.lastReport,
        audioUrl: sent.savedAudioUrl,
        isSavedAudio: sent.hasSavedAudio,
      })
    }
  }
  if (props.pendingDraft && sent && props.pendingDraft.sentenceId === sent.id) {
    return [
      {
        id: props.pendingDraft.id,
        report: props.pendingDraft.report,
        audioUrl: props.pendingDraft.audioUrl,
        isSavedAudio: false,
        isDraft: true,
      },
      ...saved,
    ]
  }
  return saved
})

const savedCount = computed(() => records.value.filter((item) => !item.isDraft).length)

const selectedId = ref<string>('')

watch(
  () => [props.sentence?.id, records.value.length, records.value[0]?.id] as const,
  () => {
    const first = records.value[0]
    if (!first) {
      selectedId.value = ''
      return
    }
    if (!records.value.some((r) => r.id === selectedId.value)) {
      selectedId.value = first.id
    } else if (records.value[0] && selectedId.value !== records.value[0].id) {
      // Auto-focus newest attempt when a fresh evaluation arrives
      selectedId.value = records.value[0].id
    }
  },
  { immediate: true },
)

const selectedRecord = computed<AttemptHistoryItem | null>(() => {
  if (!records.value.length) return null
  return records.value.find((r) => r.id === selectedId.value) ?? records.value[0]
})

const isPendingSelected = computed(() =>
  Boolean(
    selectedRecord.value &&
      (selectedRecord.value.isDraft ||
        (props.pendingForCurrent &&
          props.pendingAudioUrl &&
          selectedRecord.value.id === records.value[0]?.id &&
          !selectedRecord.value.isSavedAudio)),
  ),
)

const playableUrl = computed(() => {
  if (!selectedRecord.value) return null
  if (selectedRecord.value.audioUrl) return selectedRecord.value.audioUrl
  if (isPendingSelected.value && props.pendingAudioUrl) return props.pendingAudioUrl
  if (selectedRecord.value.isSavedAudio && props.sentence?.savedAudioUrl) {
    return props.sentence.savedAudioUrl
  }
  return null
})

// ---- Card Audio Player ----
const audioPlaying = ref(false)
const audioCurrent = ref(0)
const audioDuration = ref(0)
let audioEl: HTMLAudioElement | null = null
let audioRaf: number | null = null

function stopCardAudio() {
  if (audioRaf !== null) {
    cancelAnimationFrame(audioRaf)
    audioRaf = null
  }
  if (audioEl) {
    audioEl.pause()
    audioEl.src = ''
    audioEl = null
  }
  audioPlaying.value = false
  audioCurrent.value = 0
  audioDuration.value = 0
}

function startAudioProgressLoop() {
  const step = () => {
    if (!audioEl || !audioPlaying.value) return
    audioCurrent.value = audioEl.currentTime || 0
    if (Number.isFinite(audioEl.duration) && audioEl.duration > 0) {
      audioDuration.value = audioEl.duration
    }
    audioRaf = requestAnimationFrame(step)
  }
  audioRaf = requestAnimationFrame(step)
}

function togglePlaySelectedAudio() {
  const url = playableUrl.value
  if (!url) return

  if (audioEl && audioPlaying.value) {
    audioEl.pause()
    audioPlaying.value = false
    if (audioRaf !== null) {
      cancelAnimationFrame(audioRaf)
      audioRaf = null
    }
    return
  }

  if (audioEl && !audioPlaying.value && audioEl.src) {
    audioPlaying.value = true
    startAudioProgressLoop()
    audioEl.play().catch(() => stopCardAudio())
    return
  }

  stopCardAudio()
  const el = new Audio(url)
  audioEl = el
  el.onloadedmetadata = () => {
    if (Number.isFinite(el.duration) && el.duration > 0) {
      audioDuration.value = el.duration
    }
  }
  el.onended = () => {
    audioPlaying.value = false
    audioCurrent.value = audioDuration.value
    if (audioRaf !== null) {
      cancelAnimationFrame(audioRaf)
      audioRaf = null
    }
  }
  el.onerror = () => stopCardAudio()
  audioPlaying.value = true
  startAudioProgressLoop()
  el.play().catch(() => stopCardAudio())
}

function seekAudio(ev: MouseEvent) {
  if (!audioEl || !Number.isFinite(audioEl.duration) || audioEl.duration <= 0) return
  const rect = (ev.currentTarget as HTMLElement).getBoundingClientRect()
  if (!rect.width) return
  const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / rect.width))
  audioEl.currentTime = ratio * audioEl.duration
  audioCurrent.value = audioEl.currentTime
}

watch(
  () => [props.open, props.sentence?.id, selectedId.value],
  () => {
    stopCardAudio()
  },
)

onBeforeUnmount(stopCardAudio)

const audioProgressPct = computed(() => {
  if (!audioDuration.value || audioDuration.value <= 0) return '0%'
  return `${Math.min(100, (audioCurrent.value / audioDuration.value) * 100).toFixed(1)}%`
})

function formatSec(sec: number): string {
  const safe = Math.max(0, Math.floor(sec))
  const m = Math.floor(safe / 60)
  const s = safe % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

function formatTime(ts: number): string {
  const date = new Date(ts)
  if (Number.isNaN(date.getTime())) return '刚刚'
  const hh = String(date.getHours()).padStart(2, '0')
  const mm = String(date.getMinutes()).padStart(2, '0')
  return `${hh}:${mm}`
}

function scoreTone(score: number): 'good' | 'mid' | 'low' {
  if (score >= 82) return 'good'
  if (score >= 68) return 'mid'
  return 'low'
}

const cardLayout = computed(() => {
  const g = props.geometry
  const top = 68
  const leftMargin = g.isNarrow ? 16 : 24
  const shortStage = g.cy < 350 || g.isCompact
  const lowerClearance = Math.max(top + 220, g.lowerTop - 16)
  const maxBottom = shortStage
    ? Math.max(top + 260, g.height - 22)
    : Math.min(g.height - 22, lowerClearance)
  const maxHeight = Math.min(480, Math.max(220, maxBottom - top))
  const minHeight = Math.min(340, maxHeight)

  if (props.leftCardOpen) {
    const leftCardLeft = Math.max(6, leftMargin - 10)
    const leftCardW = Math.min(380, Math.max(270, g.width * 0.22))
    const minLeft = Math.round(leftCardLeft + leftCardW + 16)
    const rightMargin = leftMargin
    const maxAvailW = Math.max(260, g.width - minLeft - rightMargin)
    const width = Math.min(g.isCompact ? 420 : 640, maxAvailW)
    const left = Math.max(minLeft, Math.round(g.width - rightMargin - width))
    return {
      stacked: width < 520,
      style: {
        top: `${top}px`,
        left: `${left}px`,
        width: `${width}px`,
        maxHeight: `${maxHeight}px`,
        minHeight: `${minHeight}px`,
      },
    }
  }

  if (g.isCompact) {
    const width = Math.min(420, Math.max(260, g.width - leftMargin * 2))
    return {
      stacked: width < 520,
      style: {
        top: `${top}px`,
        left: `${leftMargin}px`,
        width: `${width}px`,
        maxHeight: `${maxHeight}px`,
        minHeight: `${minHeight}px`,
      },
    }
  }

  const maxRight = Math.min(g.waveformLeft, g.capsuleLeft) - 22
  const availW = Math.max(300, maxRight - leftMargin)
  const width = Math.min(640, Math.min(g.width - leftMargin * 2, availW))
  return {
    stacked: width < 520,
    style: {
      top: `${top}px`,
      left: `${leftMargin}px`,
      width: `${width}px`,
      maxHeight: `${maxHeight}px`,
      minHeight: `${minHeight}px`,
    },
  }
})

const flaggedDiffs = computed(() => {
  const diffs = selectedRecord.value?.report.wordDiffs ?? []
  return diffs.filter((d) => d.status !== 'ok').slice(0, 8)
})
</script>

<template>
  <Transition name="sl-hc-float" mode="out-in">
    <aside
      v-if="open"
      :key="leftCardOpen ? 'right' : 'left'"
      class="sl-history-card"
      :class="{ stacked: cardLayout.stacked }"
      :style="cardLayout.style"
      role="region"
      aria-label="跟读历史记录与评语"
      @click.stop
      @wheel.stop
    >
    <!-- Header -->
    <header class="sl-hc-head">
      <div class="sl-hc-title-wrap">
        <span class="sl-hc-dot" aria-hidden="true" />
        <h3 class="sl-hc-title">跟读评语与历史</h3>
        <span class="sl-hc-sub">第 {{ sentenceIndex + 1 }} 句 · {{ records.length }} 条记录</span>
      </div>
      <div class="sl-hc-head-actions">
        <span
          v-if="sentence?.bestScore !== null && sentence?.bestScore !== undefined"
          class="sl-hc-best"
        >
          最佳 {{ sentence.bestScore }}
        </span>
        <button
          type="button"
          class="sl-hc-close"
          aria-label="关闭跟读记录卡片"
          title="关闭"
          @click="$emit('close')"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M18 6 6 18M6 6l12 12" />
          </svg>
        </button>
      </div>
    </header>

    <!-- Evaluating Loading State / Empty / Body -->
    <Transition name="sl-hc-state" mode="out-in">
      <div v-if="evaluating" key="loading" class="sl-hc-loading" role="status" aria-live="polite">
        <div class="sl-hc-spinner" aria-hidden="true" />
        <p class="sl-hc-loading-title">正在识别语音并生成跟读评分…</p>
        <p class="sl-hc-loading-tip">请稍候，完成后将展示草稿评分与回放。</p>
      </div>

      <!-- Empty State -->
      <div v-else-if="!records.length" key="empty" class="sl-hc-empty">
        <div class="sl-hc-empty-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
            <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
            <line x1="12" y1="19" x2="12" y2="22" />
          </svg>
        </div>
        <p class="sl-hc-empty-title">本句暂无跟读尝试记录</p>
        <p class="sl-hc-empty-tip">点击左下角「跟读 (R)」开始录音，完成后将在此展示评语与回放。</p>
      </div>

      <!-- Body: Two-Column Split (Left: History List | Right: Audio Player + Scores + Review) -->
      <div v-else key="body" class="sl-hc-body">
      <!-- Left Pane: Attempt History List -->
      <section class="sl-hc-sidebar" aria-label="尝试历史列表">
        <div class="sl-hc-side-label">
          <span>尝试记录</span>
          <span class="sl-hc-side-count">{{ records.length }}</span>
        </div>
        <div class="sl-hc-list" role="listbox">
          <button
            v-for="(item, idx) in records"
            :key="item.id"
            type="button"
            role="option"
            class="sl-hc-row"
            :class="{ active: selectedRecord?.id === item.id }"
            :aria-selected="selectedRecord?.id === item.id"
            @click="selectedId = item.id"
          >
            <div class="sl-hc-row-top">
              <span v-if="item.isDraft" class="sl-hc-attempt-idx sl-hc-draft-label">草稿</span>
              <span v-else class="sl-hc-attempt-idx">
                第 {{ savedCount - (records[0]?.isDraft ? idx - 1 : idx) }} 次
              </span>
              <span class="sl-hc-row-score" :class="scoreTone(item.report.total)">
                {{ item.report.total }} 分
              </span>
            </div>
            <div class="sl-hc-row-bottom">
              <span class="sl-hc-row-meta">{{ formatTime(item.report.timestamp) }}</span>
              <span v-if="item.isDraft" class="sl-hc-tag-draft">未保存草稿</span>
              <span v-else-if="item.isSavedAudio" class="sl-hc-tag-saved">已保存</span>
              <span v-else-if="item.audioUrl" class="sl-hc-tag-audio" title="可回放录音">
                <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M8 5v14l11-7z" />
                </svg>
                <span>可回放</span>
              </span>
              <span v-else class="sl-hc-no-audio">仅评分</span>
            </div>
          </button>
        </div>
      </section>

      <!-- Right Pane: Selected Record Audio Player + Breakdown + Advice -->
      <section v-if="selectedRecord" class="sl-hc-detail" aria-label="选中记录详情">
        <div v-if="isPendingSelected" class="sl-hc-draft-prompt" role="status">
          <span class="sl-hc-draft-prompt-text">当前为跟读草稿，是否保存本次记录与录音？</span>
          <div class="sl-hc-draft-prompt-actions">
            <button type="button" class="sl-hc-draft-save" @click="$emit('savePendingAudio')">保存记录</button>
            <button type="button" class="sl-hc-draft-discard" @click="$emit('dismissPendingAudio')">不保存</button>
          </div>
        </div>

        <!-- Audio Player Inside Card -->
        <div class="sl-hc-player">
          <button
            type="button"
            class="sl-hc-play-btn"
            :disabled="!playableUrl"
            :title="playableUrl ? (audioPlaying ? '暂停录音回放' : '播放该次跟读录音') : '本次历史记录暂无保留音频'"
            @click="togglePlaySelectedAudio"
          >
            <svg v-if="audioPlaying" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M6 5h4v14H6zm8 0h4v14h-4z" />
            </svg>
            <svg v-else viewBox="0 0 24 24" fill="currentColor" style="margin-left: 2px;" aria-hidden="true">
              <path d="M8 5v14l11-7z" />
            </svg>
          </button>

          <div class="sl-hc-player-track-wrap">
            <div class="sl-hc-player-bar" @click="seekAudio">
              <div class="sl-hc-player-fill" :style="{ width: audioProgressPct }" />
            </div>
            <div class="sl-hc-player-meta">
              <span>{{ playableUrl ? formatSec(audioCurrent) : '--:--' }}</span>
              <div v-if="isPendingSelected" class="sl-hc-save-inline">
                <button type="button" class="sl-hc-save-btn" @click="$emit('savePendingAudio')">保存录音</button>
                <button type="button" class="sl-hc-ignore-btn" @click="$emit('dismissPendingAudio')">忽略</button>
              </div>
              <span v-else-if="selectedRecord.isSavedAudio" class="sl-hc-saved-hint">已存音频</span>
              <span>{{ audioDuration > 0 ? formatSec(audioDuration) : (playableUrl ? '点击播放录音' : '无音频') }}</span>
            </div>
          </div>
        </div>

        <!-- Dimension Scores -->
        <div class="sl-hc-metrics">
          <div class="sl-hc-metric total">
            <span>总分</span>
            <strong>{{ selectedRecord.report.total }}</strong>
          </div>
          <div class="sl-hc-metric">
            <span>准确度</span>
            <strong>{{ selectedRecord.report.accuracy }}</strong>
          </div>
          <div class="sl-hc-metric">
            <span>流利度</span>
            <strong>{{ selectedRecord.report.fluency }}</strong>
          </div>
          <div class="sl-hc-metric">
            <span>饱满度</span>
            <strong>{{ selectedRecord.report.volume }}</strong>
          </div>
        </div>

        <!-- Review / Advice -->
        <div class="sl-hc-advice-box">
          <div class="sl-hc-advice-label">评测评语与建议</div>
          <p class="sl-hc-advice-text">{{ selectedRecord.report.advice }}</p>
          <div v-if="flaggedDiffs.length" class="sl-hc-diffs">
            <span
              v-for="(d, dIdx) in flaggedDiffs"
              :key="`${d.index}-${dIdx}`"
              class="sl-hc-diff-chip"
              :class="d.status"
            >
              {{ d.status === 'missed' ? '漏读' : '偏差' }}: {{ d.text }}
            </span>
          </div>
          <p v-if="selectedRecord.report.transcript" class="sl-hc-transcript">
            识别文本：<span>{{ selectedRecord.report.transcript }}</span>
          </p>
        </div>
      </section>
    </div>
    </Transition>
    </aside>
  </Transition>
</template>

<style scoped>
.sl-history-card {
  position: absolute;
  z-index: 16;
  display: flex;
  flex-direction: column;
  border-radius: 24px;
  background: rgba(255, 254, 250, 0.95);
  backdrop-filter: blur(18px);
  border: 1.5px solid #c6d5be;
  box-shadow:
    0 22px 48px -12px rgba(24, 60, 52, 0.18),
    0 6px 18px -4px rgba(24, 60, 52, 0.08);
  overflow: hidden;
  transition: max-height 200ms ease, min-height 200ms ease;
}

.sl-hc-head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 15px 22px 13px;
  border-bottom: 1px solid var(--line);
  background: rgba(247, 248, 242, 0.85);
}
.sl-hc-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.sl-hc-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--green);
  box-shadow: 0 0 0 4px rgba(35, 91, 75, 0.15);
  flex-shrink: 0;
}
.sl-hc-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--ink);
  white-space: nowrap;
}
.sl-hc-sub {
  font-size: 12.5px;
  color: var(--muted);
  white-space: nowrap;
}
.sl-hc-head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
.sl-hc-best {
  padding: 3px 11px;
  border-radius: 999px;
  background: #e5efe0;
  color: var(--green);
  font-size: 12px;
  font-weight: 700;
}
.sl-hc-close {
  width: 28px;
  height: 28px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.sl-hc-close:hover {
  background: #eaf0e5;
  color: var(--ink);
}
.sl-hc-close svg {
  width: 16px;
  height: 16px;
}

.sl-hc-empty {
  flex: 1;
  padding: 40px 32px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
}
.sl-hc-empty-icon {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: #fdf6ea;
  border: 1px solid #ebd7b6;
  color: var(--amber);
  display: flex;
  align-items: center;
  justify-content: center;
}
.sl-hc-empty-icon svg {
  width: 22px;
  height: 22px;
}
.sl-hc-empty-title {
  margin: 4px 0 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--ink);
}
.sl-hc-empty-tip {
  margin: 0;
  max-width: 340px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--muted);
}

/* Split Master-Detail Body for 700px wide card */
.sl-hc-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 222px 1fr;
}

.sl-hc-sidebar {
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--line);
  background: rgba(246, 247, 241, 0.58);
  padding: 12px 10px 14px 14px;
}
.sl-hc-side-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 4px 9px;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--muted);
}
.sl-hc-side-count {
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.08);
  color: var(--green);
  font-variant-numeric: tabular-nums;
}

.sl-hc-list {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
  overflow-y: auto;
  padding-right: 4px;
}
.sl-hc-row {
  position: relative;
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 10px 12px;
  border-radius: 12px;
  border: 1px solid transparent;
  background: rgba(255, 254, 250, 0.72);
  color: var(--ink);
  cursor: pointer;
  text-align: left;
  transition: background-color 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}
.sl-hc-row:hover {
  background: #fffefa;
  border-color: #d4dfd0;
}
.sl-hc-row.active {
  background: #e9f2e5;
  border-color: #9eb998;
  box-shadow: 0 4px 12px rgba(35, 91, 75, 0.08);
}
.sl-hc-row-top,
.sl-hc-row-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.sl-hc-attempt-idx {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.sl-hc-row-score {
  font-size: 13.5px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.sl-hc-row-score.good {
  color: var(--green);
}
.sl-hc-row-score.mid {
  color: var(--amber);
}
.sl-hc-row-score.low {
  color: #b44a35;
}
.sl-hc-row-meta {
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.sl-hc-tag-saved {
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.13);
  color: var(--green);
  font-size: 10.5px;
  font-weight: 600;
}
.sl-hc-tag-audio {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.09);
  color: var(--green);
  font-size: 10.5px;
  font-weight: 600;
}
.sl-hc-tag-audio svg {
  width: 9px;
  height: 9px;
}
.sl-hc-no-audio {
  font-size: 10.5px;
  color: #93a299;
}

.sl-hc-detail {
  min-height: 0;
  overflow-y: auto;
  padding: 16px 20px 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.sl-hc-player {
  display: flex;
  align-items: center;
  gap: 13px;
  padding: 11px 15px;
  border-radius: 15px;
  background: #f5f7f1;
  border: 1px solid var(--line);
}
.sl-hc-play-btn {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: 0;
  background: var(--green);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  cursor: pointer;
  box-shadow: 0 6px 14px -3px rgba(35, 91, 75, 0.35);
  transition: background-color 140ms ease, transform 120ms ease;
}
.sl-hc-play-btn:hover:not(:disabled) {
  background: #1c4a3d;
  transform: scale(1.04);
}
.sl-hc-play-btn:disabled {
  background: #cad3c3;
  box-shadow: none;
  cursor: not-allowed;
}
.sl-hc-play-btn svg {
  width: 17px;
  height: 17px;
}
.sl-hc-player-track-wrap {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sl-hc-player-bar {
  height: 7px;
  border-radius: 999px;
  background: #d8dfd1;
  overflow: hidden;
  cursor: pointer;
}
.sl-hc-player-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--green);
  transition: width 80ms linear;
}
.sl-hc-player-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.sl-hc-save-inline {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.sl-hc-save-btn {
  border: 0;
  background: transparent;
  color: var(--green);
  font-weight: 700;
  font-size: 11.5px;
  cursor: pointer;
  padding: 0;
}
.sl-hc-ignore-btn {
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 11.5px;
  cursor: pointer;
  padding: 0;
}
.sl-hc-saved-hint {
  color: var(--green);
  font-weight: 600;
}
.sl-hc-draft-label {
  color: #9e6b21;
}
.sl-hc-tag-draft {
  display: inline-flex;
  align-items: center;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 600;
  color: #9e6b21;
  background: rgba(158, 107, 33, 0.12);
}
.sl-hc-draft-prompt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 10px;
  background: rgba(158, 107, 33, 0.08);
  border: 1px solid rgba(158, 107, 33, 0.22);
}
.sl-hc-draft-prompt-text {
  font-size: 12px;
  font-weight: 600;
  color: #7c5216;
}
.sl-hc-draft-prompt-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.sl-hc-draft-save {
  border: 0;
  border-radius: 7px;
  padding: 4px 10px;
  font-size: 11.5px;
  font-weight: 600;
  color: #fff;
  background: var(--green);
  cursor: pointer;
}
.sl-hc-draft-discard {
  border: 1px solid #d5ddd0;
  border-radius: 7px;
  padding: 4px 10px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--muted);
  background: #fff;
  cursor: pointer;
}
.sl-hc-loading {
  flex: 1;
  min-height: 220px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 28px 20px;
  text-align: center;
}
.sl-hc-spinner {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: 3px solid #dce5d8;
  border-top-color: var(--green);
  animation: slHcSpin 0.8s linear infinite;
}
@keyframes slHcSpin {
  to { transform: rotate(360deg); }
}
.sl-hc-loading-title {
  margin: 4px 0 0;
  font-size: 14px;
  font-weight: 700;
  color: #1f2e28;
}
.sl-hc-loading-tip {
  margin: 0;
  font-size: 12px;
  color: var(--muted);
}

.sl-hc-metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
}
.sl-hc-metric {
  padding: 9px 10px;
  border-radius: 12px;
  background: rgba(255, 254, 250, 0.92);
  border: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}
.sl-hc-metric.total {
  background: #eef4eb;
  border-color: #c2d4bc;
}
.sl-hc-metric span {
  font-size: 11.5px;
  color: var(--muted);
}
.sl-hc-metric strong {
  font-size: 18px;
  font-weight: 700;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}
.sl-hc-metric.total strong {
  color: var(--green);
}

.sl-hc-advice-box {
  flex: 1;
  padding: 13px 15px;
  border-radius: 14px;
  background: rgba(255, 254, 250, 0.92);
  border: 1px solid var(--line);
}
.sl-hc-advice-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--green);
  margin-bottom: 6px;
}
.sl-hc-advice-text {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.65;
  color: var(--ink);
}
.sl-hc-diffs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}
.sl-hc-diff-chip {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
}
.sl-hc-diff-chip.missed {
  background: #fdeceb;
  color: #b44a35;
}
.sl-hc-diff-chip.misread {
  background: #fdf4e4;
  color: var(--amber);
}
.sl-hc-transcript {
  margin: 10px 0 0;
  padding-top: 8px;
  border-top: 1px dashed var(--line);
  font-size: 12px;
  line-height: 1.5;
  color: var(--muted);
}
.sl-hc-transcript span {
  color: var(--ink);
}

.sl-history-card.stacked .sl-hc-body {
  grid-template-columns: 1fr;
}
.sl-history-card.stacked .sl-hc-sidebar {
  border-right: 0;
  border-bottom: 1px solid var(--line);
  max-height: 118px;
}

@media (max-width: 860px) {
  .sl-hc-body {
    grid-template-columns: 1fr;
  }
  .sl-hc-sidebar {
    border-right: 0;
    border-bottom: 1px solid var(--line);
    max-height: 118px;
  }
}
.sl-hc-float-enter-active {
  transition:
    opacity 220ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 240ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-hc-float-leave-active {
  transition:
    opacity 150ms ease,
    transform 160ms ease;
}
.sl-hc-float-enter-from,
.sl-hc-float-leave-to {
  opacity: 0;
  transform: translateY(10px) scale(0.98);
}
.sl-hc-state-enter-active {
  transition: opacity 180ms cubic-bezier(0.16, 1, 0.3, 1), transform 190ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-hc-state-leave-active {
  transition: opacity 110ms ease;
}
.sl-hc-state-enter-from {
  opacity: 0;
  transform: translateY(5px);
}
.sl-hc-state-leave-to {
  opacity: 0;
}
.sl-hc-metric.total strong {
  animation: slHcScorePop 260ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-hc-draft-prompt {
  animation: slHcDraftIn 240ms cubic-bezier(0.16, 1, 0.3, 1) 60ms both;
}
@keyframes slHcScorePop {
  from {
    opacity: 0.4;
    transform: translateY(4px) scale(0.94);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}
@keyframes slHcDraftIn {
  from {
    opacity: 0;
    transform: translateY(5px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
@media (prefers-reduced-motion: reduce) {
  .sl-hc-spinner {
    animation: none;
  }
  .sl-hc-float-enter-active,
  .sl-hc-float-leave-active,
  .sl-hc-state-enter-active,
  .sl-hc-state-leave-active {
    transition: opacity 130ms ease;
  }
  .sl-hc-float-enter-from,
  .sl-hc-float-leave-to,
  .sl-hc-state-enter-from {
    transform: none;
  }
  .sl-hc-metric.total strong,
  .sl-hc-draft-prompt {
    animation: none;
  }
}
</style>
