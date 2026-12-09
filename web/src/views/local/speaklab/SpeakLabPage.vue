<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import AcousticStage from './components/AcousticStage.vue'
import ShortcutsModal from './components/ShortcutsModal.vue'
import WordInfoPopover from './components/WordInfoPopover.vue'
import { estimateSentenceDuration, useAudioPlayer } from './composables/useAudioPlayer'
import { useAudioRecorder } from './composables/useAudioRecorder'
import { useSpeakLabStore } from './composables/useSpeakLabStore'
import { useWordPopover } from './composables/useWordPopover'
import type { PendingDraftRecord, RepeatCount, SpeechSentence } from './types'

const store = useSpeakLabStore()
const player = useAudioPlayer()
const recorder = useAudioRecorder()
const wordPopover = useWordPopover()
const historyCardOpen = ref(false)
const evaluating = ref(false)
const restartCountdown = ref<number | null>(null)
let restartTimer: number | null = null
const leftCardMode = ref<'empty' | 'catalog' | 'transcript'>('empty')
const lastLeftMode = ref<'catalog' | 'transcript'>('catalog')
const composerOpen = ref(false)
const transcriptDetailOpen = ref(false)
const fullArticleOpen = ref(false)
const shortcutsOpen = ref(false)
const stageToast = ref<string | null>(null)
const draftSpeechId = ref<string | null>(null)
const pendingDraft = ref<PendingDraftRecord | null>(null)
const measuredDurations = ref<Record<string, number>>({})
let skipNextProgressReset = false
let toastTimer: number | null = null

function showStageToast(message: string) {
  stageToast.value = message
  if (toastTimer !== null) window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => {
    stageToast.value = null
    toastTimer = null
  }, 2800)
}

const pendingDraftForCurrent = computed<PendingDraftRecord | null>(() => {
  const draft = pendingDraft.value
  const doc = store.activeSpeech.value
  const cur = store.currentSentence.value
  if (!draft || !doc || !cur) return null
  if (draft.speechId !== doc.id || draft.sentenceId !== cur.id) return null
  return draft
})

const draftSpeech = computed(() => {
  if (!draftSpeechId.value) return null
  return store.speeches.value.find((s) => s.id === draftSpeechId.value) ?? null
})

function getSentenceDuration(sent: SpeechSentence): number {
  const measured = measuredDurations.value[sent.id]
  if (measured && Number.isFinite(measured) && measured > 0) return measured
  if (sent.ttsDurationSec && Number.isFinite(sent.ttsDurationSec) && sent.ttsDurationSec > 0) {
    return sent.ttsDurationSec
  }
  return estimateSentenceDuration(sent.en)
}

const articleProgress = computed(() => {
  const items = store.visibleSentences.value
  if (!items.length) {
    return {
      durations: [] as number[],
      durationSec: 0,
      currentTimeSec: 0,
      progressRatio: 0,
    }
  }
  const durations = items.map((item) => {
    if (item.originalIndex === store.activeIndex.value && player.durationSec.value > 0) {
      return player.durationSec.value
    }
    return getSentenceDuration(item.sentence)
  })
  const totalDuration = durations.reduce((sum, d) => sum + d, 0)
  const activePos = Math.max(
    0,
    items.findIndex((item) => item.originalIndex === store.activeIndex.value),
  )
  let elapsedBefore = 0
  for (let i = 0; i < activePos; i++) {
    elapsedBefore += durations[i]
  }
  const currentDur = durations[activePos] ?? 0
  const currentTimeSec = elapsedBefore + currentDur * player.progressRatio.value
  const progressRatio = totalDuration > 0 ? Math.max(0, Math.min(1, currentTimeSec / totalDuration)) : 0
  return {
    durations,
    durationSec: totalDuration,
    currentTimeSec,
    progressRatio,
  }
})

const displayProgressRatio = computed(() =>
  store.playMode.value === 'continuous' ? articleProgress.value.progressRatio : player.progressRatio.value,
)
const displayCurrentTimeSec = computed(() =>
  store.playMode.value === 'continuous' ? articleProgress.value.currentTimeSec : player.currentTimeSec.value,
)
const displayDurationSec = computed(() =>
  store.playMode.value === 'continuous' ? articleProgress.value.durationSec : player.durationSec.value,
)

