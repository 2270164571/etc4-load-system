<script setup lang="ts">
import { computed, ref } from 'vue'
import { useOrbitGeometry } from '../composables/useOrbitGeometry'
import type {
  PendingDraftRecord,
  PlayMode,
  RepeatCount,
  SpeechDocument,
  SpeechSentence,
  WordLookupResult,
} from '../types'
import ControlDisc from './ControlDisc.vue'
import FocusSentenceCard from './FocusSentenceCard.vue'
import FullArticleCard from './FullArticleCard.vue'
import LeftFloatingCard from './LeftFloatingCard.vue'
import SentenceOrbit from './SentenceOrbit.vue'
import ShadowingHistoryCard from './ShadowingHistoryCard.vue'
import SpeechComposerCard from './SpeechComposerCard.vue'
import TranscriptDetailCard from './TranscriptDetailCard.vue'
import WaveformCanvas from './WaveformCanvas.vue'

const props = defineProps<{
  speechTitle: string
  speeches: SpeechDocument[]
  activeSpeechId: string
  sentences: SpeechSentence[]
  leftCardMode: 'empty' | 'catalog' | 'transcript'
  composerOpen: boolean
  transcriptDetailOpen: boolean
  draftSpeech: SpeechDocument | null
  importSpeechFn: (title: string, rawText: string) => Promise<SpeechDocument | null>
  replaceSentencesFn: (speechId: string, title: string, rawText: string) => Promise<SpeechDocument | null>
  updateSentenceFn: (index: number, en: string, zh: string, speechId?: string) => Promise<void>
  mergeNextFn: (index: number, speechId?: string) => Promise<void>
  splitSentenceFn: (index: number, charPos: number, speechId?: string) => Promise<void>
  toggleKeyFn: (index: number, speechId?: string) => Promise<void>
  deleteSentenceFn: (index: number, speechId?: string) => Promise<void>
  retranslateSentenceFn: (index: number, speechId?: string) => Promise<{ source: string; message: string }>
  retranslateSpeechFn: (
    speechId?: string,
    mode?: 'missing' | 'all',
  ) => Promise<{ source: string; message: string; translatedCount: number }>
  generateAllTtsFn: (
    speechId?: string,
    mode?: 'missing' | 'all',
    onProgress?: (done: number, total: number) => void,
  ) => Promise<{ readyCount: number; skippedCount: number; fallbackCount: number; total: number }>
  markTtsReadyFn: (speechId: string, sentenceId: string, sizeBytes?: number | null, durationSec?: number | null) => void
  wordProgress: { ready: number; total: number; pct: number; loading: boolean }
  wordCache: Record<string, WordLookupResult>
  wordLoadingMap: Record<string, boolean>
  ensureWordLookupFn: (word: string, contextSentence: string, force?: boolean) => Promise<WordLookupResult | null>
  ensureSentenceWordsFn: (sentenceEn: string, forceAll?: boolean) => Promise<void>
  ensureAllWordsFn: (forceAll?: boolean) => Promise<void>
  updateWordAudioMetaFn: (
    wordKey: string,
    hasAudio: boolean,
    sizeBytes?: number | null,
    durationSec?: number | null,
    audioUrl?: string,
  ) => void
  visibleItems: Array<{ sentence: SpeechSentence; originalIndex: number }>
  currentSentence: SpeechSentence | null
  activeIndex: number
  totalCount: number
  zhHidden: boolean
  weakOnly: boolean
  weakCount: number
  stageToast: string | null
  editMode: boolean
  isPlaying: boolean
  isRecording: boolean
  playEnergy: number
  micEnergy: number
  playBands: number[]
  micBands: number[]
  progressRatio: number
  currentTimeSec: number
  durationSec: number
  micError: string | null
  noSoundWarning: boolean
  recordingElapsedSec: number
  restartCountdown?: number | null
  evaluating: boolean
  speed: number
  slowActive: boolean
  playMode: PlayMode
  repeatCount: RepeatCount
  pendingAudioUrl: string | null
  pendingSaveSentenceIndex: number | null
  pendingDraft: PendingDraftRecord | null
  historyOpen: boolean
  fullArticleOpen?: boolean
  selectedWord?: string | null
}>()

