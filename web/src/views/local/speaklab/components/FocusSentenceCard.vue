<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { OrbitGeometry, SpeechSentence } from '../types'
import { normalizeWord, tokenizeSentenceWords } from '../utils/speechUtils'

const props = defineProps<{
  geometry: OrbitGeometry
  sentence: SpeechSentence
  sentenceIndex: number
  totalCount: number
  zhHidden: boolean
  editMode: boolean
  isPlaying: boolean
  isRecording: boolean
  selectedWord?: string | null
}>()

const emit = defineEmits<{
  clickWord: [word: string, el: HTMLElement]
  saveEdit: [en: string, zh: string]
  mergeNext: []
  splitAt: [pos: number]
  deleteSelf: []
  jumpTo: [index: number]
  heightChange: [height: number]
}>()

const pillRef = ref<HTMLElement | null>(null)
let pillObserver: ResizeObserver | null = null

function reportPillHeight() {
  const el = pillRef.value
  if (!el) return
  emit('heightChange', Math.round(el.getBoundingClientRect().height || el.offsetHeight || 112))
}

onMounted(() => {
  reportPillHeight()
  if (typeof ResizeObserver !== 'undefined' && pillRef.value) {
    pillObserver = new ResizeObserver(reportPillHeight)
    pillObserver.observe(pillRef.value)
  }
})

onBeforeUnmount(() => {
  pillObserver?.disconnect()
})

const editing = ref(false)
const draftEn = ref('')
const draftZh = ref('')
const enTextareaRef = ref<HTMLTextAreaElement | null>(null)

const jumping = ref(false)
const jumpInput = ref('')
const navDirection = ref<'next' | 'prev'>('next')

watch(
  () => props.sentenceIndex,
  (next, prev) => {
    if (typeof prev === 'number' && next !== prev) {
      navDirection.value = next > prev ? 'next' : 'prev'
    }
  },
)

watch(
  () => props.sentence.id,
  () => {
    editing.value = false
  },
)

const isDense = computed(() => props.geometry.controlsDensity === 'dense' || props.geometry.isCompact)

const capsuleStyle = computed(() => ({
  left: `${props.geometry.capsuleLeft}px`,
  top: `${props.geometry.cy}px`,
  width: `${props.geometry.capsuleWidth}px`,
  '--sl-pill-en-size': `${props.geometry.capsuleFontSize}px`,
}))

const pillDotStyle = computed(() => ({
  left: `${Math.max(14, props.geometry.capsuleLeft - (isDense.value ? 18 : 26))}px`,
  top: `${props.geometry.cy}px`,
}))

const progressCardStyle = computed(() => ({
  left: `${props.geometry.progressCardLeft}px`,
  top: `${props.geometry.cy}px`,
  width: `${props.geometry.progressCardWidth}px`,
}))

const statusLabel = computed(() => {
  if (props.isRecording) return '正在跟读'
  if (props.isPlaying) return '正在播放'
  return '正在学习'
})

const tokens = computed(() => tokenizeSentenceWords(props.sentence.en))

const diffMap = computed(() => {
  const map = new Map<string, 'ok' | 'missed' | 'misread'>()
  props.sentence.lastReport?.wordDiffs.forEach((d) => {
    if (!map.has(d.normalized) || d.status !== 'ok') {
      map.set(d.normalized, d.status)
    }
  })
  return map
})

function wordStatus(clean: string): 'ok' | 'missed' | 'misread' | null {
  if (!props.sentence.lastReport) return null
  return diffMap.value.get(normalizeWord(clean)) ?? null
}

function isWordSelected(clean: string): boolean {
  if (!props.selectedWord) return false
  return props.selectedWord.toLowerCase() === clean.toLowerCase()
}

function startInlineEdit() {
  draftEn.value = props.sentence.en
  draftZh.value = props.sentence.zh
  editing.value = true
}

function commitEdit() {
  if (draftEn.value.trim()) {
    emit('saveEdit', draftEn.value, draftZh.value)
  }
  editing.value = false
}

function triggerSplit() {
  const el = enTextareaRef.value
  const pos = el?.selectionStart ?? Math.floor(props.sentence.en.length / 2)
  emit('splitAt', pos)
  editing.value = false
}

function openJump() {
  jumpInput.value = String(props.sentenceIndex + 1)
  jumping.value = true
}

function submitJump() {
  const num = Number.parseInt(jumpInput.value, 10)
  jumping.value = false
  if (!Number.isNaN(num) && num >= 1 && num <= props.totalCount) {
    emit('jumpTo', num - 1)
  }
}
</script>

