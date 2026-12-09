<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { Part } from '../../../api/types'
import Icon from '../../../components/Icon.vue'
import PracticeSetup from './components/PracticeSetup.vue'
import PracticeAnswerSheet from './components/PracticeAnswerSheet.vue'
import PracticeSubjectiveEval from './components/PracticeSubjectiveEval.vue'
import WordBankWheel from './components/WordBankWheel.vue'
import {
  PART_LABELS,
  formatDateTime,
  formatDuration,
  usePracticePage,
} from './composables/usePracticePage'
import { summarizeAttemptScores } from './composables/practiceScores'
import { showConfirm } from '../../../composables/useFeedbackPopup'
import './styles/practice.css'

const state = usePracticePage()
const {
  workspace,
  loading,
  busy,
  saving,
  aiBusyPart,
  error,
  notice,
  activeAttempt,
  viewMode,
  activePart,
  paused,
  showAnswerSheet,
  checkMode,
  reviewFilter,
  activeReadingPassageIdx,
  remainingSeconds,
} = state

const audioEl = ref<HTMLAudioElement | null>(null)
const audioRate = ref(1)
const selectedBlankNumber = ref<number | null>(null)
const wheelOpen = ref(false)
const wheelQuestionNumber = ref<number | null>(null)
const wheelPos = ref({ x: 400, y: 300 })
const confirmRevealOpen = ref(false)
const readingCPassageCount = computed(() =>
  Math.max(workspace.value?.sections.reading_c.passages.length || 0, 2),
)

function selectReadingCPassage(idx: number) {
  activeReadingPassageIdx.value = idx
  if (activePart.value !== 'reading_c') {
    state.switchPart('reading_c')
  }
}

const isCurrentPartLocked = computed(() => state.isPartLocked(activePart.value))
const hasCurrentPartAnswers = computed(() => state.partHasStandardAnswers(activePart.value))

const FONT_SIZE_STORAGE_KEY = 'cet_practice_font_size_px'
const DEFAULT_FONT_SIZE = 14
const MIN_FONT_SIZE = 12
const MAX_FONT_SIZE = 22

function loadStoredFontSize(): number {
  try {
    const raw = window.localStorage.getItem(FONT_SIZE_STORAGE_KEY)
    const parsed = raw ? Number.parseInt(raw, 10) : DEFAULT_FONT_SIZE
    if (Number.isFinite(parsed)) {
      return Math.min(MAX_FONT_SIZE, Math.max(MIN_FONT_SIZE, parsed))
    }
  } catch {
    // Ignore storage access errors
  }
  return DEFAULT_FONT_SIZE
}

function saveStoredFontSize(size: number) {
  try {
    window.localStorage.setItem(FONT_SIZE_STORAGE_KEY, String(size))
  } catch {
    // Ignore storage access errors
  }
}

const questionFontSize = ref<number>(loadStoredFontSize())
const questionFontScale = computed(() => questionFontSize.value / DEFAULT_FONT_SIZE)

function adjustFontSize(delta: number) {
  const next = Math.min(MAX_FONT_SIZE, Math.max(MIN_FONT_SIZE, questionFontSize.value + delta))
  if (next === questionFontSize.value) return
  questionFontSize.value = next
  saveStoredFontSize(next)
  void nextTick(() => {
    writingParaRefs.value.forEach(el => resizeWritingTextarea(el))
  })
}

function resetFontSize() {
  if (questionFontSize.value === DEFAULT_FONT_SIZE) return
  questionFontSize.value = DEFAULT_FONT_SIZE
  saveStoredFontSize(DEFAULT_FONT_SIZE)
  void nextTick(() => {
    writingParaRefs.value.forEach(el => resizeWritingTextarea(el))
  })
}

function splitChineseSentences(text: string): string[] {
  const trimmed = text.trim()
  if (!trimmed) return []
  const matches = trimmed.match(/[^。！？]+[。！？]+(?:[”’」』）)]*)?/g)
  if (!matches) return [trimmed]
  const consumed = matches.join('').length
  const rest = trimmed.slice(consumed).trim()
  const list = matches.map(s => s.trim()).filter(Boolean)
  if (rest) list.push(rest)
  return list
}

const translationSentences = computed(() => {
  const paras = workspace.value?.sections.translation.paragraphs || []
  const result: { index: number; paragraphIndex: number; text: string }[] = []
  for (const para of paras) {
    const parts = splitChineseSentences(para.text)
    for (const part of parts) {
      result.push({
        index: result.length + 1,
        paragraphIndex: para.index,
        text: part,
      })
    }
  }
  return result
})

const translationSentenceDrafts = ref<string[]>([])

function syncTranslationDraftsFromAttempt() {
  const count = translationSentences.value.length
  const raw = activeAttempt.value?.subjective_answers.translation?.text || ''
  if (!count) {
    translationSentenceDrafts.value = raw ? [raw] : []
    return
  }
  const next = Array.from({ length: count }, () => '')
  if (raw) {
    const lines = raw.split(/\r?\n/)
    for (let i = 0; i < count - 1; i++) {
      next[i] = lines[i] ?? ''
    }
    if (lines.length >= count) {
      next[count - 1] = lines.slice(count - 1).join('\n')
    }
  }
  translationSentenceDrafts.value = next
}

watch(
  () => [activeAttempt.value?.id, translationSentences.value.length] as const,
  () => {
    syncTranslationDraftsFromAttempt()
  },
  { immediate: true },
)

function onTranslationSentenceInput(idx: number, value: string) {
  if (isCurrentPartLocked.value) return
  const drafts = [...translationSentenceDrafts.value]
  drafts[idx] = value
  translationSentenceDrafts.value = drafts
  const combined = drafts.every(item => !item.trim()) ? '' : drafts.join('\n')
  state.setSubjectiveText('translation', combined)
}