const emit = defineEmits<{
  menuAction: [key: string]
  toggleLeftCard: []
  switchLeftMode: [mode: 'catalog' | 'transcript']
  selectSpeech: [speechId: string]
  editSpeech: [speechId: string]
  deleteSpeech: [speechId: string]
  reorderSpeeches: [orderedIds: string[]]
  openComposer: []
  closeComposer: []
  closeCatalog: []
  closeTranscriptDetail: []
  selectTranscriptSentence: [index: number]
  mergeTranscriptNext: [index: number]
  setDraftSpeechId: [speechId: string | null]
  finishComposerPractice: [speechId: string]
  selectSentence: [index: number]
  stepSentence: [delta: number]
  togglePlay: []
  toggleRecord: []
  cancelRecord: []
  restartRecord: []
  toggleSlow: []
  togglePlayMode: []
  toggleFullArticle: []
  closeFullArticle: []
  toggleHistory: []
  closeHistory: []
  seekStart: []
  seek: [ratio: number]
  seekEnd: []
  'update:speed': [value: number]
  'update:repeatCount': [value: RepeatCount]
  clickWord: [word: string, el: HTMLElement]
  clearWord: []
  saveEdit: [en: string, zh: string]
  mergeNext: []
  splitAt: [pos: number]
  deleteSelf: []
  savePendingAudio: []
  dismissPendingAudio: []
  exitWeakMode: []
}>()

const stageRef = ref<HTMLElement | null>(null)
const capsuleHeight = ref(112)
const { geometry } = useOrbitGeometry(stageRef, capsuleHeight)

let wheelLock = false
function onWheel(ev: WheelEvent) {
  const target = ev.target as HTMLElement | null
  if (
    target?.closest(
      '.sl-left-card, .sl-td-card, .sl-history-card, .sl-composer-card, .sl-sc-backdrop, .sl-word-popover',
    )
  ) {
    return
  }
  if (Math.abs(ev.deltaY) < 12 || wheelLock) return
  wheelLock = true
  emit('stepSentence', ev.deltaY > 0 ? 1 : -1)
  window.setTimeout(() => {
    wheelLock = false
  }, 170)
}

const activeEnergy = computed(() => {
  if (props.isRecording) return props.micEnergy
  if (props.isPlaying) return props.playEnergy
  return 0
})

const activeBands = computed(() => {
  if (props.isRecording) return props.micBands
  if (props.isPlaying) return props.playBands
  return []
})

function handleMenuTriggerClick() {
  emit('toggleLeftCard')
}

function handleStageClick() {
  emit('clearWord')
}

const titleHeaderStyle = computed(() => {
  const centerX = Math.max(160, geometry.value.controlsCenterX)
  const leftSafeMargin = geometry.value.isNarrow ? 68 : 78
  const maxAllowedHalf = Math.max(110, centerX - leftSafeMargin)
  const maxW = Math.min(540, maxAllowedHalf * 2)
  return {
    left: `${centerX}px`,
    maxWidth: `${maxW}px`,
    transform: 'translateX(-50%)',
  }
})
</script>