function effectiveRate(): number {
  return store.slowActive.value ? 0.7 : store.speed.value
}

function playCurrentSentence() {
  const doc = store.activeSpeech.value
  const cur = store.currentSentence.value
  if (!doc || !cur) return
  if (recorder.isRecording.value) return
  player.playSentence(cur.en, effectiveRate(), store.repeatCount.value, {
    speechId: doc.id,
    sentenceId: cur.id,
    knownDurationSec: getSentenceDuration(cur),
    shouldContinue: () => store.playMode.value === 'continuous',
    onDurationResolved: (sec) => {
      measuredDurations.value[cur.id] = sec
    },
    onSentenceDone: () => {
      const nextIdx = store.resolveSteppedIndex(1)
      if (nextIdx !== store.activeIndex.value) {
        store.setActiveIndex(nextIdx)
        playCurrentSentence()
      }
    },
  })
}

let resumeAfterSeek = false

function handleSeekStart() {
  if (player.isPlaying.value) {
    resumeAfterSeek = true
    player.stop(false)
  } else {
    resumeAfterSeek = false
  }
}

function handleSeekEnd() {
  if (!resumeAfterSeek) return
  resumeAfterSeek = false
  if (player.progressRatio.value < 0.995) {
    playCurrentSentence()
  }
}

function handleSeek(ratio: number) {
  const clamped = Math.max(0, Math.min(1, ratio))
  if (store.playMode.value !== 'continuous') {
    player.seekTo(clamped)
    return
  }

  const items = store.visibleSentences.value
  const { durations, durationSec: totalDuration } = articleProgress.value
  if (!items.length || totalDuration <= 0) {
    player.seekTo(clamped)
    return
  }

  const targetTime = clamped * totalDuration
  let acc = 0
  let targetPos = items.length - 1
  let localRatio = 1

  for (let i = 0; i < items.length; i++) {
    const dur = durations[i]
    if (targetTime <= acc + dur || i === items.length - 1) {
      targetPos = i
      localRatio = dur > 0 ? Math.max(0, Math.min(1, (targetTime - acc) / dur)) : 0
      break
    }
    acc += dur
  }

  const targetItem = items[targetPos]
  if (targetItem.originalIndex === store.activeIndex.value) {
    player.seekTo(localRatio)
    return
  }

  const wasPlaying = player.isPlaying.value
  wordPopover.close()
  if (
    recorder.pendingSaveSentenceIndex.value !== null &&
    recorder.pendingSaveSentenceIndex.value !== targetItem.originalIndex
  ) {
    recorder.clearPendingAudio()
  }
  skipNextProgressReset = true
  store.setActiveIndex(targetItem.originalIndex)
  player.setSentenceText(targetItem.sentence.en, durations[targetPos], false)
  player.seekTo(localRatio)
  if (wasPlaying) {
    playCurrentSentence()
  }
}

function handleTogglePlay() {
  if (player.isPlaying.value) {
    player.stop(false)
  } else {
    playCurrentSentence()
  }
}

function handleToggleSlow() {
  store.slowActive.value = !store.slowActive.value
  if (store.slowActive.value) {
    store.speed.value = 0.7
    player.seekTo(0)
    playCurrentSentence()
  } else {
    store.speed.value = 1.0
    if (player.isPlaying.value) {
      playCurrentSentence()
    }
  }
}

function handleSpeedUpdate(val: number) {
  store.speed.value = val
  store.slowActive.value = val === 0.7
  if (player.isPlaying.value) {
    playCurrentSentence()
  }
}

function handleRepeatUpdate(val: RepeatCount) {
  store.setRepeatCount(val)
}

function handleTogglePlayMode() {
  store.playMode.value = store.playMode.value === 'single' ? 'continuous' : 'single'
}