function countEnglishWordsLocal(text: string): number {
  const matches = text.match(/[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?/g)
  return matches ? matches.length : 0
}

const translationAnsweredCount = computed(() =>
  translationSentenceDrafts.value.filter(item => Boolean(item.trim())).length,
)

const writingParagraphs = ref<string[]>([''])
const writingParaRefs = ref<(HTMLTextAreaElement | null)[]>([])

function resizeWritingTextarea(el: HTMLTextAreaElement | null) {
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.max(el.scrollHeight, 30)}px`
}

function setWritingParaRef(el: unknown, idx: number) {
  const target = (el as HTMLTextAreaElement | null) || null
  writingParaRefs.value[idx] = target
  if (target) resizeWritingTextarea(target)
}

function syncWritingParagraphsFromAttempt() {
  const raw = activeAttempt.value?.subjective_answers.writing?.text || ''
  const parts = raw ? raw.split(/\r?\n+/) : ['']
  writingParagraphs.value = parts.length ? parts : ['']
  void nextTick(() => {
    writingParaRefs.value.forEach(el => resizeWritingTextarea(el))
  })
}

watch(
  () => [activeAttempt.value?.id, activePart.value] as const,
  ([attemptId, part]) => {
    if (attemptId && part === 'writing') {
      syncWritingParagraphsFromAttempt()
    }
  },
  { immediate: true },
)

watch(
  () => activeAttempt.value?.id,
  () => {
    syncWritingParagraphsFromAttempt()
  },
)

function commitWritingParagraphs(next: string[]) {
  writingParagraphs.value = next.length ? next : ['']
  const combined = writingParagraphs.value.every(p => !p.trim())
    ? ''
    : writingParagraphs.value.join('\n')
  state.setSubjectiveText('writing', combined)
}

function onWritingParaInput(idx: number, event: Event) {
  if (isCurrentPartLocked.value) return
  const el = event.target as HTMLTextAreaElement
  const val = el.value
  if (/\r?\n/.test(val)) {
    const pieces = val.split(/\r?\n+/)
    const next = [...writingParagraphs.value]
    next.splice(idx, 1, ...pieces)
    commitWritingParagraphs(next)
    void nextTick(() => {
      writingParaRefs.value.forEach(node => resizeWritingTextarea(node))
      const focusIdx = Math.min(idx + pieces.length - 1, writingParagraphs.value.length - 1)
      const target = writingParaRefs.value[focusIdx]
      if (target) {
        target.focus()
        const pos = target.value.length
        target.setSelectionRange(pos, pos)
      }
    })
    return
  }
  const next = [...writingParagraphs.value]
  next[idx] = val
  commitWritingParagraphs(next)
  resizeWritingTextarea(el)
}

function onWritingParaKeydown(idx: number, event: KeyboardEvent) {
  if (isCurrentPartLocked.value) return
  const el = event.target as HTMLTextAreaElement
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    const start = el.selectionStart ?? el.value.length
    const end = el.selectionEnd ?? el.value.length
    const before = el.value.slice(0, start)
    const after = el.value.slice(end)
    const next = [...writingParagraphs.value]
    next.splice(idx, 1, before, after)
    commitWritingParagraphs(next)
    void nextTick(() => {
      resizeWritingTextarea(writingParaRefs.value[idx] || null)
      const nextEl = writingParaRefs.value[idx + 1]
      if (nextEl) {
        resizeWritingTextarea(nextEl)
        nextEl.focus()
        nextEl.setSelectionRange(0, 0)
      }
    })
    return
  }
  if (event.key === 'Backspace' && el.selectionStart === 0 && el.selectionEnd === 0 && idx > 0) {
    event.preventDefault()
    const prevText = writingParagraphs.value[idx - 1] || ''
    const curText = writingParagraphs.value[idx] || ''
    const caretPos = prevText.length
    const next = [...writingParagraphs.value]
    next.splice(idx - 1, 2, prevText + curText)
    commitWritingParagraphs(next)
    void nextTick(() => {
      const prevEl = writingParaRefs.value[idx - 1]
      if (prevEl) {
        resizeWritingTextarea(prevEl)
        prevEl.focus()
        prevEl.setSelectionRange(caretPos, caretPos)
      }
    })
    return
  }
  if (event.key === 'ArrowUp' && el.selectionStart === 0 && el.selectionEnd === 0 && idx > 0) {
    event.preventDefault()
    const prevEl = writingParaRefs.value[idx - 1]
    if (prevEl) {
      prevEl.focus()
      const pos = prevEl.value.length
      prevEl.setSelectionRange(pos, pos)
    }
    return
  }
  if (
    event.key === 'ArrowDown' &&
    el.selectionStart === el.value.length &&
    el.selectionEnd === el.value.length &&
    idx < writingParagraphs.value.length - 1
  ) {
    event.preventDefault()
    const nextEl = writingParaRefs.value[idx + 1]
    if (nextEl) {
      nextEl.focus()
      nextEl.setSelectionRange(0, 0)
    }
  }
}

function focusLastWritingPara() {
  if (isCurrentPartLocked.value) return
  const lastEl = writingParaRefs.value[writingParagraphs.value.length - 1]
  if (lastEl) {
    lastEl.focus()
    const pos = lastEl.value.length
    lastEl.setSelectionRange(pos, pos)
  }
}

type WritingMode = 'direct' | 'bilingual'
type WritingBilingualStep = 'draft' | 'translate'

interface WritingZhSentence {
  index: number
  paragraphIndex: number
  text: string
}

interface StoredWritingBilingual {
  mode: WritingMode
  step: WritingBilingualStep
  zhDraft: string
  sentences: { zh: string; en: string }[]
}

const writingMode = ref<WritingMode>('direct')
const writingBilingualStep = ref<WritingBilingualStep>('draft')
const writingZhDraft = ref('')
const writingZhTranslations = ref<string[]>([])
const writingSavedPairs = ref<{ zh: string; en: string }[]>([])
const writingBilingualRefs = ref<(HTMLTextAreaElement | null)[]>([])

function setWritingBilingualRef(el: unknown, idx: number) {
  writingBilingualRefs.value[idx] = (el as HTMLTextAreaElement | null) || null
}

const writingZhSentences = computed<WritingZhSentence[]>(() => {
  const raw = writingZhDraft.value.trim()
  if (!raw) return []
  const paras = raw.split(/\r?\n+/).map(p => p.trim()).filter(Boolean)
  const result: WritingZhSentence[] = []
  paras.forEach((paraText, pIdx) => {
    const parts = splitChineseSentences(paraText)
    for (const part of parts) {
      result.push({
        index: result.length + 1,
        paragraphIndex: pIdx,
        text: part,
      })
    }
  })
  return result
})

const writingZhCharCount = computed(() =>
  writingZhDraft.value.replace(/\s+/g, '').length,
)

const writingBilingualTranslatedCount = computed(() =>
  writingZhTranslations.value.filter(t => Boolean(t.trim())).length,
)

function writingBilingualStorageKey(attemptId: string): string {
  return `cet_writing_bilingual_${attemptId}`
}

function alignTranslationsWithSentences(
  sentences: WritingZhSentence[],
  pairs: { zh: string; en: string }[],
): string[] {
  const unused = pairs.map((p, idx) => ({ ...p, idx, used: false }))
  return sentences.map((sent, sIdx) => {
    const exact = unused.find(item => !item.used && item.zh === sent.text)
    if (exact) {
      exact.used = true
      return exact.en
    }
    const fallback = unused[sIdx]
    if (fallback && !fallback.used) {
      fallback.used = true
      return fallback.en
    }
    return ''
  })
}

function saveWritingBilingualState() {
  const attemptId = activeAttempt.value?.id
  if (!attemptId) return
  const pairs = writingZhSentences.value.map((sent, idx) => ({
    zh: sent.text,
    en: writingZhTranslations.value[idx] || '',
  }))
  writingSavedPairs.value = pairs
  const payload: StoredWritingBilingual = {
    mode: writingMode.value,
    step: writingBilingualStep.value,
    zhDraft: writingZhDraft.value,
    sentences: pairs,
  }
  try {
    window.localStorage.setItem(writingBilingualStorageKey(attemptId), JSON.stringify(payload))
  } catch {
    // Ignore storage access errors
  }
}

function loadWritingBilingualState() {
  const attemptId = activeAttempt.value?.id
  if (!attemptId) {
    writingMode.value = 'direct'
    writingBilingualStep.value = 'draft'
    writingZhDraft.value = ''
    writingZhTranslations.value = []
    writingSavedPairs.value = []
    return
  }
  try {
    const raw = window.localStorage.getItem(writingBilingualStorageKey(attemptId))
    if (!raw) {
      writingMode.value = 'direct'
      writingBilingualStep.value = 'draft'
      writingZhDraft.value = ''
      writingZhTranslations.value = []
      writingSavedPairs.value = []
      return
    }
    const parsed = JSON.parse(raw) as Partial<StoredWritingBilingual>
    writingMode.value = parsed.mode === 'bilingual' ? 'bilingual' : 'direct'
    writingBilingualStep.value = parsed.step === 'translate' ? 'translate' : 'draft'
    writingZhDraft.value = typeof parsed.zhDraft === 'string' ? parsed.zhDraft : ''
    const pairs = Array.isArray(parsed.sentences)
      ? parsed.sentences.filter(
          (item): item is { zh: string; en: string } =>
            Boolean(item) && typeof item.zh === 'string' && typeof item.en === 'string',
        )
      : []
    writingSavedPairs.value = pairs
    writingZhTranslations.value = alignTranslationsWithSentences(writingZhSentences.value, pairs)
  } catch {
    writingMode.value = 'direct'
    writingBilingualStep.value = 'draft'
    writingZhDraft.value = ''
    writingZhTranslations.value = []
    writingSavedPairs.value = []
  }
}

watch(
  () => activeAttempt.value?.id,
  () => {
    loadWritingBilingualState()
  },
  { immediate: true },
)

function buildCombinedBilingualEnglish(): string {
  const sents = writingZhSentences.value
  if (!sents.length) return ''
  const paraMap = new Map<number, string[]>()
  sents.forEach((s, idx) => {
    const en = (writingZhTranslations.value[idx] || '').trim()
    if (!en) return
    const list = paraMap.get(s.paragraphIndex) || []
    list.push(en)
    paraMap.set(s.paragraphIndex, list)
  })
  if (!paraMap.size) return ''
  const paras: string[] = []
  const maxPara = Math.max(...sents.map(s => s.paragraphIndex))
  for (let p = 0; p <= maxPara; p++) {
    const joined = (paraMap.get(p) || []).join(' ').trim()
    if (joined) paras.push(joined)
  }
  return paras.join('\n')
}

const writingBilingualPreviewParas = computed(() => {
  const combined = buildCombinedBilingualEnglish()
  return combined ? combined.split(/\r?\n+/).filter(Boolean) : []
})

function setWritingMode(mode: WritingMode) {
  if (mode === writingMode.value) return
  writingMode.value = mode
  if (mode === 'direct') {
    syncWritingParagraphsFromAttempt()
  } else {
    writingZhTranslations.value = alignTranslationsWithSentences(
      writingZhSentences.value,
      writingSavedPairs.value,
    )
  }
  saveWritingBilingualState()
}

function onWritingZhDraftInput(value: string) {
  if (isCurrentPartLocked.value) return
  writingZhDraft.value = value
  writingZhTranslations.value = alignTranslationsWithSentences(
    writingZhSentences.value,
    writingSavedPairs.value,
  )
  saveWritingBilingualState()
}

function enterBilingualTranslateStep() {
  if (!writingZhSentences.value.length) return
  writingZhTranslations.value = alignTranslationsWithSentences(
    writingZhSentences.value,
    writingSavedPairs.value,
  )
  writingBilingualStep.value = 'translate'
  saveWritingBilingualState()
  void nextTick(() => {
    const firstEmpty = writingZhTranslations.value.findIndex(t => !t.trim())
    const targetIdx = firstEmpty >= 0 ? firstEmpty : 0
    writingBilingualRefs.value[targetIdx]?.focus()
  })
}

function backToZhDraftStep() {
  writingBilingualStep.value = 'draft'
  saveWritingBilingualState()
}

function onWritingBilingualInput(idx: number, value: string) {
  if (isCurrentPartLocked.value) return
  const next = [...writingZhTranslations.value]
  next[idx] = value
  writingZhTranslations.value = next
  saveWritingBilingualState()
  state.setSubjectiveText('writing', buildCombinedBilingualEnglish())
}

function onWritingBilingualKeydown(idx: number, event: KeyboardEvent) {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    const nextEl = writingBilingualRefs.value[idx + 1]
    if (nextEl) nextEl.focus()
  }
}

function onClickEarlyCheck() {
  if (isCurrentPartLocked.value) return
  if (!hasCurrentPartAnswers.value) {
    void state.revealCurrentPartAnswers()
    return
  }
  confirmRevealOpen.value = true
}
let longPressTimer: number | null = null

function cancelLongPress() {
  if (longPressTimer !== null) {
    window.clearTimeout(longPressTimer)
    longPressTimer = null
  }
  window.removeEventListener('pointerup', cancelLongPress, true)
  window.removeEventListener('pointercancel', cancelLongPress, true)
}

function startBlankPress(num: number, event: PointerEvent) {
  if (isCurrentPartLocked.value) return
  if (event.button !== 0 && event.pointerType === 'mouse') return
  cancelLongPress()
  wheelOpen.value = false
  window.getSelection()?.removeAllRanges()
  window.addEventListener('pointerup', cancelLongPress, true)
  window.addEventListener('pointercancel', cancelLongPress, true)
  longPressTimer = window.setTimeout(() => {
    cancelLongPress()
    window.getSelection()?.removeAllRanges()
    selectedBlankNumber.value = num
    wheelQuestionNumber.value = num
    wheelPos.value = { x: event.clientX, y: event.clientY }
    wheelOpen.value = true
  }, 250)
}

function openWheelImmediate(num: number, event: MouseEvent) {
  if (isCurrentPartLocked.value) return
  cancelLongPress()
  window.getSelection()?.removeAllRanges()
  selectedBlankNumber.value = num
  wheelQuestionNumber.value = num
  wheelPos.value = { x: event.clientX, y: event.clientY }
  wheelOpen.value = true
}

function advanceNextUnfilledBlank(fromNum: number) {
  const list = workspace.value?.sections.reading_a.questions || []
  const idx = list.findIndex(q => q.number === fromNum)
  const ordered = idx >= 0 ? [...list.slice(idx + 1), ...list.slice(0, idx)] : list
  const next = ordered.find(q => !activeAttempt.value?.objective_answers[String(q.number)])
  if (next) {
    selectedBlankNumber.value = next.number
  }
}

function wordBankText(label?: string): string {
  if (!label) return ''
  const found = workspace.value?.sections.reading_a.word_bank.find(w => w.label === label)
  return found ? `${found.label}. ${found.content}` : label
}

function earlyCheckInfo(num: number) {
  const std = workspace.value?.standard_answers.objective[String(num)]
  const userAns = (activeAttempt.value?.objective_answers[String(num)] || '').trim().toUpperCase()
  if (!std || !std.answer) {
    return { hasKey: false, correctAnswer: '', userAnswer: userAns, status: 'no_key' as const, explanation: '' }
  }
  const correctAns = std.answer.trim().toUpperCase()
  const status = !userAns ? ('unanswered' as const) : userAns === correctAns ? ('correct' as const) : ('wrong' as const)
  return {
    hasKey: true,
    correctAnswer: correctAns,
    userAnswer: userAns,
    status,
    explanation: std.explanation_zh || '',
  }
}

function onRateChange() {
  if (audioEl.value) {
    audioEl.value.playbackRate = audioRate.value
  }
}

const questionGroups = computed<{ part: Part; numbers: number[] }[]>(() => {
  if (!workspace.value || !activeAttempt.value) return []
  return activeAttempt.value.selected_parts.map(part => {
    const sec = workspace.value!.sections[part]
    if (part === 'listening' || part === 'reading_a' || part === 'reading_b') {
      return { part, numbers: (sec as { questions: { number: number }[] }).questions.map(q => q.number) }
    }
    if (part === 'reading_c') {
      const nums = workspace.value!.sections.reading_c.passages.flatMap(p => p.questions.map(q => q.number))
      return { part, numbers: nums }
    }
    return { part, numbers: [] }
  })
})

const usedWordBankLabels = computed(() => {
  const used = new Set<string>()
  if (!workspace.value || !activeAttempt.value) return used
  for (const q of workspace.value.sections.reading_a.questions) {
    const ans = activeAttempt.value.objective_answers[String(q.number)]
    if (ans) used.add(ans)
  }
  return used
})

function jumpToQuestion(part: Part, num: number) {
  state.switchPart(part)
  if (part === 'reading_c' && workspace.value) {
    const idx = workspace.value.sections.reading_c.passages.findIndex(p =>
      p.questions.some(q => q.number === num),
    )
    if (idx >= 0) activeReadingPassageIdx.value = idx
  }
  window.setTimeout(() => {
    document.getElementById(`practice-q-${num}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, 40)
}