<template>
  <main
    ref="stageRef"
    class="sl-stage"
    :class="{
      'is-compact': geometry.isCompact,
      'is-narrow': geometry.isNarrow,
    }"
    @wheel.passive="onWheel"
    @click="handleStageClick"
  >
    <!-- Layer 1: Ambient Acoustic & Editorial Paper Backdrop -->
    <div class="sl-stage-backdrop" aria-hidden="true">
      <div class="sl-backdrop-dots" />
      <svg
        class="sl-backdrop-svg"
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        fill="none"
      >
        <!-- Soft radial acoustic rings anchored near the left/center acoustic column -->
        <g stroke="#235b4b" stroke-opacity="0.065">
          <circle cx="240" cy="450" r="220" stroke-width="1" stroke-dasharray="3 7" />
          <circle cx="240" cy="450" r="340" stroke-width="1" />
          <circle cx="240" cy="450" r="470" stroke-width="1" stroke-dasharray="6 8" />
          <circle cx="240" cy="450" r="610" stroke-width="0.9" stroke-opacity="0.045" />
        </g>

        <!-- Secondary subtle orbital arcs in upper-left & lower-left -->
        <g stroke="#235b4b" stroke-opacity="0.055">
          <circle cx="660" cy="450" r="390" stroke-width="1" stroke-dasharray="2 8" />
          <circle cx="80" cy="140" r="190" stroke-width="1" stroke-dasharray="4 6" />
          <circle cx="110" cy="820" r="210" stroke-width="1" />
        </g>

        <!-- Flowing acoustic soundwave contours -->
        <path
          d="M -40 310 C 160 250, 310 370, 520 310 C 710 255, 860 350, 1080 295"
          stroke="#235b4b"
          stroke-opacity="0.055"
          stroke-width="1.2"
        />
        <path
          d="M -40 330 C 180 280, 330 390, 540 330 C 730 275, 880 368, 1100 315"
          stroke="#aa6b20"
          stroke-opacity="0.045"
          stroke-width="1"
          stroke-dasharray="4 6"
        />
        <path
          d="M -40 620 C 190 570, 360 670, 590 610 C 790 558, 940 645, 1160 595"
          stroke="#235b4b"
          stroke-opacity="0.05"
          stroke-width="1.1"
        />

        <!-- Minimal editorial crosshairs & acoustic tick marks -->
        <g stroke="#235b4b" stroke-opacity="0.11" stroke-width="1" stroke-linecap="round">
          <path d="M 96 112 v 10 M 91 117 h 10" />
          <path d="M 96 782 v 10 M 91 787 h 10" />
          <path d="M 880 112 v 10 M 875 117 h 10" />
          <path d="M 880 782 v 10 M 875 787 h 10" />
        </g>
      </svg>

      <!-- Left Journal-Style Scattered English Letter Stickers (monochrome sage, airy & extending right) -->
      <div
        class="sl-left-stickers"
        :class="{ hidden: leftCardMode !== 'empty' }"
      >
        <!-- 1. Top-left postage stamp sticker ("Aa") -->
        <div class="sl-sticker sl-st-stamp" style="left: 16%; top: 11%; transform: rotate(-8deg);">
          <span class="sl-st-stamp-inner">
            <span class="sl-st-stamp-main">Aa</span>
            <span class="sl-st-stamp-sub">NO.01</span>
          </span>
        </div>

        <!-- 2. Translucent sage washi tape extending rightward in upper band -->
        <div class="sl-sticker sl-st-tape" style="left: 54%; top: 9%; transform: rotate(7deg);">
          <span>/eɪ/ · voice</span>
        </div>

        <!-- 3. Loose italic serif letter "e" extending further right -->
        <div class="sl-sticker sl-st-letter" style="left: 84%; top: 16%; transform: rotate(-10deg);">
          e
        </div>

        <!-- 4. Loose serif ampersand "&" -->
        <div class="sl-sticker sl-st-letter sl-st-lg" style="left: 9%; top: 32%; transform: rotate(11deg);">
          &amp;
        </div>

        <!-- 5. Circular postmark stamp ("ENG · R") -->
        <div class="sl-sticker sl-st-round-stamp" style="left: 37%; top: 30%; transform: rotate(-11deg);">
          <span class="sl-st-round-top">✦ ENG ✦</span>
          <span class="sl-st-round-mid">R</span>
        </div>

        <!-- 6. Mini journal memo slip extending right toward center -->
        <div class="sl-sticker sl-st-memo" style="left: 66%; top: 38%; transform: rotate(6deg);">
          <i class="sl-st-memo-pin" />
          <span class="sl-st-memo-word">hello.</span>
          <span class="sl-st-memo-line" />
        </div>

        <!-- 7. Small vowel pill ticket -->
        <div class="sl-sticker sl-st-ticket" style="left: 20%; top: 55%; transform: rotate(-6deg);">
          a · e · i · o · u
        </div>

        <!-- 8. Small square letter tile ("g") -->
        <div class="sl-sticker sl-st-tile" style="left: 48%; top: 61%; transform: rotate(10deg);">
          g
        </div>

        <!-- 9. Bottom-left subtle A-Z tag (clear of ControlDisc) -->
        <div class="sl-sticker sl-st-tag" style="left: 11%; top: 80%; transform: rotate(6deg);">
          A — Z
        </div>

        <!-- Minimal monochrome sparkles -->
        <span class="sl-sticker sl-st-doodle" style="left: 74%; top: 26%; transform: rotate(12deg);">✦</span>
        <span class="sl-sticker sl-st-doodle" style="left: 30%; top: 44%; transform: rotate(-8deg);">✦</span>
      </div>
    </div>

    <!-- Layer 2 & Layer 5: Right Semicircular Panel, Dashed Circle & Arc Sentences -->
    <SentenceOrbit
      :geometry="geometry"
      :items="visibleItems"
      :active-index="activeIndex"
      :zh-hidden="zhHidden"
      :full-article-open="fullArticleOpen"
      @select="$emit('selectSentence', $event)"
      @step="$emit('stepSentence', $event)"
    />

    <!-- Layer 3: Zone B Upper Reactive Acoustic Visualization -->
    <WaveformCanvas
      :left="geometry.waveformLeft"
      :top="geometry.waveformTop"
      :width="geometry.waveformWidth"
      :height="geometry.waveformHeight"
      :is-playing="isPlaying"
      :is-recording="isRecording"
      :energy="activeEnergy"
      :bands="activeBands"
    />

    <!-- Top-left Toggle Button (≡) for Left Floating Card -->
    <div class="sl-menu-anchor" @click.stop>
      <button
        type="button"
        class="sl-menu-trigger"
        :class="{ active: leftCardMode !== 'empty' }"
        :aria-expanded="leftCardMode !== 'empty'"
        :aria-label="leftCardMode !== 'empty' ? '关闭左侧卡片' : '打开左侧卡片'"
        :title="leftCardMode !== 'empty' ? '关闭左侧卡片' : '打开左侧卡片'"
        @click="handleMenuTriggerClick"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
          <line x1="4" y1="6.5" x2="20" y2="6.5" />
          <line x1="4" y1="12" x2="20" y2="12" />
          <line x1="4" y1="17.5" x2="20" y2="17.5" />
        </svg>
      </button>
    </div>

    <!-- Left Floating Card below hamburger menu filling remaining height above ControlDisc -->
    <LeftFloatingCard
      :mode="leftCardMode"
      :geometry="geometry"
      :speeches="speeches"
      :active-speech-id="activeSpeechId"
      :sentences="sentences"
      :active-index="activeIndex"
      :word-progress="wordProgress"
      :composer-open="composerOpen"
      :zh-hidden="zhHidden"
      :weak-only="weakOnly"
      :weak-count="weakCount"
      :retranslate-speech-fn="retranslateSpeechFn"
      :generate-all-tts-fn="generateAllTtsFn"
      :ensure-all-words-fn="ensureAllWordsFn"
      @switch-mode="$emit('switchLeftMode', $event)"
      @toggle-translation="$emit('menuAction', 'translation')"
      @toggle-weak-mode="$emit('menuAction', 'weak')"
      @select-speech="$emit('selectSpeech', $event)"
      @edit-speech="$emit('editSpeech', $event)"
      @delete-speech="$emit('deleteSpeech', $event)"
      @reorder-speeches="$emit('reorderSpeeches', $event)"
      @select-transcript-sentence="$emit('selectTranscriptSentence', $event)"
      @merge-transcript-next="$emit('mergeTranscriptNext', $event)"
      @open-composer="$emit('openComposer')"
      @close-catalog="$emit('closeCatalog')"
    />

    <!-- Right Floating Studio Card occupying remaining stage width -->
    <SpeechComposerCard
      :open="composerOpen"
      :draft-speech="draftSpeech"
      :import-speech-fn="importSpeechFn"
      :replace-sentences-fn="replaceSentencesFn"
      :update-sentence-fn="updateSentenceFn"
      :merge-next-fn="mergeNextFn"
      :split-sentence-fn="splitSentenceFn"
      :delete-sentence-fn="deleteSentenceFn"
      :retranslate-speech-fn="retranslateSpeechFn"
      :mark-tts-ready-fn="markTtsReadyFn"
      @close="$emit('closeComposer')"
      @set-draft-speech-id="$emit('setDraftSpeechId', $event)"
      @finish-and-practice="$emit('finishComposerPractice', $event)"
    />

    <!-- Transcript Sentence & Word Inspector Floating Card -->
    <TranscriptDetailCard
      :open="transcriptDetailOpen"
      :speech-id="activeSpeechId"
      :speech-title="speechTitle"
      :sentence="sentences[activeIndex] ?? currentSentence"
      :active-index="activeIndex"
      :total-count="totalCount"
      :word-cache="wordCache"
      :word-loading-map="wordLoadingMap"
      :ensure-word-lookup-fn="ensureWordLookupFn"
      :ensure-sentence-words-fn="ensureSentenceWordsFn"
      :update-word-audio-meta-fn="updateWordAudioMetaFn"
      :merge-next-fn="mergeNextFn"
      :split-sentence-fn="splitSentenceFn"
      :toggle-key-fn="toggleKeyFn"
      :update-sentence-fn="updateSentenceFn"
      :retranslate-sentence-fn="retranslateSentenceFn"
      :mark-tts-ready-fn="markTtsReadyFn"
      @close="$emit('closeTranscriptDetail')"
    />

    <!-- Layer 4B: Stage Header centered vertically above waveform & playback controls (title only) -->
    <header
      class="sl-zone-b-header"
      :style="titleHeaderStyle"
    >
      <span>{{ speechTitle }}</span>
    </header>

    <Transition name="sl-toast-pop">
      <div
        v-if="weakOnly"
        class="sl-weak-pill"
        :style="titleHeaderStyle"
        role="status"
        @click.stop
      >
        <span class="sl-weak-dot" aria-hidden="true" />
        <span>重点难句强化中 · {{ visibleItems.length }} 句</span>
        <button type="button" class="sl-weak-exit" @click="$emit('exitWeakMode')">退出</button>
      </div>
    </Transition>

    <!-- Layer 4C: Zone B Lower Audio & Shadowing Controls -->
    <ControlDisc
      :geometry="geometry"
      :current-sentence="currentSentence"
      :is-playing="isPlaying"
      :is-recording="isRecording"
      :recording-elapsed-sec="recordingElapsedSec"
      :restart-countdown="restartCountdown"
      :no-sound-warning="noSoundWarning"
      :mic-error="micError"
      :progress-ratio="progressRatio"
      :current-time-sec="currentTimeSec"
      :duration-sec="durationSec"
      :speed="speed"
      :slow-active="slowActive"
      :play-mode="playMode"
      :repeat-count="repeatCount"
      :history-open="historyOpen"
      :full-article-open="fullArticleOpen"
      @toggle-play="$emit('togglePlay')"
      @toggle-record="$emit('toggleRecord')"
      @cancel-record="$emit('cancelRecord')"
      @restart-record="$emit('restartRecord')"
      @toggle-slow="$emit('toggleSlow')"
      @toggle-play-mode="$emit('togglePlayMode')"
      @toggle-full-article="$emit('toggleFullArticle')"
      @toggle-history="$emit('toggleHistory')"
      @prev-sentence="$emit('stepSentence', -1)"
      @next-sentence="$emit('stepSentence', 1)"
      @seek-start="$emit('seekStart')"
      @seek="$emit('seek', $event)"
      @seek-end="$emit('seekEnd')"
      @update:speed="$emit('update:speed', $event)"
      @update:repeat-count="$emit('update:repeatCount', $event)"
    />

    <!-- Upper-left Overlay Card: Shadowing History, Reviews & Audio Playback -->
    <ShadowingHistoryCard
      :open="historyOpen"
      :geometry="geometry"
      :left-card-open="leftCardMode !== 'empty'"
      :sentence="currentSentence"
      :sentence-index="activeIndex"
      :pending-audio-url="pendingAudioUrl"
      :pending-for-current="pendingSaveSentenceIndex === activeIndex"
      :pending-draft="pendingDraft"
      :evaluating="evaluating"
      @close="$emit('closeHistory')"
      @save-pending-audio="$emit('savePendingAudio')"
      @dismiss-pending-audio="$emit('dismissPendingAudio')"
    />

    <!-- Layer 6A & 6B: Current Sentence Capsule + Standalone Learning Progress Card -->
    <FocusSentenceCard
      v-if="currentSentence && !fullArticleOpen"
      :geometry="geometry"
      :sentence="currentSentence"
      :sentence-index="activeIndex"
      :total-count="totalCount"
      :zh-hidden="zhHidden"
      :edit-mode="editMode"
      :is-playing="isPlaying"
      :is-recording="isRecording"
      :selected-word="selectedWord"
      @click-word="(w, el) => $emit('clickWord', w, el)"
      @save-edit="(en, zh) => $emit('saveEdit', en, zh)"
      @merge-next="$emit('mergeNext')"
      @split-at="$emit('splitAt', $event)"
      @delete-self="$emit('deleteSelf')"
      @jump-to="$emit('selectSentence', $event)"
      @height-change="capsuleHeight = $event"
    />

    <!-- Center Full-Article Reading Window -->
    <FullArticleCard
      :open="Boolean(fullArticleOpen)"
      :geometry="geometry"
      :speech-title="speechTitle"
      :sentences="sentences"
      :active-index="activeIndex"
      :zh-hidden="zhHidden"
      :is-playing="isPlaying"
      :selected-word="selectedWord ?? null"
      @close="$emit('closeFullArticle')"
      @select-sentence="$emit('selectSentence', $event)"
      @step-sentence="$emit('stepSentence', $event)"
      @toggle-translation="$emit('menuAction', 'translation')"
      @toggle-play="$emit('togglePlay')"
      @click-word="(w, el) => $emit('clickWord', w, el)"
    />

    <Transition name="sl-toast-pop" mode="out-in">
      <div v-if="micError || noSoundWarning" key="mic" class="sl-mic-toast" role="status">
        {{ micError || '未检测到声音，请靠近麦克风说话' }}
      </div>

      <div v-else-if="stageToast" key="stage" class="sl-stage-toast" role="status">
        {{ stageToast }}
      </div>
    </Transition>
  </main>