async function handleToggleRecord() {
  const doc = store.activeSpeech.value
  const cur = store.currentSentence.value
  if (!doc || !cur) return

  if (recorder.isRecording.value) {
    historyCardOpen.value = true
    evaluating.value = true
    try {
      const { report, audioUrl } = await recorder.stopAndEvaluate(doc.id, cur.id, cur.en, store.activeIndex.value)
      pendingDraft.value = {
        id: `draft-${report.timestamp}-${Math.random().toString(36).slice(2, 6)}`,
        speechId: doc.id,
        sentenceId: cur.id,
        sentenceIndex: store.activeIndex.value,
        report,
        audioUrl,
      }
    } finally {
      evaluating.value = false
    }
  } else {
    player.stop(false)
    await recorder.startRecording()
  }
}

function clearRestartCountdown() {
  if (restartTimer !== null) {
    window.clearInterval(restartTimer)
    restartTimer = null
  }
  restartCountdown.value = null
}

function handleCancelRecord() {
  clearRestartCountdown()
  recorder.cancelRecording()
}

function handleRestartRecord() {
  if (restartTimer !== null) {
    window.clearInterval(restartTimer)
    restartTimer = null
  }
  restartCountdown.value = 3
  if (recorder.isRecording.value) {
    recorder.cancelRecording()
  }
  player.stop(false)
  restartTimer = window.setInterval(async () => {
    if (restartCountdown.value === null) {
      clearRestartCountdown()
      return
    }
    if (restartCountdown.value > 1) {
      restartCountdown.value -= 1
    } else {
      if (restartTimer !== null) {
        window.clearInterval(restartTimer)
        restartTimer = null
      }
      await recorder.startRecording()
      restartCountdown.value = null
    }
  }, 1000)
}

function clearDraftIfDifferent(idx: number) {
  if (recorder.pendingSaveSentenceIndex.value !== null && recorder.pendingSaveSentenceIndex.value !== idx) {
    recorder.clearPendingAudio()
  }
  if (pendingDraft.value && pendingDraft.value.sentenceIndex !== idx) {
    pendingDraft.value = null
  }
}

function handleSelectSentence(idx: number) {
  player.stop(true)
  clearDraftIfDifferent(idx)
  wordPopover.close()
  store.setActiveIndex(idx)
}

function handleStepSentence(delta: number) {
  handleSelectSentence(store.resolveSteppedIndex(delta))
}

async function handleSavePendingAudio() {
  const doc = store.activeSpeech.value
  const draft = pendingDraft.value
  if (doc && draft && draft.speechId === doc.id) {
    const sent = store.sentences.value[draft.sentenceIndex]
    if (!sent || sent.id !== draft.sentenceId) return
    const savedUrl = await recorder.confirmPendingAudio(doc.id, sent.id, draft.report)
    store.recordScore(draft.sentenceIndex, draft.report, savedUrl ?? draft.audioUrl)
    if (savedUrl) {
      store.saveSentenceAudio(draft.sentenceIndex, savedUrl)
    }
    pendingDraft.value = null
    return
  }
  const idx = recorder.pendingSaveSentenceIndex.value
  const sent = idx !== null ? store.sentences.value[idx] : null
  if (!doc || idx === null || !sent) return
  const savedUrl = await recorder.confirmPendingAudio(doc.id, sent.id)
  if (savedUrl) {
    store.saveSentenceAudio(idx, savedUrl)
  }
}

function handleDismissPendingAudio() {
  recorder.clearPendingAudio()
  pendingDraft.value = null
}

function toggleWeakMode() {
  if (store.weakOnly.value) {
    store.weakOnly.value = false
    showStageToast('已退出重点难句强化，恢复展示全部句段')
    return
  }
  if (store.stats.value.weakCount === 0) {
    showStageToast('暂无低分（<75分）或已标记重点句，请在「文章全文」中点击「设为重点句」')
    return
  }
  store.weakOnly.value = true
  const visible = store.visibleSentences.value
  if (visible.length && !visible.some((item) => item.originalIndex === store.activeIndex.value)) {
    handleSelectSentence(visible[0].originalIndex)
  }
  showStageToast(`已开启重点难句强化（共 ${visible.length} 句）`)
}