function fillWordBankToSelectedBlank(label: string) {
  if (isCurrentPartLocked.value) return
  if (selectedBlankNumber.value === null) return
  const current = selectedBlankNumber.value
  state.setObjectiveAnswer(current, label)
  if (activeAttempt.value?.objective_answers[String(current)]) {
    advanceNextUnfilledBlank(current)
  }
}

function selectFromWheel(label: string) {
  if (wheelQuestionNumber.value === null) return
  const num = wheelQuestionNumber.value
  state.setObjectiveAnswer(num, label)
  wheelOpen.value = false
  advanceNextUnfilledBlank(num)
}

async function confirmSubmit() {
  if (!activeAttempt.value) return
  const totalObj = questionGroups.value.reduce((acc, g) => acc + g.numbers.length, 0)
  const answeredObj = Object.keys(activeAttempt.value.objective_answers).length
  const unans = Math.max(0, totalObj - answeredObj)
  const msg = unans > 0
    ? `当前还有 ${unans} 道客观题未作答，确认现在交卷并保存记录吗？`
    : '确认现在交卷并保存本次作答记录吗？'
  const confirmed = await showConfirm({
    title: '确认交卷',
    message: msg,
    tone: unans > 0 ? 'warn' : 'confirm',
    confirmText: '确认交卷',
    cancelText: '继续作答',
    confirmVariant: 'primary',
  })
  if (confirmed) {
    void state.submitAttempt()
  }
}

const reviewObjectiveItems = computed(() => {
  const res = activeAttempt.value?.objective_result
  if (!res) return []
  const items = Object.values(res.items).sort((a, b) => a.number - b.number)
  if (reviewFilter.value === 'wrong') {
    return items.filter(i => i.status === 'wrong' || i.status === 'unanswered')
  }
  if (reviewFilter.value === 'no_key') {
    return items.filter(i => i.status === 'no_answer_key')
  }
  return items
})

const currentPassage = computed(() => {
  const passages = workspace.value?.sections.reading_c.passages || []
  return passages[activeReadingPassageIdx.value] || passages[0] || null
})

const reviewScoreSummary = computed(() => {
  if (!activeAttempt.value || activeAttempt.value.status !== 'submitted') return null
  return summarizeAttemptScores(activeAttempt.value, workspace.value?.rubrics)
})
</script>