<template>
  <!-- Layer 6A: Separated Current Sentence Capsule (y = cy centered) + Outer Glowing Dot -->
  <span
    class="sl-pill-dot"
    :class="{ playing: isPlaying, recording: isRecording }"
    :style="pillDotStyle"
    aria-hidden="true"
  />
  <article
    ref="pillRef"
    class="sl-sentence-pill"
    :class="{ dense: isDense }"
    :style="capsuleStyle"
    aria-label="当前跟读句子"
  >
    <div class="sl-pill-body">
      <div v-if="editing" class="sl-inline-editor">
        <textarea
          ref="enTextareaRef"
          v-model="draftEn"
          rows="2"
          class="sl-edit-input"
          aria-label="编辑英文句子"
        />
        <input
          v-model="draftZh"
          type="text"
          class="sl-edit-input sl-edit-zh"
          placeholder="输入中文译文..."
          aria-label="编辑中文译文"
        />
        <div class="sl-edit-actions">
          <button type="button" class="sl-mini-btn sl-mini-primary" @click="commitEdit">保存修改</button>
          <button type="button" class="sl-mini-btn" @click="triggerSplit">从光标处拆分</button>
          <button type="button" class="sl-mini-btn" @click="editing = false">取消</button>
        </div>
      </div>

      <Transition v-else :name="navDirection === 'next' ? 'sl-sent-next' : 'sl-sent-prev'" mode="out-in">
        <div :key="sentence.id" class="sl-pill-text-stage">
          <div class="sl-pill-en">
            <template v-for="(tok, idx) in tokens" :key="idx">
              <button
                v-if="tok.clickable"
                type="button"
                class="sl-word-btn"
                :class="{
                  selected: isWordSelected(tok.clean),
                  missed: wordStatus(tok.clean) === 'missed',
                  misread: wordStatus(tok.clean) === 'misread',
                }"
                @click.stop="$emit('clickWord', tok.clean, $event.currentTarget as HTMLElement)"
              >
                {{ tok.raw }}
              </button>
              <span v-else :class="{ 'sl-punct': !/^\s+$/.test(tok.raw) }">{{ tok.raw }}</span>
            </template>
          </div>

          <div v-if="!zhHidden && sentence.zh" class="sl-pill-zh">
            {{ sentence.zh }}
          </div>
        </div>
      </Transition>

      <div v-if="editMode && !editing" class="sl-finetune-bar">
        <button type="button" class="sl-mini-btn" @click="startInlineEdit">编辑英文/译文</button>
        <button
          type="button"
          class="sl-mini-btn"
          :disabled="sentenceIndex >= totalCount - 1"
          @click="$emit('mergeNext')"
        >
          与下句合并
        </button>
        <button
          type="button"
          class="sl-mini-btn sl-mini-danger"
          :disabled="totalCount <= 1"
          @click="$emit('deleteSelf')"
        >
          删除本句
        </button>
      </div>
    </div>
  </article>

  <!-- Layer 6B: Separated Standalone Learning Progress Card -->
  <aside
    class="sl-progress-card"
    :class="{ dense: isDense }"
    :style="progressCardStyle"
    aria-label="当前学习进度"
  >
    <span class="sl-status-badge" :class="{ recording: isRecording }">
      <span class="sl-pulse-dot" :class="{ recording: isRecording, playing: isPlaying }" />
      <Transition name="sl-status-swap" mode="out-in">
        <span :key="statusLabel">{{ statusLabel }}</span>
      </Transition>
    </span>

    <form v-if="jumping" class="sl-jump-form" @submit.prevent="submitJump">
      <input
        v-model="jumpInput"
        type="number"
        min="1"
        :max="totalCount"
        class="sl-jump-input"
        aria-label="跳转到句序号"
        autofocus
        @blur="submitJump"
      />
    </form>
    <button
      v-else
      type="button"
      class="sl-fraction-btn"
      title="点击输入句号跳转"
      @click="openJump"
    >
      {{ sentenceIndex + 1 }} / {{ totalCount }}
    </button>
  </aside>
</template>