function handleSwitchLeftMode(mode: 'catalog' | 'transcript') {
  lastLeftMode.value = mode
  leftCardMode.value = mode
  if (mode === 'transcript') {
    composerOpen.value = false
  }
  transcriptDetailOpen.value = false
}

function handleToggleLeftCard() {
  if (leftCardMode.value !== 'empty') {
    handleCloseCatalog()
  } else {
    handleSwitchLeftMode(lastLeftMode.value)
  }
}

function handleMenuAction(key: string) {
  if (key === 'catalog') {
    if (leftCardMode.value === 'catalog') {
      handleCloseCatalog()
    } else {
      handleSwitchLeftMode('catalog')
    }
  } else if (key === 'transcript') {
    if (leftCardMode.value === 'transcript') {
      handleCloseCatalog()
    } else {
      handleSwitchLeftMode('transcript')
    }
  } else if (key === 'translation') {
    store.zhHidden.value = !store.zhHidden.value
    showStageToast(store.zhHidden.value ? '已隐藏中文译文' : '已显示中文译文')
  } else if (key === 'weak') {
    toggleWeakMode()
  } else if (key === 'shortcuts') {
    shortcutsOpen.value = true
  }
}

function handleOpenComposer() {
  leftCardMode.value = 'catalog'
  transcriptDetailOpen.value = false
  draftSpeechId.value = null
  composerOpen.value = true
}

async function handleEditSpeech(speechId: string) {
  player.stop(speechId !== store.activeSpeechId.value)
  recorder.clearPendingAudio()
  wordPopover.close()
  await store.selectSpeech(speechId)
  leftCardMode.value = 'catalog'
  transcriptDetailOpen.value = false
  draftSpeechId.value = speechId
  composerOpen.value = true
}

function handleCloseCatalog() {
  leftCardMode.value = 'empty'
  transcriptDetailOpen.value = false
  composerOpen.value = false
}

function handleSelectTranscriptSentence(idx: number) {
  if (idx === store.activeIndex.value) {
    wordPopover.close()
    transcriptDetailOpen.value = !transcriptDetailOpen.value
    return
  }
  transcriptDetailOpen.value = false
  handleSelectSentence(idx)
}

async function handleMergeTranscriptNext(idx: number) {
  await store.mergeWithNext(idx)
  if (store.activeIndex.value > idx) {
    store.setActiveIndex(idx)
  }
}

async function handleSelectSpeech(speechId: string) {
  if (speechId === store.activeSpeechId.value) return
  player.stop(true)
  handleDismissPendingAudio()
  wordPopover.close()
  await store.selectSpeech(speechId)
}

async function handleDeleteSpeech(speechId: string) {
  if (draftSpeechId.value === speechId) {
    draftSpeechId.value = null
  }
  await store.deleteSpeech(speechId)
}

async function handleFinishComposerPractice(speechId: string) {
  composerOpen.value = false
  await store.selectSpeech(speechId)
}

// Keyboard shortcuts
function onGlobalKeyDown(ev: KeyboardEvent) {
  const target = ev.target as HTMLElement | null
  const tag = target?.tagName
  if (
    tag === 'INPUT' ||
    tag === 'TEXTAREA' ||
    tag === 'SELECT' ||
    target?.isContentEditable ||
    Boolean(target?.closest('[contenteditable="true"]'))
  ) {
    return
  }

  if (ev.key === 'Escape') {
    wordPopover.close()
    historyCardOpen.value = false
    shortcutsOpen.value = false
    if (composerOpen.value) {
      composerOpen.value = false
    } else if (transcriptDetailOpen.value) {
      transcriptDetailOpen.value = false
    } else if (fullArticleOpen.value) {
      fullArticleOpen.value = false
    } else if (leftCardMode.value !== 'empty') {
      leftCardMode.value = 'empty'
    }
    return
  }

  if (composerOpen.value) return

  if (ev.code === 'Space') {
    ev.preventDefault()
    handleTogglePlay()
  } else if (ev.key === 'r' || ev.key === 'R') {
    ev.preventDefault()
    handleToggleRecord()
  } else if (ev.key === 'ArrowLeft') {
    ev.preventDefault()
    handleStepSentence(-1)
  } else if (ev.key === 'ArrowRight') {
    ev.preventDefault()
    handleStepSentence(1)
  } else if (ev.key === 'l' || ev.key === 'L') {
    ev.preventDefault()
    handleToggleSlow()
  } else if (ev.key === 't' || ev.key === 'T') {
    ev.preventDefault()
    handleMenuAction('translation')
  } else if (ev.key === 'k' || ev.key === 'K') {
    ev.preventDefault()
    handleMenuAction('weak')
  } else if (ev.key === '?' || ev.key === 'h' || ev.key === 'H') {
    ev.preventDefault()
    shortcutsOpen.value = !shortcutsOpen.value
  }
}