<template>
  <section class="workspace-page practice-page" aria-labelledby="practice-page-title">
    <header class="practice-header">
      <div class="practice-title">
        <button type="button" class="icon-button" aria-label="返回试卷库" title="返回试卷库" @click="state.backToLibrary">
          <Icon name="previous" />
        </button>
        <div>
          <h1 id="practice-page-title">在线答题</h1>
          <p>{{ workspace?.exam.title || '正在读取试卷…' }}</p>
        </div>
      </div>

      <nav v-if="viewMode === 'answering' && activeAttempt" class="practice-part-tabs" aria-label="切换答题板块">
        <template v-for="part in activeAttempt.selected_parts" :key="part">
          <template v-if="part === 'reading_c'">
            <button
              v-for="idx in readingCPassageCount"
              :key="`reading_c_${idx - 1}`"
              type="button"
              class="practice-part-tab"
              :class="{
                active: activePart === 'reading_c' && activeReadingPassageIdx === idx - 1,
                unavailable: !workspace?.sections.reading_c?.available,
              }"
              @click="selectReadingCPassage(idx - 1)"
            >
              仔细阅读 {{ idx }}
            </button>
          </template>
          <button
            v-else
            type="button"
            class="practice-part-tab"
            :class="{ active: activePart === part, unavailable: !workspace?.sections[part]?.available }"
            @click="state.switchPart(part)"
          >
            {{ PART_LABELS[part] }}
          </button>
        </template>
      </nav>

      <div class="practice-header-actions">
        <template v-if="viewMode === 'answering' && activeAttempt">
          <div class="practice-font-control" role="group" aria-label="题目字号调节">
            <button
              type="button"
              class="practice-font-btn"
              :disabled="questionFontSize <= MIN_FONT_SIZE"
              title="缩小题目字号"
              aria-label="缩小题目字号"
              @click="adjustFontSize(-1)"
            >
              A-
            </button>
            <button
              type="button"
              class="practice-font-value"
              :title="`当前基准字号 ${questionFontSize}px（点击恢复默认 14px）`"
              aria-label="恢复默认字号"
              @click="resetFontSize"
            >
              {{ questionFontSize }}px
            </button>
            <button
              type="button"
              class="practice-font-btn"
              :disabled="questionFontSize >= MAX_FONT_SIZE"
              title="放大题目字号"
              aria-label="放大题目字号"
              @click="adjustFontSize(1)"
            >
              A+
            </button>
          </div>
          <span
            class="practice-timer-pill"
            :class="{
              paused,
              warning: remainingSeconds !== null && remainingSeconds <= 300,
            }"
            title="当前用时 / 剩余时间"
          >
            {{
              remainingSeconds !== null
                ? `剩余 ${formatDuration(remainingSeconds)}`
                : `已用 ${formatDuration(activeAttempt.elapsed_seconds)}`
            }}
          </span>
          <button type="button" class="secondary-button" @click="state.togglePause">
            {{ paused ? '继续计时' : '暂停' }}
          </button>
          <button type="button" class="secondary-button" @click="showAnswerSheet = !showAnswerSheet">
            {{ showAnswerSheet ? '隐藏答题卡' : '答题卡' }}
          </button>
          <button
            v-if="activeAttempt.mode === 'free'"
            type="button"
            class="secondary-button"
            :class="{ 'is-check-active': isCurrentPartLocked }"
            :disabled="isCurrentPartLocked"
            @click="onClickEarlyCheck"
          >
            {{ isCurrentPartLocked ? '本板块已校对（已锁定）' : hasCurrentPartAnswers ? '提前校对' : '暂无答案' }}
          </button>
          <button type="button" class="secondary-button" :disabled="saving" @click="state.saveProgress(false)">
            {{ saving ? '保存中…' : '暂存进度' }}
          </button>
          <button type="button" class="primary-button" :disabled="busy" @click="confirmSubmit">
            {{ busy ? '交卷中…' : '交卷' }}
          </button>
          <button type="button" class="text-button" @click="state.openSetupView">切换/记录</button>
        </template>

        <template v-else-if="viewMode === 'review' && activeAttempt">
          <button type="button" class="secondary-button" @click="state.openSetupView">返回记录列表</button>
        </template>
      </div>
    </header>

    <div v-if="loading && !workspace" class="answers-loading">
      <span class="spinner"></span>
      <h2>正在加载试卷答题工作台</h2>
    </div>

    <div v-else-if="error && !workspace" class="answers-loading">
      <h2>暂时无法读取该试卷</h2>
      <p>{{ error }}</p>
      <button type="button" class="secondary-button" @click="state.load">重试</button>
    </div>

    <PracticeSetup
      v-else-if="workspace && viewMode === 'setup'"
      :workspace="workspace"
      :busy="busy"
      @start="state.startNewAttempt"
      @open="state.openAttempt"
      @remove="state.deleteAttempt"
    />

    <!-- Active Answering View -->
    <div
      v-else-if="workspace && activeAttempt && viewMode === 'answering'"
      class="practice-workspace"
      :class="{ 'no-sheet': !showAnswerSheet }"
      :style="{ '--practice-font-scale': String(questionFontScale) }"
    >
      <!-- Left Pane: Material / Audio / Prompt -->
      <section class="practice-pane" aria-label="试卷材料区">
        <div class="practice-pane-head">
          <h2>{{ PART_LABELS[activePart] }} · 材料</h2>
          <span style="font-size:12px;color:var(--muted)">
            本板块已用 {{ formatDuration(activeAttempt.part_durations[activePart] || 0) }}
          </span>
        </div>

        <div class="practice-pane-body">
          <!-- Writing Material -->
          <template v-if="activePart === 'writing'">
            <p v-if="workspace.sections.writing.directions" class="practice-writing-prompt">
              {{ workspace.sections.writing.directions }}
            </p>
            <div v-for="(fig, i) in workspace.sections.writing.figures" :key="i">
              <img :src="fig.url" :alt="fig.description" style="max-width:100%;border-radius:8px;border:1px solid var(--line)" />
            </div>
            <div v-if="!workspace.sections.writing.available" style="color:var(--muted);font-size:13px">
              本套试卷暂未提取作文题干。
            </div>
          </template>

          <!-- Listening Material -->
          <template v-else-if="activePart === 'listening'">
            <div v-if="workspace.sections.listening.audio" class="practice-audio-bar">
              <div style="display:flex;justify-content:space-between;align-items:center;font-size:13px">
                <strong>听力音频：{{ workspace.sections.listening.audio.filename }}</strong>
                <label style="font-size:12px">
                  倍速
                  <select v-model.number="audioRate" style="margin-left:4px" @change="onRateChange">
                    <option :value="0.8">0.8x</option>
                    <option :value="1">1.0x</option>
                    <option :value="1.2">1.2x</option>
                    <option :value="1.5">1.5x</option>
                  </select>
                </label>
              </div>
              <audio
                ref="audioEl"
                controls
                :src="workspace.sections.listening.audio.url"
                style="width:100%"
                @loadedmetadata="onRateChange"
              ></audio>
              <p v-if="workspace.sections.listening.audio.shared_with.length" style="margin:0;font-size:12px;color:var(--muted)">
                提示：该音频与 {{ workspace.sections.listening.audio.shared_with.join('、') }} 共用。
              </p>
            </div>
            <div v-else class="practice-directions">
              本套试卷暂未挂载听力音频文件。
            </div>
            <div v-if="workspace.sections.listening.omitted_note" class="practice-directions">
              {{ workspace.sections.listening.omitted_note }}
            </div>
            <div style="font-size:13px;color:var(--muted)">
              请点击右侧选项作答（1–25 题）。交卷后系统将完整保留你的听力作答记录。
            </div>
          </template>

          <!-- Reading A Material -->
          <template v-else-if="activePart === 'reading_a'">
            <div v-if="workspace.sections.reading_a.directions" class="practice-directions">
              {{ workspace.sections.reading_a.directions }}
            </div>
            <p
              v-for="para in workspace.sections.reading_a.paragraphs"
              :key="para.index"
              class="practice-paragraph indent"
            >
              {{ para.text }}
            </p>
            <div v-if="workspace.sections.reading_a.word_bank.length">
              <div style="font-size:12px;color:var(--muted);margin-bottom:6px">
                <template v-if="selectedBlankNumber !== null">
                  正在为 <strong style="color:var(--green)">第 {{ selectedBlankNumber }} 空</strong> 选词，点击下方词汇即可填入：
                </template>
                <template v-else>
                  点击右侧任意卡片后，在此点选词汇（也可在卡片上长按或右键呼出轮盘）：
                </template>
              </div>
              <div class="practice-wordbank">
                <button
                  v-for="wb in workspace.sections.reading_a.word_bank"
                  :key="wb.label"
                  type="button"
                  class="practice-wordbank-item"
                  :disabled="isCurrentPartLocked"
                  :class="{
                    used: usedWordBankLabels.has(wb.label),
                    selected: selectedBlankNumber !== null && activeAttempt.objective_answers[String(selectedBlankNumber)] === wb.label,
                  }"
                  @click="fillWordBankToSelectedBlank(wb.label)"
                >
                  <strong>{{ wb.label }}</strong>
                  <span>{{ wb.content }}</span>
                </button>
              </div>
            </div>
          </template>

          <!-- Reading B Material -->
          <template v-else-if="activePart === 'reading_b'">
            <div v-if="workspace.sections.reading_b.directions" class="practice-directions">
              {{ workspace.sections.reading_b.directions }}
            </div>
            <h3 v-if="workspace.sections.reading_b.passage_title" class="practice-passage-title">
              {{ workspace.sections.reading_b.passage_title }}
            </h3>
            <p
              v-for="para in workspace.sections.reading_b.paragraphs"
              :key="para.index"
              class="practice-paragraph"
            >
              <span v-if="para.label" class="practice-paragraph-label">[{{ para.label }}]</span>
              {{ para.text }}
            </p>
          </template>

          <!-- Reading C Material -->
          <template v-else-if="activePart === 'reading_c'">
            <template v-if="currentPassage">
              <div v-if="currentPassage.intro" class="practice-directions">{{ currentPassage.intro }}</div>
              <h3 v-if="currentPassage.title" class="practice-passage-title">{{ currentPassage.title }}</h3>
              <p
                v-for="para in currentPassage.paragraphs"
                :key="para.index"
                class="practice-paragraph indent"
              >
                {{ para.text }}
              </p>
            </template>
          </template>

          <!-- Translation Material -->
          <template v-else-if="activePart === 'translation'">
            <div v-if="workspace.sections.translation.directions" class="practice-directions">
              {{ workspace.sections.translation.directions }}
            </div>
            <p
              v-for="para in workspace.sections.translation.paragraphs"
              :key="para.index"
              class="practice-paragraph practice-translation-paragraph indent"
            >
              {{ para.text }}
            </p>
          </template>
        </div>
      </section>

      <!-- Right Pane: Questions or Subjective Editor -->
      <section class="practice-pane" aria-label="答题区">
        <div class="practice-pane-head">
          <h2>{{ PART_LABELS[activePart] }} · 作答</h2>
          <span style="font-size:12px;color:var(--muted)">
            {{
              activePart === 'translation'
                ? (translationSentences.length ? `共 ${translationSentences.length} 句 · 逐句作答` : '实时自动统计词数')
                : activePart === 'writing'
                  ? '实时自动统计词数'
                  : '点击选项作答，可标记存疑或排除干扰项'
            }}
          </span>
        </div>

        <div class="practice-pane-body">
          <!-- Writing Editor -->
          <template v-if="activePart === 'writing'">
            <div class="practice-writing-mode-bar">
              <div class="practice-writing-mode-tabs" role="tablist" aria-label="作文写作模式">
                <button
                  type="button"
                  role="tab"
                  class="practice-writing-mode-tab"
                  :class="{ active: writingMode === 'direct' }"
                  :aria-selected="writingMode === 'direct'"
                  @click="setWritingMode('direct')"
                >
                  直接英文写作
                </button>
                <button
                  type="button"
                  role="tab"
                  class="practice-writing-mode-tab"
                  :class="{ active: writingMode === 'bilingual' }"
                  :aria-selected="writingMode === 'bilingual'"
                  @click="setWritingMode('bilingual')"
                >
                  先写中文再逐句翻译
                </button>
              </div>
              <span class="practice-writing-step-hint">
                <template v-if="writingMode === 'direct'">
                  分段落撰写英文作文
                </template>
                <template v-else-if="writingBilingualStep === 'draft'">
                  第 1 步：撰写中文草稿，系统自动按句拆分
                </template>
                <template v-else>
                  第 2 步：对照中文逐句英译（Ctrl+Enter 跳转下一句）
                </template>
              </span>
            </div>

            <template v-if="writingMode === 'direct'">
              <div
                class="practice-essay-editor"
                :class="{ 'is-locked': isCurrentPartLocked }"
                @click.self="focusLastWritingPara"
              >
                <div
                  v-for="(para, idx) in writingParagraphs"
                  :key="idx"
                  class="practice-essay-para-row"
                >
                  <span class="practice-essay-para-tag">P{{ idx + 1 }}</span>
                  <textarea
                    :ref="el => setWritingParaRef(el, idx)"
                    class="practice-essay-para-input"
                    rows="1"
                    :readonly="isCurrentPartLocked"
                    :disabled="isCurrentPartLocked"
                    :value="para"
                    :placeholder="idx === 0 ? '在此撰写你的英文作文（按 Enter 切换下一段）…' : `撰写第 ${idx + 1} 段…`"
                    @input="onWritingParaInput(idx, $event)"
                    @keydown="onWritingParaKeydown(idx, $event)"
                  />
                </div>
              </div>
              <div class="practice-word-stat">
                <span>
                  当前词数：<strong>{{ activeAttempt.subjective_answers.writing?.word_count || 0 }}</strong> 词
                  · 共 <strong>{{ writingParagraphs.length }}</strong> 段（按 Enter 切换段落）
                </span>
                <span v-if="workspace.sections.writing.word_limit.min">
                  建议不少于 {{ workspace.sections.writing.word_limit.min }} 词
                  <template v-if="workspace.sections.writing.word_limit.max">
                    ，不超过 {{ workspace.sections.writing.word_limit.max }} 词
                  </template>
                </span>
              </div>
            </template>

            <template v-else>
              <!-- Step 1: Write Chinese Draft -->
              <div v-if="writingBilingualStep === 'draft'" class="practice-writing-zh-box">
                <div class="practice-writing-zh-head">
                  <strong>中文草稿 / 提纲</strong>
                  <span>已写 {{ writingZhCharCount }} 字 · 识别 {{ writingZhSentences.length }} 句</span>
                </div>
                <textarea
                  class="practice-writing-zh-textarea"
                  rows="9"
                  :readonly="isCurrentPartLocked"
                  :disabled="isCurrentPartLocked"
                  :value="writingZhDraft"
                  placeholder="先用中文顺畅地写出你的作文内容。按句号（。！？）自动分句，换行将保留为英文段落分段…"
                  @input="onWritingZhDraftInput(($event.target as HTMLTextAreaElement).value)"
                />
                <div class="practice-writing-zh-actions">
                  <span style="font-size:12px;color:var(--muted)">
                    提示：写完中文后点击右侧按钮，即可逐句对照写出英文。
                  </span>
                  <button
                    type="button"
                    class="primary-button"
                    :disabled="!writingZhSentences.length"
                    @click="enterBilingualTranslateStep"
                  >
                    {{ writingBilingualTranslatedCount > 0 ? '继续逐句翻译 →' : '开始逐句翻译 →' }}
                  </button>
                </div>
              </div>

              <!-- Step 2: Translate Sentence by Sentence -->
              <template v-else>
                <div class="practice-writing-bilingual-bar">
                  <span>
                    已翻译 <strong>{{ writingBilingualTranslatedCount }}</strong> / {{ writingZhSentences.length }} 句
                    · 英文共 <strong>{{ activeAttempt.subjective_answers.writing?.word_count || 0 }}</strong> 词
                  </span>
                  <button
                    type="button"
                    class="secondary-button"
                    style="padding:4px 10px;font-size:12px"
                    :disabled="isCurrentPartLocked"
                    @click="backToZhDraftStep"
                  >
                    ← 修改中文草稿
                  </button>
                </div>

                <div class="practice-translation-list">
                  <div
                    v-for="(sent, idx) in writingZhSentences"
                    :key="`${sent.paragraphIndex}-${sent.index}`"
                    class="practice-translation-item"
                    :class="{ 'is-filled': Boolean((writingZhTranslations[idx] || '').trim()) }"
                  >
                    <div class="practice-translation-item-head">
                      <div style="display:flex;align-items:center;gap:6px">
                        <span class="practice-translation-badge">第 {{ sent.index }} 句</span>
                        <span class="practice-essay-para-tag" style="margin-top:0">P{{ sent.paragraphIndex + 1 }}</span>
                      </div>
                      <span class="practice-translation-wc">
                        {{ countEnglishWordsLocal(writingZhTranslations[idx] || '') }} 词
                      </span>
                    </div>
                    <p class="practice-translation-zh">{{ sent.text }}</p>
                    <textarea
                      :ref="el => setWritingBilingualRef(el, idx)"
                      class="practice-translation-input"
                      rows="2"
                      :readonly="isCurrentPartLocked"
                      :disabled="isCurrentPartLocked"
                      :value="writingZhTranslations[idx] || ''"
                      :placeholder="`对照上方中文，写出第 ${sent.index} 句的英文…`"
                      @input="onWritingBilingualInput(idx, ($event.target as HTMLTextAreaElement).value)"
                      @keydown="onWritingBilingualKeydown(idx, $event)"
                    />
                  </div>
                </div>

                <details v-if="writingBilingualPreviewParas.length" class="practice-writing-preview">
                  <summary>查看合成后的完整英文作文（{{ activeAttempt.subjective_answers.writing?.word_count || 0 }} 词）</summary>
                  <div class="practice-writing-preview-body">
                    <p v-for="(para, pIdx) in writingBilingualPreviewParas" :key="pIdx">{{ para }}</p>
                  </div>
                </details>
              </template>

              <div class="practice-word-stat">
                <span>
                  当前英文词数：<strong>{{ activeAttempt.subjective_answers.writing?.word_count || 0 }}</strong> 词
                  · 中文草稿已自动保存于本机
                </span>
                <span v-if="workspace.sections.writing.word_limit.min">
                  建议不少于 {{ workspace.sections.writing.word_limit.min }} 词
                  <template v-if="workspace.sections.writing.word_limit.max">
                    ，不超过 {{ workspace.sections.writing.word_limit.max }} 词
                  </template>
                </span>
              </div>
            </template>
            <div v-if="isCurrentPartLocked && activeAttempt.mode === 'free'" class="practice-early-check">
              <strong>参考范文校对：</strong>
              <template v-if="workspace.standard_answers.writing?.sample_essay">
                <div v-if="workspace.standard_answers.writing.sample_essay.title_en" style="font-weight:700;margin-top:4px">
                  {{ workspace.standard_answers.writing.sample_essay.title_en }}
                </div>
                <p v-for="para in workspace.standard_answers.writing.sample_essay.paragraphs" :key="para.paragraph_id" style="margin:6px 0 0">
                  {{ para.text_en }}
                </p>
              </template>
              <span v-else style="color:var(--muted)">暂未生成参考范文，可前往「查看试卷答案」生成。</span>
            </div>
          </template>

          <!-- Translation Editor -->
          <template v-else-if="activePart === 'translation'">
            <div v-if="translationSentences.length" class="practice-translation-list">
              <div
                v-for="(sent, idx) in translationSentences"
                :key="sent.index"
                class="practice-translation-item"
                :class="{ 'is-filled': Boolean((translationSentenceDrafts[idx] || '').trim()) }"
              >
                <div class="practice-translation-item-head">
                  <span class="practice-translation-badge">第 {{ sent.index }} 句</span>
                  <span class="practice-translation-wc">
                    {{ countEnglishWordsLocal(translationSentenceDrafts[idx] || '') }} 词
                  </span>
                </div>
                <p class="practice-translation-zh">{{ sent.text }}</p>
                <textarea
                  class="practice-translation-input"
                  rows="3"
                  :readonly="isCurrentPartLocked"
                  :disabled="isCurrentPartLocked"
                  :value="translationSentenceDrafts[idx] || ''"
                  :placeholder="`输入第 ${sent.index} 句的英文译文…`"
                  @input="onTranslationSentenceInput(idx, ($event.target as HTMLTextAreaElement).value)"
                />
              </div>
            </div>
            <textarea
              v-else
              class="practice-textarea"
              :readonly="isCurrentPartLocked"
              :disabled="isCurrentPartLocked"
              :value="activeAttempt.subjective_answers.translation?.text || ''"
              placeholder="在此输入你的英文译文…"
              @input="state.setSubjectiveText('translation', ($event.target as HTMLTextAreaElement).value)"
            />
            <div class="practice-word-stat">
              <span>
                当前总词数：<strong>{{ activeAttempt.subjective_answers.translation?.word_count || 0 }}</strong> 词
                <template v-if="translationSentences.length">
                  · 已作答 <strong>{{ translationAnsweredCount }}</strong> / {{ translationSentences.length }} 句
                </template>
              </span>
              <span>支持交卷后对照参考译文自评或一键 AI 批改</span>
            </div>
            <div v-if="isCurrentPartLocked && activeAttempt.mode === 'free'" class="practice-early-check">
              <strong>参考译文校对：</strong>
              <template v-if="workspace.standard_answers.translation?.reference_translation?.length">
                <p v-for="para in workspace.standard_answers.translation.reference_translation" :key="para.paragraph_index" style="margin:6px 0 0">
                  {{ para.text_en }}
                </p>
              </template>
              <span v-else style="color:var(--muted)">暂未生成参考译文，可前往「查看试卷答案」生成。</span>
            </div>
          </template>

          <!-- Listening Questions -->
          <template v-else-if="activePart === 'listening'">
            <div v-if="!workspace.sections.listening.groups.length" style="color:var(--muted);font-size:13px">
              本套试卷暂无听力题目文本。
            </div>
            <template v-for="(grp, gIdx) in workspace.sections.listening.groups" :key="gIdx">
              <div style="font-size:13px;font-weight:600;color:var(--green)">
                {{ grp.title }} <span v-if="grp.intro" style="font-weight:400;color:var(--muted)">· {{ grp.intro }}</span>
              </div>
              <article
                v-for="q in grp.items"
                :id="`practice-q-${q.number}`"
                :key="q.number"
                class="practice-q-card"
                :class="{ flagged: activeAttempt.flagged_questions.includes(String(q.number)) }"
              >
                <div class="practice-q-head">
                  <span class="practice-q-num">第 {{ q.number }} 题</span>
                  <button type="button" class="text-button" @click="state.toggleFlag(q.number)">
                    {{ activeAttempt.flagged_questions.includes(String(q.number)) ? '取消标记' : '标记存疑' }}
                  </button>
                </div>
                <div v-if="q.text" class="practice-q-text">{{ q.text }}</div>
                <div class="practice-options">
                  <div v-for="opt in q.options" :key="opt.label" style="display:flex;gap:6px;align-items:stretch">
                    <button
                      type="button"
                      class="practice-option"
                      style="flex:1"
                      :disabled="isCurrentPartLocked"
                      :class="{
                        selected: activeAttempt.objective_answers[String(q.number)] === opt.label,
                        eliminated: (activeAttempt.eliminated_options[String(q.number)] || []).includes(opt.label),
                        correct: isCurrentPartLocked && activeAttempt.mode === 'free' && earlyCheckInfo(q.number).hasKey && earlyCheckInfo(q.number).correctAnswer === opt.label,
                        wrong: isCurrentPartLocked && activeAttempt.mode === 'free' && earlyCheckInfo(q.number).status === 'wrong' && activeAttempt.objective_answers[String(q.number)] === opt.label,
                      }"
                      @click="state.setObjectiveAnswer(q.number, opt.label)"
                    >
                      <span class="practice-option-label">{{ opt.label }}</span>
                      <span>{{ opt.content }}</span>
                    </button>
                    <button
                      type="button"
                      class="text-button"
                      style="font-size:11px;padding:0 6px"
                      title="排除/恢复该选项"
                      :disabled="isCurrentPartLocked"
                      @click="state.toggleEliminate(q.number, opt.label)"
                    >
                      排除
                    </button>
                  </div>
                </div>
                <div v-if="isCurrentPartLocked && activeAttempt.mode === 'free'" class="practice-early-check">
                  <template v-if="earlyCheckInfo(q.number).hasKey">
                    <span class="practice-badge" :class="earlyCheckInfo(q.number).status === 'correct' ? 'submitted' : 'in-progress'">
                      {{
                        earlyCheckInfo(q.number).status === 'correct'
                          ? '回答正确'
                          : earlyCheckInfo(q.number).status === 'wrong'
                            ? `回答有误 · 正确答案 ${earlyCheckInfo(q.number).correctAnswer}`
                            : `未作答 · 正确答案 ${earlyCheckInfo(q.number).correctAnswer}`
                      }}
                    </span>
                    <span v-if="earlyCheckInfo(q.number).explanation" style="margin-left:8px">{{ earlyCheckInfo(q.number).explanation }}</span>
                  </template>
                  <span v-else class="practice-badge mode">暂无标准答案</span>
                </div>
              </article>
            </template>
          </template>

          <!-- Reading A Questions (Left: Question, Right: User Choice) -->
          <template v-else-if="activePart === 'reading_a'">
            <article
              v-for="q in workspace.sections.reading_a.questions"
              :id="`practice-q-${q.number}`"
              :key="q.number"
              class="practice-q-card blank-card"
              :class="{
                flagged: activeAttempt.flagged_questions.includes(String(q.number)),
                'active-blank': selectedBlankNumber === q.number,
              }"
              style="cursor:pointer"
              @click="selectedBlankNumber = q.number"
              @pointerdown.prevent="startBlankPress(q.number, $event)"
              @contextmenu.prevent="openWheelImmediate(q.number, $event)"
            >
              <div class="practice-blank-row">
                <div class="practice-blank-question">
                  <div class="practice-q-head">
                    <span class="practice-q-num">第 {{ q.number }} 空</span>
                    <span v-if="activeAttempt.flagged_questions.includes(String(q.number))" class="practice-flag-tag">存疑</span>
                  </div>
                  <div class="practice-q-text">{{ q.text }}</div>
                </div>
                <div class="practice-blank-choice">
                  <span
                    class="practice-blank-pill"
                    :class="{ filled: !!activeAttempt.objective_answers[String(q.number)] }"
                  >
                    {{
                      activeAttempt.objective_answers[String(q.number)]
                        ? wordBankText(activeAttempt.objective_answers[String(q.number)])
                        : '未选 · 长按轮盘'
                    }}
                  </span>
                  <div class="practice-blank-actions">
                    <button
                      type="button"
                      class="practice-card-action"
                      :class="{ active: activeAttempt.flagged_questions.includes(String(q.number)) }"
                      @click.stop="state.toggleFlag(q.number)"
                      @pointerdown.stop
                    >
                      {{ activeAttempt.flagged_questions.includes(String(q.number)) ? '取消标记' : '标记存疑' }}
                    </button>
                    <button
                      type="button"
                      class="practice-card-action danger"
                      :class="{ ghost: isCurrentPartLocked || !activeAttempt.objective_answers[String(q.number)] }"
                      :disabled="isCurrentPartLocked || !activeAttempt.objective_answers[String(q.number)]"
                      @click.stop="state.setObjectiveAnswer(q.number, activeAttempt.objective_answers[String(q.number)])"
                      @pointerdown.stop
                    >
                      清空
                    </button>
                  </div>
                </div>
              </div>
              <div v-if="isCurrentPartLocked && activeAttempt.mode === 'free'" class="practice-early-check">
                <template v-if="earlyCheckInfo(q.number).hasKey">
                  <span class="practice-badge" :class="earlyCheckInfo(q.number).status === 'correct' ? 'submitted' : 'in-progress'">
                    {{
                      earlyCheckInfo(q.number).status === 'correct'
                        ? '回答正确'
                        : earlyCheckInfo(q.number).status === 'wrong'
                          ? `回答有误 · 正确答案 ${wordBankText(earlyCheckInfo(q.number).correctAnswer)}`
                          : `未作答 · 正确答案 ${wordBankText(earlyCheckInfo(q.number).correctAnswer)}`
                    }}
                  </span>
                  <span v-if="earlyCheckInfo(q.number).explanation" style="margin-left:8px">{{ earlyCheckInfo(q.number).explanation }}</span>
                </template>
                <span v-else class="practice-badge mode">暂无标准答案</span>
              </div>
            </article>
          </template>

          <!-- Reading B Questions -->
          <template v-else-if="activePart === 'reading_b'">
            <article
              v-for="q in workspace.sections.reading_b.questions"
              :id="`practice-q-${q.number}`"
              :key="q.number"
              class="practice-q-card"
              :class="{ flagged: activeAttempt.flagged_questions.includes(String(q.number)) }"
            >
              <div class="practice-q-head">
                <span class="practice-q-num">第 {{ q.number }} 题</span>
                <button type="button" class="text-button" @click="state.toggleFlag(q.number)">
                  {{ activeAttempt.flagged_questions.includes(String(q.number)) ? '取消标记' : '标记存疑' }}
                </button>
              </div>
              <div class="practice-q-text">{{ q.text }}</div>
              <div style="display:flex;gap:5px;flex-wrap:wrap">
                <button
                  v-for="opt in q.options"
                  :key="opt.label"
                  type="button"
                  class="practice-sheet-btn"
                  style="width:32px"
                  :disabled="isCurrentPartLocked"
                  :class="{
                    answered: activeAttempt.objective_answers[String(q.number)] === opt.label,
                    correct: isCurrentPartLocked && activeAttempt.mode === 'free' && earlyCheckInfo(q.number).hasKey && earlyCheckInfo(q.number).correctAnswer === opt.label,
                    wrong: isCurrentPartLocked && activeAttempt.mode === 'free' && earlyCheckInfo(q.number).status === 'wrong' && activeAttempt.objective_answers[String(q.number)] === opt.label,
                  }"
                  @click="state.setObjectiveAnswer(q.number, opt.label)"
                >
                  {{ opt.label }}
                </button>
              </div>
              <div v-if="isCurrentPartLocked && activeAttempt.mode === 'free'" class="practice-early-check">
                <template v-if="earlyCheckInfo(q.number).hasKey">
                  <span class="practice-badge" :class="earlyCheckInfo(q.number).status === 'correct' ? 'submitted' : 'in-progress'">
                    {{
                      earlyCheckInfo(q.number).status === 'correct'
                        ? '回答正确'
                        : earlyCheckInfo(q.number).status === 'wrong'
                          ? `回答有误 · 正确答案 ${earlyCheckInfo(q.number).correctAnswer}`
                          : `未作答 · 正确答案 ${earlyCheckInfo(q.number).correctAnswer}`
                    }}
                  </span>
                  <span v-if="earlyCheckInfo(q.number).explanation" style="margin-left:8px">{{ earlyCheckInfo(q.number).explanation }}</span>
                </template>
                <span v-else class="practice-badge mode">暂无标准答案</span>
              </div>
            </article>
          </template>

          <!-- Reading C Questions -->
          <template v-else-if="activePart === 'reading_c' && currentPassage">
            <article
              v-for="q in currentPassage.questions"
              :id="`practice-q-${q.number}`"
              :key="q.number"
              class="practice-q-card"
              :class="{ flagged: activeAttempt.flagged_questions.includes(String(q.number)) }"
            >
              <div class="practice-q-head">
                <span class="practice-q-num">第 {{ q.number }} 题</span>
                <button type="button" class="text-button" @click="state.toggleFlag(q.number)">
                  {{ activeAttempt.flagged_questions.includes(String(q.number)) ? '取消标记' : '标记存疑' }}
                </button>
              </div>
              <div class="practice-q-text">{{ q.text }}</div>
              <div class="practice-options">
                <div v-for="opt in q.options" :key="opt.label" style="display:flex;gap:6px;align-items:stretch">
                  <button
                    type="button"
                    class="practice-option"
                    style="flex:1"
                    :disabled="isCurrentPartLocked"
                    :class="{
                      selected: activeAttempt.objective_answers[String(q.number)] === opt.label,
                      eliminated: (activeAttempt.eliminated_options[String(q.number)] || []).includes(opt.label),
                      correct: isCurrentPartLocked && activeAttempt.mode === 'free' && earlyCheckInfo(q.number).hasKey && earlyCheckInfo(q.number).correctAnswer === opt.label,
                      wrong: isCurrentPartLocked && activeAttempt.mode === 'free' && earlyCheckInfo(q.number).status === 'wrong' && activeAttempt.objective_answers[String(q.number)] === opt.label,
                    }"
                    @click="state.setObjectiveAnswer(q.number, opt.label)"
                  >
                    <span class="practice-option-label">{{ opt.label }}</span>
                    <span>{{ opt.content }}</span>
                  </button>
                  <button
                    type="button"
                    class="text-button"
                    style="font-size:11px;padding:0 6px"
                    title="排除/恢复该选项"
                    :disabled="isCurrentPartLocked"
                    @click="state.toggleEliminate(q.number, opt.label)"
                  >
                    排除
                  </button>
                </div>
              </div>
              <div v-if="isCurrentPartLocked && activeAttempt.mode === 'free'" class="practice-early-check">
                <template v-if="earlyCheckInfo(q.number).hasKey">
                  <span class="practice-badge" :class="earlyCheckInfo(q.number).status === 'correct' ? 'submitted' : 'in-progress'">
                    {{
                      earlyCheckInfo(q.number).status === 'correct'
                        ? '回答正确'
                        : earlyCheckInfo(q.number).status === 'wrong'
                          ? `回答有误 · 正确答案 ${earlyCheckInfo(q.number).correctAnswer}`
                          : `未作答 · 正确答案 ${earlyCheckInfo(q.number).correctAnswer}`
                    }}
                  </span>
                  <span v-if="earlyCheckInfo(q.number).explanation" style="margin-left:8px">{{ earlyCheckInfo(q.number).explanation }}</span>
                </template>
                <span v-else class="practice-badge mode">暂无标准答案</span>
              </div>
            </article>
          </template>
        </div>
      </section>

      <!-- Answer Sheet -->
      <PracticeAnswerSheet
        v-if="showAnswerSheet"
        :attempt="activeAttempt"
        :question-groups="questionGroups"
        :active-part="activePart"
        @jump="jumpToQuestion"
      />
    </div>

    <!-- Submitted Review & Grading View -->
    <div v-else-if="workspace && activeAttempt && viewMode === 'review'" class="practice-review-grid">
      <div class="practice-stats-row">
        <div class="practice-stat-box">
          <span>作答模式与交卷时间</span>
          <strong style="font-size:15px">{{ activeAttempt.mode === 'mock' ? '全真模考' : '自由练习' }}</strong>
          <span>开始：{{ formatDateTime(activeAttempt.started_at) }}</span>
          <span>交卷：{{ formatDateTime(activeAttempt.submitted_at) }}</span>
        </div>
        <div class="practice-stat-box">
          <span>总耗时</span>
          <strong>{{ formatDuration(activeAttempt.elapsed_seconds) }}</strong>
          <span>已保存于本机记录</span>
        </div>
        <div class="practice-stat-box">
          <span>客观题判分（有标准答案）</span>
          <strong>
            {{
              activeAttempt.objective_result?.gradable_count
                ? `${activeAttempt.objective_result.correct_count} / ${activeAttempt.objective_result.gradable_count}`
                : '暂无答案'
            }}
          </strong>
          <span v-if="activeAttempt.objective_result?.accuracy !== null && activeAttempt.objective_result?.accuracy !== undefined">
            正确率 {{ Math.round(activeAttempt.objective_result.accuracy * 100) }}% · 折算约 {{ activeAttempt.objective_result.estimated_score }} 分
          </span>
        </div>
        <div class="practice-stat-box">
          <span>暂无答案（已保留作答）</span>
          <strong>{{ activeAttempt.objective_result?.ungraded_count || 0 }} 题</strong>
          <span>如听力 1–25 题，已完整保存你的选项</span>
        </div>
      </div>

      <!-- Per-part score & total score -->
      <section v-if="reviewScoreSummary" class="practice-card">
        <div class="practice-review-score-head">
          <div style="display:flex;align-items:baseline;gap:12px;flex-wrap:wrap">
            <h2>各模块得分</h2>
            <span class="practice-score-inline-total">
              总分
              <strong v-if="reviewScoreSummary.totalScore !== null">
                {{ reviewScoreSummary.totalScore }}<em>/{{ reviewScoreSummary.maxPossibleScore }}</em>
              </strong>
              <strong v-else>无</strong>
            </span>
          </div>
          <div class="practice-score-legend">
            <span><i class="dot graded" />已出分</span>
            <span><i class="dot no_answer" />无答案</span>
            <span><i class="dot ungraded" />未批改</span>
          </div>
        </div>

        <div class="practice-score-strip">
          <div
            v-for="ps in reviewScoreSummary.parts"
            :key="ps.part"
            class="practice-score-cell"
            :class="ps.status"
            :title="`${ps.label}：${ps.detailText}`"
          >
            <span class="practice-score-cell-name">{{ ps.label }}</span>
            <strong class="practice-score-cell-val">{{ ps.badgeText }}</strong>
          </div>
        </div>
      </section>

      <!-- Per-part duration & timeline -->
      <section class="practice-card">
        <h2>各板块用时与答题时间线</h2>
        <div style="display:flex;flex-wrap:wrap;gap:10px">
          <div
            v-for="part in activeAttempt.selected_parts"
            :key="part"
            style="padding:8px 12px;border:1px solid var(--line);border-radius:8px;background:#fafbf8;font-size:12px"
          >
            <strong>{{ PART_LABELS[part] }}</strong>：{{ formatDuration(activeAttempt.part_durations[part] || 0) }}
          </div>
        </div>
        <details style="font-size:12px;color:var(--muted)">
          <summary style="cursor:pointer">查看完整操作时间线（{{ activeAttempt.timeline_events.length }} 条）</summary>
          <ul style="margin:8px 0 0;padding-left:18px;display:flex;flex-direction:column;gap:4px">
            <li v-for="(ev, idx) in activeAttempt.timeline_events" :key="idx">
              {{ formatDateTime(ev.at) }} — {{ ev.detail || ev.event }}
            </li>
          </ul>
        </details>
      </section>

      <!-- Objective Question Review -->
      <section v-if="reviewObjectiveItems.length || activeAttempt.objective_result?.total_questions" class="practice-card">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
          <h2 style="margin:0">客观题作答明细</h2>
          <div style="display:flex;gap:6px">
            <button type="button" class="practice-part-tab" :class="{ active: reviewFilter === 'all' }" @click="reviewFilter = 'all'">全部</button>
            <button type="button" class="practice-part-tab" :class="{ active: reviewFilter === 'wrong' }" @click="reviewFilter = 'wrong'">只看错题/未答</button>
            <button type="button" class="practice-part-tab" :class="{ active: reviewFilter === 'no_key' }" @click="reviewFilter = 'no_key'">暂无答案</button>
          </div>
        </div>

        <div v-if="!reviewObjectiveItems.length" style="font-size:13px;color:var(--muted)">
          当前筛选下没有题目。
        </div>
        <div v-else style="display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px">
          <div
            v-for="item in reviewObjectiveItems"
            :key="item.number"
            class="practice-q-card"
            style="font-size:12px"
          >
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong>第 {{ item.number }} 题 · {{ PART_LABELS[item.part] }}</strong>
              <span
                class="practice-badge"
                :class="item.status === 'correct' ? 'submitted' : item.status === 'no_answer_key' ? 'mode' : 'in-progress'"
              >
                {{
                  item.status === 'correct'
                    ? '正确'
                    : item.status === 'wrong'
                      ? '错误'
                      : item.status === 'unanswered'
                        ? '未作答'
                        : '暂无答案（已保留）'
                }}
              </span>
            </div>
            <div>你的作答：<strong>{{ item.user_answer || '未选' }}</strong> · 标准答案：<strong>{{ item.correct_answer || '暂无' }}</strong></div>
            <div v-if="workspace.standard_answers.objective[String(item.number)]?.explanation_zh" style="color:var(--muted);line-height:1.5">
              {{ workspace.standard_answers.objective[String(item.number)].explanation_zh }}
            </div>
          </div>
        </div>
      </section>

      <!-- Subjective Evaluation (Writing & Translation) -->
      <PracticeSubjectiveEval
        v-if="activeAttempt.selected_parts.includes('writing')"
        part="writing"
        :attempt="activeAttempt"
        :rubric="workspace.rubrics.writing"
        :workspace="workspace"
        :busy="busy"
        :ai-busy="aiBusyPart === 'writing'"
        @save-self="state.saveSelfEval"
        @run-ai="state.runAiEval"
      />

      <PracticeSubjectiveEval
        v-if="activeAttempt.selected_parts.includes('translation')"
        part="translation"
        :attempt="activeAttempt"
        :rubric="workspace.rubrics.translation"
        :workspace="workspace"
        :busy="busy"
        :ai-busy="aiBusyPart === 'translation'"
        @save-self="state.saveSelfEval"
        @run-ai="state.runAiEval"
      />
    </div>

    <footer class="practice-statusbar">
      <span>{{ notice || '作答草稿与每次交卷记录均自动保存在本机 workbench_data/local/practice 目录' }}</span>
      <span v-if="activeAttempt">记录 ID：{{ activeAttempt.id }}</span>
    </footer>

    <WordBankWheel
      v-if="workspace && activeAttempt"
      :open="wheelOpen"
      :question-number="wheelQuestionNumber"
      :x="wheelPos.x"
      :y="wheelPos.y"
      :options="workspace.sections.reading_a.word_bank"
      :current-value="wheelQuestionNumber !== null ? (activeAttempt.objective_answers[String(wheelQuestionNumber)] || '') : ''"
      :used-labels="usedWordBankLabels"
      @select="selectFromWheel"
      @close="wheelOpen = false"
    />

    <Transition name="pop-fade">
      <div
        v-if="confirmRevealOpen"
        style="position:fixed;inset:0;z-index:1400;background:rgba(15,23,42,.42);display:flex;align-items:center;justify-content:center;padding:20px"
        @click.self="confirmRevealOpen = false"
      >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="reveal-confirm-title"
        style="width:min(440px,100%);background:var(--paper,#fff);border:1px solid var(--line);border-radius:12px;padding:18px 20px;box-shadow:0 20px 50px rgba(15,23,42,.22);display:flex;flex-direction:column;gap:12px"
      >
        <h2 id="reveal-confirm-title" style="margin:0;font-size:17px">确认提前校对「{{ PART_LABELS[activePart] }}」答案？</h2>
        <p style="margin:0;font-size:13px;line-height:1.65;color:var(--muted)">
          开启后将立即显示「{{ PART_LABELS[activePart] }}」的参考答案与解析，且<strong>该板块将不再允许隐藏答案或修改作答内容</strong>（其他未校对板块仍可继续作答）。
        </p>
        <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:4px">
          <button type="button" class="secondary-button" @click="confirmRevealOpen = false">继续作答</button>
          <button
            type="button"
            class="primary-button"
            @click="confirmRevealOpen = false; void state.revealCurrentPartAnswers()"
          >
            确认提前校对
          </button>
        </div>
      </div>
      </div>
    </Transition>
  </section>
</template>