<style scoped>
/* Layer 6A: Symmetrical Sentence Capsule + Outer Left Luminous Dot */
.sl-sentence-pill {
  position: absolute;
  min-height: 112px;
  transform: translateY(-50%);
  border-radius: 60px;
  background: rgba(255, 254, 250, 0.97);
  backdrop-filter: blur(12px);
  border: 1.5px solid #c5d4be;
  box-shadow: 0 14px 34px -8px rgba(24, 60, 52, 0.11), 0 4px 12px -2px rgba(24, 60, 52, 0.05);
  z-index: 6;
  display: flex;
  align-items: center;
  padding: 18px 42px;
  transition: left 260ms cubic-bezier(0.22, 1, 0.36, 1), width 260ms ease, min-height 220ms ease, padding 200ms ease;
}
.sl-sentence-pill.dense {
  min-height: 88px;
  border-radius: 44px;
  padding: 13px 26px;
}
.sl-pill-dot {
  position: absolute;
  z-index: 7;
  width: 28px;
  height: 28px;
  transform: translate(-50%, -50%);
  pointer-events: none;
  transition: left 260ms cubic-bezier(0.22, 1, 0.36, 1);
}
.sl-pill-dot::before {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  transform: translate(-50%, -50%);
  background: var(--green);
  box-shadow:
    0 0 0 5px rgba(35, 91, 75, 0.18),
    0 0 16px 4px rgba(35, 91, 75, 0.36);
  transition: background-color 180ms ease, box-shadow 180ms ease;
}
.sl-pill-dot::after {
  content: '';
  position: absolute;
  left: 50%;
  top: 50%;
  width: 26px;
  height: 26px;
  box-sizing: border-box;
  border-radius: 50%;
  border: 1.5px solid rgba(35, 91, 75, 0.34);
  box-shadow: 0 0 10px rgba(35, 91, 75, 0.24);
  transform: translate(-50%, -50%) scale(0.95);
  animation: slDotHalo 2.4s infinite ease-in-out;
}
.sl-pill-dot.recording::before {
  background: var(--amber);
  box-shadow:
    0 0 0 5px rgba(170, 107, 32, 0.2),
    0 0 16px 4px rgba(170, 107, 32, 0.42);
}
.sl-pill-dot.recording::after {
  border-color: rgba(170, 107, 32, 0.45);
  box-shadow: 0 0 12px rgba(170, 107, 32, 0.3);
}
.sl-pill-dot.playing::after {
  animation-duration: 1.3s;
}
@keyframes slDotHalo {
  0%, 100% {
    transform: translate(-50%, -50%) scale(0.95);
    opacity: 0.72;
  }
  50% {
    transform: translate(-50%, -50%) scale(1.16);
    opacity: 1;
  }
}
@media (prefers-reduced-motion: reduce) {
  .sl-pill-dot::after {
    animation: none;
  }
  .sl-sent-next-enter-active,
  .sl-sent-next-leave-active,
  .sl-sent-prev-enter-active,
  .sl-sent-prev-leave-active {
    transition: opacity 120ms ease;
  }
  .sl-sent-next-enter-from,
  .sl-sent-next-leave-to,
  .sl-sent-prev-enter-from,
  .sl-sent-prev-leave-to {
    transform: none;
  }
  .sl-status-swap-enter-active,
  .sl-status-swap-leave-active {
    transition: opacity 100ms ease;
  }
  .sl-status-swap-enter-from,
  .sl-status-swap-leave-to {
    transform: none;
  }
}
.sl-pill-text-stage {
  width: 100%;
}
.sl-sent-next-enter-active,
.sl-sent-prev-enter-active {
  transition: opacity 190ms cubic-bezier(0.16, 1, 0.3, 1), transform 210ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-sent-next-leave-active,
.sl-sent-prev-leave-active {
  transition: opacity 75ms ease, transform 75ms ease;
}
.sl-sent-next-enter-from {
  opacity: 0;
  transform: translateY(8px);
}
.sl-sent-next-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}
.sl-sent-prev-enter-from {
  opacity: 0;
  transform: translateY(-8px);
}
.sl-sent-prev-leave-to {
  opacity: 0;
  transform: translateY(6px);
}
.sl-status-swap-enter-active {
  transition: opacity 140ms cubic-bezier(0.16, 1, 0.3, 1), transform 140ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-status-swap-leave-active {
  transition: opacity 80ms ease;
}
.sl-status-swap-enter-from {
  opacity: 0;
  transform: translateY(4px);
}
.sl-status-swap-leave-to {
  opacity: 0;
}
.sl-pill-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
}
.sl-pill-en {
  font-family: Georgia, 'Times New Roman', serif;
  font-size: var(--sl-pill-en-size, clamp(18px, 1.5vw, 26px));
  line-height: 1.4;
  font-weight: 500;
  color: var(--ink);
  letter-spacing: -0.01em;
}
.sl-word-btn {
  display: inline;
  border: 0;
  background: transparent;
  padding: 1px 1px;
  margin: -1px -1px;
  border-radius: 4px;
  font: inherit;
  color: inherit;
  line-height: inherit;
  transition: background-color 140ms ease, color 140ms ease;
}
.sl-punct {
  padding: 0 1.5px;
}
.sl-word-btn:hover {
  background: #e4edde;
  color: var(--green);
}
.sl-word-btn.selected {
  color: var(--green);
  text-decoration: underline;
  text-decoration-thickness: 2px;
  text-underline-offset: 5px;
  background: rgba(35, 91, 75, 0.09);
}
.sl-word-btn.missed {
  text-decoration: underline wavy #c84b31;
  text-underline-offset: 4px;
}
.sl-word-btn.misread {
  color: var(--amber);
  font-weight: 600;
}
.sl-pill-zh {
  margin-top: 6px;
  font-size: 14.5px;
  line-height: 1.48;
  color: var(--muted);
  font-weight: 400;
}
.sl-sentence-pill.dense .sl-pill-zh {
  margin-top: 4px;
  font-size: 13px;
  line-height: 1.4;
}