</template>

<style scoped>
.sl-stage {
  --sl-edge-x: 24px;
  --sl-left-card-w: clamp(270px, 22%, 380px);
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background:
    radial-gradient(ellipse 60% 55% at 16% 18%, rgba(214, 232, 217, 0.34) 0%, transparent 70%),
    radial-gradient(ellipse 52% 48% at 22% 84%, rgba(239, 225, 200, 0.28) 0%, transparent 72%),
    radial-gradient(circle at 28% 24%, #fffefa 0%, #f6f4ee 68%, #efede5 100%);
}
.sl-stage-backdrop {
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  overflow: hidden;
}
.sl-backdrop-dots {
  position: absolute;
  inset: 0;
  background-image: radial-gradient(rgba(35, 91, 75, 0.085) 1px, transparent 1px);
  background-size: 26px 26px;
  mask-image: radial-gradient(ellipse 86% 84% at 44% 50%, rgba(0, 0, 0, 0.85) 35%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 86% 84% at 44% 50%, rgba(0, 0, 0, 0.85) 35%, transparent 100%);
}
.sl-backdrop-svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
}
.sl-left-stickers {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 39%;
  min-width: 280px;
  max-width: 580px;
  pointer-events: none;
  user-select: none;
  opacity: 0.68;
  transition: opacity 220ms ease;
}
.sl-left-stickers.hidden {
  opacity: 0;
}
.sl-sticker {
  position: absolute;
  font-family: Georgia, 'Times New Roman', serif;
  line-height: 1;
}
/* Postage stamp sticker */
.sl-st-stamp {
  padding: 4px;
  background: rgba(255, 254, 250, 0.85);
  border: 1.5px dashed rgba(35, 91, 75, 0.24);
  border-radius: 5px;
  box-shadow: 0 3px 10px rgba(24, 60, 52, 0.045);
}
.sl-st-stamp-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 48px;
  border: 1px solid rgba(35, 91, 75, 0.14);
  background: rgba(235, 240, 233, 0.34);
  border-radius: 3px;
  gap: 3px;
}
.sl-st-stamp-main {
  font-size: 18px;
  font-weight: 600;
  color: rgba(35, 91, 75, 0.48);
}
.sl-st-stamp-sub {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 7.5px;
  letter-spacing: 0.08em;
  color: rgba(35, 91, 75, 0.34);
}
/* Washi tape strip sticker */
.sl-st-tape {
  padding: 5px 12px;
  font-size: 11px;
  letter-spacing: 0.05em;
  border-radius: 2px;
  background: rgba(226, 234, 224, 0.48);
  border-left: 2px dotted rgba(35, 91, 75, 0.2);
  border-right: 2px dotted rgba(35, 91, 75, 0.2);
  color: rgba(35, 91, 75, 0.5);
  box-shadow: 0 2px 6px rgba(24, 60, 52, 0.035);
}
/* Loose die-cut serif letter stickers */
.sl-st-letter {
  font-size: 26px;
  font-style: italic;
  font-weight: 600;
  color: rgba(35, 91, 75, 0.28);
  text-shadow: 0 2px 6px rgba(24, 60, 52, 0.04);
}
.sl-st-letter.sl-st-lg {
  font-size: 30px;
  font-style: normal;
}
/* Circular postmark sticker */
.sl-st-round-stamp {
  width: 52px;
  height: 52px;
  border-radius: 50%;
  border: 1.2px solid rgba(35, 91, 75, 0.22);
  background: rgba(255, 254, 250, 0.72);
  box-shadow: inset 0 0 0 3px rgba(255, 254, 250, 0.7), inset 0 0 0 4px rgba(35, 91, 75, 0.12);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
}
.sl-st-round-top {
  font-size: 7.5px;
  letter-spacing: 0.08em;
  color: rgba(35, 91, 75, 0.4);
}
.sl-st-round-mid {
  font-size: 17px;
  font-weight: 600;
  color: rgba(35, 91, 75, 0.46);
}
/* Mini memo card sticker */
.sl-st-memo {
  padding: 9px 11px 8px;
  background: rgba(255, 254, 250, 0.86);
  border: 1px solid rgba(197, 212, 190, 0.6);
  border-radius: 6px;
  box-shadow: 0 4px 12px rgba(24, 60, 52, 0.045);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}