watch(
  () => store.activeSpeechId.value,
  () => {
    clearRestartCountdown()
    measuredDurations.value = {}
    pendingDraft.value = null
    player.stop(true)
    recorder.clearPendingAudio()
    wordPopover.close()
    wordPopover.clearCache()
  },
)

watch(
  () => [leftCardMode.value, store.activeSpeechId.value, store.sentences.value.length] as const,
  ([mode]) => {
    if (mode === 'transcript') {
      store.ensureAllSpeechWordsLoaded(false)
    }
  },
  { immediate: true },
)

watch(
  () => store.currentSentence.value,
  (cur) => {
    const reset = !skipNextProgressReset
    skipNextProgressReset = false
    if (cur?.en) {
      player.setSentenceText(cur.en, getSentenceDuration(cur), reset)
    }
  },
  { immediate: true },
)

onMounted(() => {
  window.addEventListener('keydown', onGlobalKeyDown)
})

onActivated(() => {
  window.removeEventListener('keydown', onGlobalKeyDown)
  window.addEventListener('keydown', onGlobalKeyDown)
})

onDeactivated(() => {
  window.removeEventListener('keydown', onGlobalKeyDown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onGlobalKeyDown)
  clearRestartCountdown()
  if (toastTimer !== null) {
    window.clearTimeout(toastTimer)
    toastTimer = null
  }
})
</script>