/* Layer 6B: Separated Standalone Learning Progress Card */
.sl-progress-card {
  position: absolute;
  height: 112px;
  transform: translateY(-50%);
  border-radius: 22px;
  background: linear-gradient(145deg, var(--paper) 0%, #f4f6ef 100%);
  border: 1.5px solid #c5d4be;
  box-shadow: 0 14px 34px -8px rgba(24, 60, 52, 0.1), 0 4px 12px -2px rgba(24, 60, 52, 0.04);
  z-index: 6;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 14px 12px;
  gap: 5px;
  transition: left 260ms cubic-bezier(0.22, 1, 0.36, 1), height 200ms ease;
}
.sl-progress-card.dense {
  height: 88px;
  border-radius: 18px;
  padding: 10px 8px;
  gap: 3px;
}
.sl-progress-card.dense .sl-status-badge {
  font-size: 10.5px;
  padding: 2px 8px;
}
.sl-progress-card.dense .sl-fraction-btn {
  font-size: 18px;
}
.sl-status-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: 999px;
  background: #e4edde;
  color: var(--green);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.3;
  white-space: nowrap;
}
.sl-status-badge.recording {
  background: #f8efe1;
  color: var(--amber);
}
.sl-pulse-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--green);
}
.sl-pulse-dot.playing {
  background: #2e8b6e;
  box-shadow: 0 0 0 3px rgba(46, 139, 110, 0.22);
}
.sl-pulse-dot.recording {
  background: var(--amber);
  box-shadow: 0 0 0 3px rgba(170, 107, 32, 0.24);
}
.sl-fraction-btn {
  border: 0;
  background: transparent;
  font-size: 21px;
  line-height: 1.25;
  font-weight: 700;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  margin-top: 2px;
  padding: 2px 6px;
  border-radius: 8px;
  transition: background-color 140ms ease, color 140ms ease;
}
.sl-fraction-btn:hover {
  background: #edf2e6;
  color: var(--green);
}
.sl-jump-form {
  margin-top: 2px;
}
.sl-jump-input {
  width: 64px;
  text-align: center;
  border: 1.5px solid var(--green);
  border-radius: 8px;
  font-size: 16px;
  font-weight: 700;
  padding: 3px 6px;
  background: #fff;
}

/* Inline edit mode */
.sl-finetune-bar {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed var(--line);
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.sl-inline-editor {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-edit-input {
  width: 100%;
  border: 1px solid #c5d4be;
  border-radius: 8px;
  padding: 7px 10px;
  font-size: 14.5px;
  color: var(--ink);
  background: #fff;
  resize: vertical;
}
.sl-edit-zh {
  font-size: 13px;
}
.sl-edit-actions {
  display: flex;
  gap: 8px;
}
.sl-mini-btn {
  border: 1px solid var(--line);
  background: #fafaf6;
  border-radius: 6px;
  padding: 4px 10px;
  font-size: 12px;
  color: var(--ink);
}
.sl-mini-btn:hover:not(:disabled) {
  background: #ebf0e4;
}
.sl-mini-primary {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-mini-danger {
  color: #b4422a;
}
</style>