.sl-st-memo-pin {
  position: absolute;
  top: -4px;
  left: 50%;
  width: 18px;
  height: 7px;
  transform: translateX(-50%) rotate(-4deg);
  background: rgba(186, 204, 184, 0.55);
  border-radius: 1px;
}
.sl-st-memo-word {
  font-size: 12.5px;
  font-style: italic;
  color: rgba(35, 91, 75, 0.48);
}
.sl-st-memo-line {
  width: 30px;
  height: 1px;
  background: rgba(35, 91, 75, 0.16);
}
/* Small vowel ticket pill */
.sl-st-ticket {
  padding: 5px 11px;
  border-radius: 999px;
  background: rgba(255, 254, 250, 0.82);
  border: 1px solid rgba(35, 91, 75, 0.2);
  font-size: 11px;
  letter-spacing: 0.06em;
  color: rgba(35, 91, 75, 0.48);
  box-shadow: 0 3px 8px rgba(24, 60, 52, 0.04);
}
/* Small square letter tile */
.sl-st-tile {
  width: 28px;
  height: 28px;
  border-radius: 7px;
  background: rgba(255, 254, 250, 0.88);
  border: 1px solid rgba(35, 91, 75, 0.2);
  box-shadow: 0 3px 8px rgba(24, 60, 52, 0.04);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  font-style: italic;
  font-weight: 600;
  color: rgba(35, 91, 75, 0.46);
}
/* Mini A-Z label tag */
.sl-st-tag {
  padding: 4px 10px;
  border-radius: 4px;
  border: 1px dashed rgba(35, 91, 75, 0.22);
  background: rgba(235, 240, 233, 0.38);
  font-size: 10.5px;
  letter-spacing: 0.14em;
  color: rgba(35, 91, 75, 0.46);
}
/* Tiny journal sparkles */
.sl-st-doodle {
  font-size: 13px;
  color: rgba(35, 91, 75, 0.25);
}
.sl-stage.is-narrow .sl-left-stickers {
  width: 30%;
  opacity: 0.5;
}
.sl-stage.is-compact .sl-left-stickers {
  display: none;
}
.sl-stage.is-narrow {
  --sl-edge-x: 16px;
  --sl-left-card-w: min(360px, calc(100% - 32px));
}
.sl-menu-anchor {
  position: absolute;
  left: var(--sl-edge-x);
  top: 18px;
  z-index: 25;
}
.sl-menu-trigger {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: rgba(255, 254, 250, 0.88);
  backdrop-filter: blur(10px);
  color: var(--ink);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 4px 12px rgba(24, 60, 52, 0.06);
  transition: background-color 160ms ease, border-color 160ms ease, box-shadow 160ms ease, color 160ms ease;
}
.sl-menu-trigger svg {
  width: 19px;
  height: 19px;
}
.sl-menu-trigger:hover,
.sl-menu-trigger.active {
  background: var(--paper);
  border-color: #b7c8b1;
  color: var(--green);
  box-shadow: 0 8px 20px rgba(24, 60, 52, 0.11);
}
.sl-weak-pill {
  position: absolute;
  top: 54px;
  z-index: 6;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 4px 10px 4px 11px;
  border-radius: 999px;
  background: rgba(255, 250, 239, 0.94);
  border: 1px solid #e3c89e;
  color: #8b5614;
  font-size: 11.5px;
  font-weight: 600;
  box-shadow: 0 6px 16px -6px rgba(170, 107, 32, 0.2);
}
.sl-weak-dot {
  width: 6.5px;
  height: 6.5px;
  border-radius: 50%;
  background: var(--amber);
}
.sl-weak-exit {
  border: 0;
  border-radius: 999px;
  background: rgba(170, 107, 32, 0.14);
  color: #7d4c10;
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 7px;
  cursor: pointer;
}
.sl-weak-exit:hover {
  background: rgba(170, 107, 32, 0.24);
}
.sl-stage-toast {
  position: absolute;
  left: 50%;
  bottom: 16px;
  transform: translateX(-50%);
  z-index: 22;
  padding: 7px 16px;
  border-radius: 999px;
  background: rgba(255, 254, 250, 0.96);
  border: 1px solid #bdd0b8;
  color: var(--ink);
  font-size: 12px;
  font-weight: 500;
  box-shadow: 0 10px 24px -6px rgba(24, 60, 52, 0.16);
}
.sl-menu-item-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.25;
}
.sl-menu-item-hint {
  font-size: 11px;
  color: var(--muted);
  line-height: 1.25;
  margin-top: 1px;
}

.sl-zone-b-header {
  position: absolute;
  top: 24px;
  z-index: 4;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  letter-spacing: 0.01em;
  text-align: center;
  pointer-events: none;
  transition: left 240ms ease;
}
.sl-zone-b-header span {
  display: block;
  max-width: 100%;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sl-mic-toast {
  position: absolute;
  left: 50%;
  bottom: 16px;
  transform: translateX(-50%);
  z-index: 20;
  padding: 7px 16px;
  border-radius: 999px;
  background: #fdf3e4;
  border: 1px solid #e4cfa9;
  color: var(--amber);
  font-size: 12px;
  box-shadow: 0 8px 20px rgba(24, 60, 52, 0.12);
}
.sl-toast-pop-enter-active {
  transition:
    opacity 180ms cubic-bezier(0.16, 1, 0.3, 1),
    translate 200ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-toast-pop-leave-active {
  transition:
    opacity 120ms ease,
    translate 120ms ease;
}
.sl-toast-pop-enter-from,
.sl-toast-pop-leave-to {
  opacity: 0;
  translate: 0 6px;
}
@media (prefers-reduced-motion: reduce) {
  .sl-toast-pop-enter-from,
  .sl-toast-pop-leave-to {
    translate: 0 0;
  }
}
</style>