<template>
  <div class="sl-page">
    <div class="sl-workspace">
      <AcousticStage
        :speech-title="store.activeSpeech.value?.title ?? '口语跟读'"
        :speeches="store.speeches.value"
        :active-speech-id="store.activeSpeechId.value"
        :sentences="store.sentences.value"
        :left-card-mode="leftCardMode"
        :composer-open="composerOpen"
        :transcript-detail-open="transcriptDetailOpen"
        :draft-speech="draftSpeech"
        :import-speech-fn="store.importSpeech"
        :replace-sentences-fn="store.replaceSpeechSentences"
        :update-sentence-fn="store.updateSentenceText"
        :merge-next-fn="store.mergeWithNext"
        :split-sentence-fn="store.splitSentenceAt"
        :toggle-key-fn="store.toggleKeySentence"
        :delete-sentence-fn="store.deleteSentence"
        :retranslate-sentence-fn="store.retranslateSentence"
        :retranslate-speech-fn="store.retranslateSpeech"
        :generate-all-tts-fn="store.generateAllSpeechTts"
        :mark-tts-ready-fn="store.markSentenceTtsReady"
        :word-progress="store.speechWordProgress.value"
        :word-cache="store.wordCache.value"
        :word-loading-map="store.wordLoadingMap.value"
        :ensure-word-lookup-fn="store.ensureWordLookup"
        :ensure-sentence-words-fn="store.ensureSentenceWordsLoaded"
        :ensure-all-words-fn="store.ensureAllSpeechWordsLoaded"
        :update-word-audio-meta-fn="store.updateWordAudioMeta"
        :visible-items="store.visibleSentences.value"
        :current-sentence="store.currentSentence.value"
        :active-index="store.activeIndex.value"
        :total-count="store.sentences.value.length"
        :zh-hidden="store.zhHidden.value"
        :weak-only="store.weakOnly.value"
        :weak-count="store.stats.value.weakCount"
        :stage-toast="stageToast"
        :edit-mode="store.editMode.value"
        :is-playing="player.isPlaying.value"
        :is-recording="recorder.isRecording.value"
        :play-energy="player.playEnergy.value"
        :mic-energy="recorder.micEnergy.value"
        :play-bands="player.playBands.value"
        :mic-bands="recorder.micBands.value"
        :progress-ratio="displayProgressRatio"
        :current-time-sec="displayCurrentTimeSec"
        :duration-sec="displayDurationSec"
        :mic-error="recorder.micError.value"
        :no-sound-warning="recorder.noSoundWarning.value"
        :recording-elapsed-sec="recorder.recordingElapsedSec.value"
        :restart-countdown="restartCountdown"
        :evaluating="evaluating"
        :speed="store.speed.value"
        :slow-active="store.slowActive.value"
        :play-mode="store.playMode.value"
        :repeat-count="store.repeatCount.value"
        :pending-audio-url="recorder.pendingAudioUrl.value"
        :pending-save-sentence-index="recorder.pendingSaveSentenceIndex.value"
        :pending-draft="pendingDraftForCurrent"
        :history-open="historyCardOpen"
        :full-article-open="fullArticleOpen"
        :selected-word="wordPopover.open.value ? wordPopover.result.value?.word : null"
        @menu-action="handleMenuAction"
        @toggle-left-card="handleToggleLeftCard"
        @switch-left-mode="handleSwitchLeftMode"
        @select-speech="handleSelectSpeech"
        @edit-speech="handleEditSpeech"
        @delete-speech="handleDeleteSpeech"
        @reorder-speeches="store.reorderSpeeches"
        @open-composer="handleOpenComposer"
        @close-composer="composerOpen = false"
        @close-catalog="handleCloseCatalog"
        @close-transcript-detail="transcriptDetailOpen = false"
        @select-transcript-sentence="handleSelectTranscriptSentence"
        @merge-transcript-next="handleMergeTranscriptNext"
        @set-draft-speech-id="draftSpeechId = $event"
        @finish-composer-practice="handleFinishComposerPractice"
        @select-sentence="handleSelectSentence"
        @step-sentence="handleStepSentence"
        @toggle-play="handleTogglePlay"
        @toggle-record="handleToggleRecord"
        @cancel-record="handleCancelRecord"
        @restart-record="handleRestartRecord"
        @toggle-slow="handleToggleSlow"
        @toggle-play-mode="handleTogglePlayMode"
        @toggle-full-article="fullArticleOpen = !fullArticleOpen"
        @close-full-article="fullArticleOpen = false"
        @toggle-history="historyCardOpen = !historyCardOpen"
        @close-history="historyCardOpen = false"
        @seek-start="handleSeekStart"
        @seek="handleSeek"
        @seek-end="handleSeekEnd"
        @update:speed="handleSpeedUpdate"
        @update:repeat-count="handleRepeatUpdate"
        @click-word="(w, el) => wordPopover.openWord(w, el, store.currentSentence.value?.en ?? '', store.activeSpeechId.value)"
        @clear-word="wordPopover.close"
        @save-edit="(en, zh) => store.updateSentenceText(store.activeIndex.value, en, zh)"
        @merge-next="store.mergeWithNext(store.activeIndex.value)"
        @split-at="(pos) => store.splitSentenceAt(store.activeIndex.value, pos)"
        @delete-self="store.deleteSentence(store.activeIndex.value)"
        @save-pending-audio="handleSavePendingAudio"
        @dismiss-pending-audio="handleDismissPendingAudio"
        @exit-weak-mode="toggleWeakMode"
      />
    </div>

    <WordInfoPopover
      :open="wordPopover.open.value"
      :result="wordPopover.result.value"
      :anchor-rect="wordPopover.anchorRect.value"
      @close="wordPopover.close"
      @replay="(w) => wordPopover.pronounceWord(w, wordPopover.result.value?.audioUrl)"
    />

    <ShortcutsModal :open="shortcutsOpen" @close="shortcutsOpen = false" />
  </div>
</template>

<style scoped>
.sl-page {
  flex: 1;
  min-height: 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.sl-workspace {
  flex: 1;
  min-height: 0;
  display: flex;
  overflow: hidden;
}
</style>
