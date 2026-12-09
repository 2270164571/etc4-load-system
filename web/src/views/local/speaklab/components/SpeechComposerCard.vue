<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { speaklabApi } from '../../../../api/modules/speaklab'
import type { SpeechDocument, SpeechSentence, WordLookupResult } from '../types'
import { parseImportedText, speakEnglishFast, tokenizeSentenceWords } from '../utils/speechUtils'

interface WordStudioItem {
  key: string
  word: string
  contextSentence: string
  lemma: string
  infoStatus: 'idle' | 'loading' | 'ready' | 'error'
  audioStatus: 'idle' | 'loading' | 'ready' | 'fallback'
  result: WordLookupResult | null
}

const STOP_WORDS = new Set(
  'a an the and or but if as at by for from in into of on to with without is am are was were be been being have has had do does did will would shall should can could may might must i you he she it we they me him her us them my your his its our their this that these those there here not no yes so too very just than then when where what which who whom how'.split(
    ' ',
  ),
)

const SAMPLE_TEXT = `Good morning, everyone, and thank you for joining today's talk.
大家早上好，感谢各位参加今天的分享。
Small daily improvements compound into remarkable fluency over time.
每天微小的进步，随着时间推移会积累成惊人的流利度。
Focus on clarity, steady pacing, and natural intonation when you practice.
练习时请专注在清晰表达、稳定节奏与自然的语调上。`

const props = defineProps<{
  open: boolean
  draftSpeech: SpeechDocument | null
  importSpeechFn: (title: string, rawText: string) => Promise<SpeechDocument | null>
  replaceSentencesFn: (speechId: string, title: string, rawText: string) => Promise<SpeechDocument | null>
  updateSentenceFn: (index: number, en: string, zh: string, speechId?: string) => Promise<void>
  mergeNextFn: (index: number, speechId?: string) => Promise<void>
  splitSentenceFn: (index: number, charPos: number, speechId?: string) => Promise<void>
  deleteSentenceFn: (index: number, speechId?: string) => Promise<void>
  retranslateSpeechFn: (
    speechId?: string,
    mode?: 'missing' | 'all',
  ) => Promise<{ source: string; message: string; translatedCount: number }>
  markTtsReadyFn: (speechId: string, sentenceId: string) => void
}>()

const emit = defineEmits<{
  close: []
  finishAndPractice: [speechId: string]
  setDraftSpeechId: [speechId: string | null]
}>()

// ---- Left Column: Upload & Raw Text Editor ----
const fileInputRef = ref<HTMLInputElement | null>(null)
const dragOverFile = ref(false)
const titleInput = ref('')
const rawText = ref('')
const uploadedFileName = ref('')
const splitting = ref(false)
const statusBanner = ref<{ tone: 'info' | 'warn' | 'ok'; message: string } | null>(null)

// ---- Right Column Tabs ----
const activeTab = ref<'sentences' | 'words'>('sentences')

// ---- Sentence Fine-Tuning State ----
const editingSentId = ref<string | null>(null)
const editEn = ref('')
const editZh = ref('')
const splittingSentId = ref<string | null>(null)
const sentenceAudioStatus = ref<Record<string, 'idle' | 'loading' | 'ready' | 'fallback'>>({})
const currentSpeechKey = computed(() => props.draftSpeech?.id ?? '')
const batchSentenceBusyMap = ref<Record<string, boolean>>({})
const batchSentencePctMap = ref<Record<string, number>>({})
const batchTranslateBusyMap = ref<Record<string, boolean>>({})
const batchSentenceBusy = computed(() => Boolean(currentSpeechKey.value && batchSentenceBusyMap.value[currentSpeechKey.value]))
const batchSentencePct = computed(() => (currentSpeechKey.value ? (batchSentencePctMap.value[currentSpeechKey.value] ?? 0) : 0))
const batchTranslateBusy = computed(() => Boolean(currentSpeechKey.value && batchTranslateBusyMap.value[currentSpeechKey.value]))
const translateChoiceOpen = ref(false)
const ttsAudioChoiceOpen = ref(false)

// ---- Word Info & Audio Studio State ----
const showAllWords = ref(false)
const wordMap = ref<Record<string, WordStudioItem>>({})
const batchWordInfoBusyMap = ref<Record<string, boolean>>({})
const batchWordAudioBusyMap = ref<Record<string, boolean>>({})
const batchWordProgressMap = ref<Record<string, { done: number; total: number }>>({})
const batchWordInfoBusy = computed(() => Boolean(currentSpeechKey.value && batchWordInfoBusyMap.value[currentSpeechKey.value]))
const batchWordAudioBusy = computed(() => Boolean(currentSpeechKey.value && batchWordAudioBusyMap.value[currentSpeechKey.value]))
const batchWordProgress = computed(() =>
  currentSpeechKey.value ? (batchWordProgressMap.value[currentSpeechKey.value] ?? { done: 0, total: 0 }) : { done: 0, total: 0 },
)

// ---- Single Shared Audio Preview Player ----
const playingKey = ref<string | null>(null)
let previewAudio: HTMLAudioElement | null = null
let previewToken = 0

function stopPreviewAudio() {
  previewToken += 1
  if (previewAudio) {
    previewAudio.onended = null
    previewAudio.onerror = null
    previewAudio.pause()
    previewAudio.removeAttribute('src')
    previewAudio = null
  }
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
  playingKey.value = null
}

function speakWithBrowser(text: string, key: string) {
  stopPreviewAudio()
  const token = ++previewToken
  playingKey.value = key
  speakEnglishFast(text, {
    rate: 0.96,
    onEnd: () => {
      if (token !== previewToken) return
      if (playingKey.value === key) playingKey.value = null
    },
  })
}

function playAudioWithFallback(url: string, fallbackText: string, key: string) {
  if (playingKey.value === key) {
    stopPreviewAudio()
    return
  }
  stopPreviewAudio()
  const token = ++previewToken
  playingKey.value = key
  const audio = new Audio(url)
  previewAudio = audio
  audio.onended = () => {
    if (token !== previewToken) return
    if (playingKey.value === key) playingKey.value = null
    if (previewAudio === audio) {
      previewAudio = null
    }
  }
  audio.onerror = () => {
    if (token !== previewToken) return
    speakWithBrowser(fallbackText, key)
  }
  audio.play().catch((err) => {
    if (token !== previewToken) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    speakWithBrowser(fallbackText, key)
  })
}

// ---- Subtitle / Plain Text File Cleaning ----
function cleanSubtitleContent(content: string, ext: string): string {
  const normalized = content.replace(/\r\n/g, '\n').replace(/^\uFEFF/, '')
  if (ext !== 'srt' && ext !== 'vtt') return normalized
  const lines = normalized.split('\n')
  const kept: string[] = []
  for (const line of lines) {
    const trimmed = line.trim()
    if (!trimmed) continue
    if (trimmed === 'WEBVTT' || trimmed.startsWith('NOTE ')) continue
    if (/^\d+$/.test(trimmed)) continue
    if (/^\d{2}:\d{2}[:.]\d{2}/.test(trimmed) || trimmed.includes('-->')) continue
    kept.push(trimmed.replace(/<[^>]+>/g, ''))
  }
  return kept.join('\n')
}

async function readUploadedFile(file: File) {
  const name = file.name || ''
  const ext = name.split('.').pop()?.toLowerCase() ?? ''
  const content = await file.text()
  const cleaned = cleanSubtitleContent(content, ext)
  rawText.value = cleaned
  uploadedFileName.value = name
  if (!titleInput.value.trim() && name) {
    titleInput.value = name.replace(/\.[^.]+$/, '')
  }
  statusBanner.value = {
    tone: 'info',
    message: `已载入文稿「${name}」，可先简单编辑或直接点击「智能分句」`,
  }
}

function onFileChange(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  if (file) {
    readUploadedFile(file)
  }
  input.value = ''
}

function onFileDrop(ev: DragEvent) {
  dragOverFile.value = false
  const file = ev.dataTransfer?.files?.[0]
  if (file) {
    readUploadedFile(file)
  }
}

// ---- Simple Text Editing Utilities ----
function cleanBlankLines() {
  rawText.value = rawText.value
    .replace(/\r\n/g, '\n')
    .split(/\n\s*\n+/)
    .map((block) =>
      block
        .split('\n')
        .map((line) => line.replace(/[ \t]+/g, ' ').trim())
        .filter(Boolean)
        .join('\n'),
    )
    .filter(Boolean)
    .join('\n\n')
}

function unwrapParagraphLines() {
  const blocks = rawText.value.replace(/\r\n/g, '\n').split(/\n{2,}/)
  const hasZh = (s: string) => /[\u4e00-\u9fa5]/.test(s)
  const mergedBlocks = blocks
    .map((block) => {
      const lines = block.split('\n').map((l) => l.trim()).filter(Boolean)
      if (!lines.length) return ''
      // Preserve alternating EN/ZH pairs if detected
      if (lines.length >= 2 && !hasZh(lines[0]) && hasZh(lines[1])) {
        return lines.join('\n')
      }
      return lines.join(' ')
    })
    .filter(Boolean)
  rawText.value = mergedBlocks.join('\n\n')
}

function fillSampleText() {
  if (!titleInput.value.trim()) {
    titleInput.value = '每日口语精进示例'
  }
  rawText.value = SAMPLE_TEXT
}

const rawStats = computed(() => {
  const text = rawText.value.trim()
  if (!text) return { words: 0, paragraphs: 0, estSentences: 0 }
  const words = text.split(/\s+/).filter(Boolean).length
  const paragraphs = text.split(/\n+/).filter((p) => p.trim()).length
  const estSentences = parseImportedText(text).length
  return { words, paragraphs, estSentences }
})

const editorRef = ref<HTMLDivElement | null>(null)
let syncingFromEditor = false

function renderParagraphsToEditor(text: string) {
  const el = editorRef.value
  if (!el) return
  const normalized = text.replace(/\r\n/g, '\n')
  const paras = normalized
    .split(/\n+/)
    .map((p) => p.trim())
    .filter(Boolean)
  if (!paras.length) {
    const p = document.createElement('p')
    p.appendChild(document.createElement('br'))
    el.replaceChildren(p)
    return
  }
  const nodes = paras.map((line) => {
    const p = document.createElement('p')
    p.textContent = line
    return p
  })
  el.replaceChildren(...nodes)
}

watch(
  [rawText, editorRef],
  ([val, el]) => {
    if (!el || syncingFromEditor) return
    renderParagraphsToEditor(val)
  },
  { immediate: true },
)

function readEditorText(): string {
  const el = editorRef.value
  if (!el) return ''
  const children = Array.from(el.childNodes)
  const paras: string[] = []
  for (const node of children) {
    const txt = (node.textContent || '').replace(/\u00a0/g, ' ').replace(/[ \t]+/g, ' ').trim()
    if (txt) {
      for (const line of txt.split(/\n+/)) {
        const clean = line.trim()
        if (clean) paras.push(clean)
      }
    }
  }
  return paras.join('\n')
}

function onEditorInput() {
  syncingFromEditor = true
  rawText.value = readEditorText()
  void nextTick(() => {
    syncingFromEditor = false
  })
}

function onEditorFocus() {
  try {
    document.execCommand('defaultParagraphSeparator', false, 'p')
  } catch {
    // ignore unsupported browsers
  }
}

function onEditorPaste(ev: ClipboardEvent) {
  ev.preventDefault()
  const plain = (ev.clipboardData?.getData('text/plain') || '').replace(/\r\n/g, '\n')
  if (!plain) return
  if (typeof document.execCommand === 'function') {
    document.execCommand('insertText', false, plain)
  } else {
    const sel = window.getSelection()
    if (sel && sel.rangeCount > 0) {
      const range = sel.getRangeAt(0)
      range.deleteContents()
      range.insertNode(document.createTextNode(plain))
      range.collapse(false)
    }
  }
  onEditorInput()
  if (plain.includes('\n')) {
    renderParagraphsToEditor(rawText.value)
  }
}

function formatSentencesAsParagraphs(sents: SpeechSentence[]): string {
  if (!sents.length) return ''
  const groups: string[][] = []
  let prevPara: number | null = null
  for (const s of sents) {
    const en = (s.en || '').trim()
    if (!en) continue
    const para = typeof s.paragraphIdx === 'number' ? s.paragraphIdx : null
    if (!groups.length || para === null || prevPara === null || para !== prevPara) {
      groups.push([en])
    } else {
      groups[groups.length - 1].push(en)
    }
    prevPara = para
  }
  return groups.map((g) => g.join(' ')).join('\n')
}

// ---- Split & Persist Draft Speech ----
const splitSentences = computed<SpeechSentence[]>(() => props.draftSpeech?.sentences ?? [])

async function handleSplitArticle() {
  const text = rawText.value.trim()
  if (!text) {
    statusBanner.value = { tone: 'warn', message: '请先上传文件或粘贴英文文章内容' }
    return
  }
  const prevSentences = props.draftSpeech
    ? props.draftSpeech.sentences.map((s) => (s.en || '').trim())
    : null
  splitting.value = true
  editingSentId.value = null
  splittingSentId.value = null
  try {
    let doc: SpeechDocument | null = null
    if (props.draftSpeech) {
      doc = await props.replaceSentencesFn(props.draftSpeech.id, titleInput.value, text)
    } else {
      doc = await props.importSpeechFn(titleInput.value, text)
      if (doc) {
        emit('setDraftSpeechId', doc.id)
      }
    }
    if (doc) {
      if (prevSentences) {
        const nextSentences = doc.sentences.map((s) => (s.en || '').trim())
        const sentencesChanged =
          prevSentences.length !== nextSentences.length ||
          prevSentences.some((en, idx) => en !== nextSentences[idx])
        statusBanner.value = sentencesChanged
          ? {
              tone: 'warn',
              message: `已确认修改并自动重新分句（检测到句子内容有变更，共 ${doc.sentences.length} 句，请按需补全句音频或译文）`,
            }
          : {
              tone: 'ok',
              message: `已确认修改并更新段落结构（共 ${doc.sentences.length} 句，句子内容未变化）`,
            }
      } else {
        statusBanner.value = {
          tone: 'ok',
          message: `已完成智能分句，共生成 ${doc.sentences.length} 句，可继续微调拆分/合并或生成音频`,
        }
      }
      syncExtractedWords(doc.sentences)
    }
  } finally {
    splitting.value = false
  }
}

// ---- Sync Existing Speech when Opening Composer in Edit Mode ----
watch(
  () => [props.open, props.draftSpeech?.id] as const,
  ([isOpen, nextId], prev) => {
    if (!isOpen) {
      stopPreviewAudio()
      return
    }
    const wasOpen = prev?.[0] ?? false
    const prevId = prev?.[1]
    if (nextId && props.draftSpeech) {
      if (!wasOpen || nextId !== prevId) {
        stopPreviewAudio()
        titleInput.value = props.draftSpeech.title
        rawText.value = formatSentencesAsParagraphs(props.draftSpeech.sentences)
        uploadedFileName.value = ''
        editingSentId.value = null
        splittingSentId.value = null
        wordInfoChoiceOpen.value = false
        translateChoiceOpen.value = false
        sentenceAudioStatus.value = {}
        wordMap.value = {}
        statusBanner.value = null
        syncExtractedWords(props.draftSpeech.sentences)
        void hydrateWordMapFromCache(props.draftSpeech.id)
      }
    } else if (!nextId && (!wasOpen || prevId)) {
      stopPreviewAudio()
      titleInput.value = ''
      rawText.value = ''
      uploadedFileName.value = ''
      editingSentId.value = null
      splittingSentId.value = null
      wordInfoChoiceOpen.value = false
      translateChoiceOpen.value = false
      ttsAudioChoiceOpen.value = false
      activeTab.value = 'sentences'
      sentenceAudioStatus.value = {}
      wordMap.value = {}
      statusBanner.value = null
    }
  },
  { immediate: true },
)

// ---- Sync Sentence Audio Status & Extracted Words ----
watch(
  () => props.draftSpeech?.sentences,
  (sents) => {
    if (!sents) return
    const nextAudioMap: Record<string, 'idle' | 'loading' | 'ready' | 'fallback'> = { ...sentenceAudioStatus.value }
    for (const s of sents) {
      if (s.hasTtsAudio) {
        nextAudioMap[s.id] = 'ready'
      } else if (!nextAudioMap[s.id]) {
        nextAudioMap[s.id] = 'idle'
      }
    }
    sentenceAudioStatus.value = nextAudioMap
    syncExtractedWords(sents)
  },
  { deep: true, immediate: true },
)

function syncExtractedWords(sents: SpeechSentence[]) {
  const seen = new Map<string, { word: string; contextSentence: string }>()
  for (const s of sents) {
    for (const tok of tokenizeSentenceWords(s.en)) {
      if (!tok.clickable || !tok.clean || tok.clean.length < 2) continue
      const key = tok.clean.toLowerCase()
      if (!seen.has(key)) {
        seen.set(key, { word: tok.clean, contextSentence: s.en })
      }
    }
  }
  const nextMap: Record<string, WordStudioItem> = {}
  seen.forEach((entry, key) => {
    const prev = wordMap.value[key]
    if (prev) {
      nextMap[key] = { ...prev, contextSentence: entry.contextSentence }
    } else {
      nextMap[key] = {
        key,
        word: entry.word,
        contextSentence: entry.contextSentence,
        lemma: key,
        infoStatus: 'idle',
        audioStatus: 'idle',
        result: null,
      }
    }
  })
  wordMap.value = nextMap
  const pendingAudioKeys = Object.values(nextMap)
    .filter((item) => item.audioStatus !== 'ready')
    .map((item) => item.key)
  if (pendingAudioKeys.length) {
    void hydrateSharedWordAudioStatus(pendingAudioKeys)
  }
}

const wordItems = computed<WordStudioItem[]>(() => {
  const list = Object.values(wordMap.value)
  if (showAllWords.value) return list
  return list.filter((w) => !STOP_WORDS.has(w.key) && w.key.length > 2)
})

// ---- Sentence Fine-Tuning Handlers ----
function beginEditSentence(sent: SpeechSentence) {
  splittingSentId.value = null
  editingSentId.value = sent.id
  editEn.value = sent.en
  editZh.value = sent.zh || ''
}

async function saveSentenceEdit(idx: number) {
  if (!props.draftSpeech || !editEn.value.trim()) return
  await props.updateSentenceFn(idx, editEn.value.trim(), editZh.value.trim(), props.draftSpeech.id)
  editingSentId.value = null
}

function toggleSplitPicker(sentId: string) {
  editingSentId.value = null
  splittingSentId.value = splittingSentId.value === sentId ? null : sentId
}

interface SplitGap {
  label: string
  word: string
  splitCharPos: number | null
}

function buildSplitTokens(en: string): SplitGap[] {
  const matches: Array<{ word: string; start: number }> = []
  let offset = 0
  for (const tok of tokenizeSentenceWords(en)) {
    const start = offset
    offset += tok.raw.length
    if (!tok.raw.trim()) continue
    matches.push({ word: tok.raw, start })
  }
  return matches.map((m, i) => {
    const next = matches[i + 1]
    return {
      label: m.word,
      word: m.word,
      splitCharPos: next ? next.start : null,
    }
  })
}

async function applySplitAt(idx: number, charPos: number | null) {
  if (!props.draftSpeech || charPos === null) return
  splittingSentId.value = null
  await props.splitSentenceFn(idx, charPos, props.draftSpeech.id)
}

// ---- Sentence Audio Generation & Playback ----
async function generateSingleSentenceAudio(sent: SpeechSentence, force = false): Promise<'ready' | 'fallback'> {
  if (!props.draftSpeech) return 'fallback'
  sentenceAudioStatus.value = { ...sentenceAudioStatus.value, [sent.id]: 'loading' }
  try {
    await speaklabApi.generateSentenceTts(props.draftSpeech.id, sent.id, force)
    props.markTtsReadyFn(props.draftSpeech.id, sent.id)
    sentenceAudioStatus.value = { ...sentenceAudioStatus.value, [sent.id]: 'ready' }
    if (force) {
      statusBanner.value = { tone: 'ok', message: '已重新生成该句音频' }
    }
    return 'ready'
  } catch {
    sentenceAudioStatus.value = { ...sentenceAudioStatus.value, [sent.id]: 'fallback' }
    if (force) {
      statusBanner.value = { tone: 'warn', message: '本地 TTS 服务未就绪，该句将使用浏览器语音兜底试听' }
    }
    return 'fallback'
  }
}

const translatedReadyCount = computed(
  () => splitSentences.value.filter((s) => Boolean(s.zh && s.zh.trim())).length,
)

function handleBatchTranslateClick() {
  if (!props.draftSpeech || !splitSentences.value.length || batchTranslateBusy.value) return
  ttsAudioChoiceOpen.value = false
  if (translatedReadyCount.value === 0) {
    translateChoiceOpen.value = false
    void runBatchTranslate('missing')
    return
  }
  translateChoiceOpen.value = !translateChoiceOpen.value
}

async function runBatchTranslate(mode: 'missing' | 'all') {
  translateChoiceOpen.value = false
  const speechId = props.draftSpeech?.id
  if (!speechId || batchTranslateBusyMap.value[speechId]) return
  batchTranslateBusyMap.value = { ...batchTranslateBusyMap.value, [speechId]: true }
  try {
    const res = await props.retranslateSpeechFn(speechId, mode)
    if (props.draftSpeech?.id === speechId) {
      statusBanner.value = {
        tone: res.source === 'llm' || res.source === 'noop' ? 'ok' : 'warn',
        message: res.message,
      }
    }
  } finally {
    batchTranslateBusyMap.value = { ...batchTranslateBusyMap.value, [speechId]: false }
  }
}

function handleBatchSentenceAudioClick() {
  if (!props.draftSpeech || !splitSentences.value.length || batchSentenceBusy.value) return
  translateChoiceOpen.value = false
  if (ttsReadyCount.value === 0) {
    ttsAudioChoiceOpen.value = false
    void generateAllSentenceAudio('missing')
    return
  }
  ttsAudioChoiceOpen.value = !ttsAudioChoiceOpen.value
}

async function generateAllSentenceAudio(mode: 'missing' | 'all' = 'missing') {
  ttsAudioChoiceOpen.value = false
  const speechId = props.draftSpeech?.id
  if (!speechId || !splitSentences.value.length || batchSentenceBusyMap.value[speechId]) return
  const pendingWords = splitSentences.value
    .filter((s) => mode === 'all' || (!s.hasTtsAudio && sentenceAudioStatus.value[s.id] !== 'ready'))
    .reduce((acc, s) => acc + s.en.split(/\s+/).filter(Boolean).length, 0)
  const estTotalSec = Math.max(8, pendingWords * 0.75)

  batchSentenceBusyMap.value = { ...batchSentenceBusyMap.value, [speechId]: true }
  batchSentencePctMap.value = { ...batchSentencePctMap.value, [speechId]: pendingWords > 0 ? 1 : 95 }
  const startedAt = performance.now()
  let tickCount = 0
  const progTimer = window.setInterval(async () => {
    if (!batchSentenceBusyMap.value[speechId]) return
    tickCount += 1
    const elapsedSec = (performance.now() - startedAt) / 1000
    const localEst = Math.min(94, Math.round((elapsedSec / estTotalSec) * 94))
    if (localEst > (batchSentencePctMap.value[speechId] ?? 0)) {
      batchSentencePctMap.value = { ...batchSentencePctMap.value, [speechId]: localEst }
    }
    if (tickCount % 3 === 0) {
      try {
        const p = await speaklabApi.getSpeechTtsBatchProgress(speechId)
        if (p.active && p.pct > (batchSentencePctMap.value[speechId] ?? 0)) {
          batchSentencePctMap.value = { ...batchSentencePctMap.value, [speechId]: Math.min(97, p.pct) }
        }
      } catch {
        // ignore transient poll error
      }
    }
  }, 500)

  try {
    const res = await speaklabApi.generateSpeechTtsBatch(speechId, mode)
    batchSentencePctMap.value = { ...batchSentencePctMap.value, [speechId]: 100 }
    for (const s of res.doc.sentences) {
      if (s.hasTtsAudio) {
        props.markTtsReadyFn(res.doc.id, s.id)
        if (props.draftSpeech?.id === speechId) {
          sentenceAudioStatus.value = { ...sentenceAudioStatus.value, [s.id]: 'ready' }
        }
      }
    }
    if (props.draftSpeech?.id === speechId) {
      statusBanner.value =
        res.fallbackCount > 0
          ? {
              tone: 'warn',
              message: `句子音频处理完成：${res.readyCount} 句已缓存 TTS WAV，${res.fallbackCount} 句将使用浏览器语音兜底试听`,
            }
          : {
              tone: 'ok',
              message:
                res.readyCount > 0
                  ? mode === 'all'
                    ? `已重新按段落连贯合成并切分 ${res.readyCount} 句标准音频`
                    : `已按段落连贯合成并切分 ${res.readyCount} 句标准音频`
                  : '全部句子音频均已就绪，无需重复生成',
            }
    }
  } catch {
    if (props.draftSpeech?.id === speechId) {
      statusBanner.value = {
        tone: 'warn',
        message: '本地 TTS 服务未就绪，请先在「设置与媒体」中启动 TTS 服务',
      }
    }
  } finally {
    window.clearInterval(progTimer)
    batchSentenceBusyMap.value = { ...batchSentenceBusyMap.value, [speechId]: false }
  }
}

function previewSentence(sent: SpeechSentence) {
  const key = `sent-${sent.id}`
  if (playingKey.value === key) {
    stopPreviewAudio()
    return
  }
  if (!props.draftSpeech || sentenceAudioStatus.value[sent.id] === 'fallback') {
    speakWithBrowser(sent.en, key)
    return
  }
  playAudioWithFallback(speaklabApi.sentenceTtsUrl(props.draftSpeech.id, sent.id, true), sent.en, key)
}

// ---- Word Info Generation ----
async function hydrateSharedWordAudioStatus(keys: string[]) {
  if (!keys.length) return
  try {
    const statusMap = await speaklabApi.getWordsAudioStatus(keys)
    const nextMap: Record<string, WordStudioItem> = { ...wordMap.value }
    let changed = false
    for (const [key, info] of Object.entries(statusMap)) {
      const existing = nextMap[key]
      if (existing && info.hasAudio && existing.audioStatus !== 'ready') {
        nextMap[key] = {
          ...existing,
          audioStatus: 'ready',
          result: existing.result
            ? {
                ...existing.result,
                hasAudio: true,
                audioSizeBytes: info.audioSizeBytes,
                audioDurationSec: info.audioDurationSec,
                audioUrl: info.audioUrl,
              }
            : existing.result,
        }
        changed = true
      }
    }
    if (changed) {
      wordMap.value = nextMap
    }
  } catch {
    // ignore shared audio status check failure
  }
}

async function hydrateWordMapFromCache(speechId: string) {
  try {
    const cached = await speaklabApi.getSpeechWordsCache(speechId)
    if (props.draftSpeech?.id !== speechId) return
    const nextMap: Record<string, WordStudioItem> = { ...wordMap.value }
    for (const [key, res] of Object.entries(cached)) {
      const existing = nextMap[key]
      if (existing) {
        nextMap[key] = {
          ...existing,
          lemma: res.lemma || existing.lemma,
          infoStatus: 'ready',
          audioStatus: res.hasAudio ? 'ready' : existing.audioStatus,
          result: res,
        }
      }
    }
    wordMap.value = nextMap
  } catch {
    // ignore cache hydration failure
  }
}

async function generateSingleWordInfo(item: WordStudioItem, force = false) {
  const cur = wordMap.value[item.key]
  if (!cur) return
  wordMap.value = {
    ...wordMap.value,
    [item.key]: { ...cur, infoStatus: 'loading' },
  }
  try {
    const res = await speaklabApi.lookupWord(
      item.word,
      item.contextSentence,
      force,
      props.draftSpeech?.id ?? '',
    )
    wordMap.value = {
      ...wordMap.value,
      [item.key]: {
        ...cur,
        lemma: res.lemma || item.key,
        infoStatus: 'ready',
        result: res,
      },
    }
  } catch {
    wordMap.value = {
      ...wordMap.value,
      [item.key]: {
        ...cur,
        infoStatus: 'error',
      },
    }
  }
}

async function generateSingleWordAudio(item: WordStudioItem, force = false) {
  const latest = wordMap.value[item.key]
  if (!latest) return
  const wordKey = latest.key
  wordMap.value = {
    ...wordMap.value,
    [item.key]: { ...latest, audioStatus: 'loading' },
  }
  try {
    const res = await speaklabApi.generateWordAudio(wordKey, force)
    const after = wordMap.value[item.key]
    if (after) {
      wordMap.value = {
        ...wordMap.value,
        [item.key]: {
          ...after,
          audioStatus: 'ready',
          result: after.result
            ? {
                ...after.result,
                hasAudio: true,
                audioSizeBytes: res.sizeBytes,
                audioDurationSec: res.durationSec,
                audioUrl: res.audioUrl,
              }
            : after.result,
        },
      }
    }
  } catch {
    const after = wordMap.value[item.key]
    if (after) {
      wordMap.value = {
        ...wordMap.value,
        [item.key]: { ...after, audioStatus: 'fallback' },
      }
    }
  }
}

const wordInfoChoiceOpen = ref(false)
const wordAudioChoiceOpen = ref(false)

function handleBatchWordInfoClick() {
  if (!wordItems.value.length || batchWordInfoBusy.value) return
  wordAudioChoiceOpen.value = false
  if (wordInfoReadyCount.value === 0) {
    wordInfoChoiceOpen.value = false
    void runBatchWordInfo('missing')
    return
  }
  wordInfoChoiceOpen.value = !wordInfoChoiceOpen.value
}

function handleBatchWordAudioClick() {
  if (!wordItems.value.length || batchWordAudioBusy.value) return
  wordInfoChoiceOpen.value = false
  if (wordAudioReadyCount.value === 0) {
    wordAudioChoiceOpen.value = false
    void generateAllWordAudio('missing')
    return
  }
  wordAudioChoiceOpen.value = !wordAudioChoiceOpen.value
}

async function runBatchWordInfo(strategy: 'missing' | 'all') {
  wordInfoChoiceOpen.value = false
  const speechId = props.draftSpeech?.id
  if (!speechId || batchWordInfoBusyMap.value[speechId]) return
  const targets =
    strategy === 'missing'
      ? wordItems.value.filter((w) => w.infoStatus !== 'ready')
      : wordItems.value
  if (!targets.length) {
    statusBanner.value = {
      tone: 'ok',
      message: '全部词汇信息均已就绪，无需继续生成',
    }
    return
  }
  batchWordInfoBusyMap.value = { ...batchWordInfoBusyMap.value, [speechId]: true }
  batchWordProgressMap.value = {
    ...batchWordProgressMap.value,
    [speechId]: { done: 0, total: targets.length },
  }
  const force = strategy === 'all'
  try {
    const chunkSize = 4
    for (let i = 0; i < targets.length; i += chunkSize) {
      const slice = targets.slice(i, i + chunkSize)
      await Promise.all(slice.map((item) => generateSingleWordInfo(item, force)))
      batchWordProgressMap.value = {
        ...batchWordProgressMap.value,
        [speechId]: { done: Math.min(targets.length, i + slice.length), total: targets.length },
      }
    }
    if (props.draftSpeech?.id === speechId) {
      statusBanner.value = {
        tone: 'ok',
        message:
          strategy === 'all'
            ? `已重新生成全部 ${targets.length} 个词汇的音标与释义`
            : `已继续补全 ${targets.length} 个缺失词汇的音标与释义`,
      }
    }
  } finally {
    batchWordInfoBusyMap.value = { ...batchWordInfoBusyMap.value, [speechId]: false }
  }
}

async function generateAllWordAudio(strategy: 'missing' | 'all' = 'missing') {
  const speechId = props.draftSpeech?.id
  const targets =
    strategy === 'missing'
      ? wordItems.value.filter((w) => w.audioStatus !== 'ready')
      : wordItems.value
  if (!speechId || !targets.length || batchWordAudioBusyMap.value[speechId]) return
  wordAudioChoiceOpen.value = false
  batchWordAudioBusyMap.value = { ...batchWordAudioBusyMap.value, [speechId]: true }
  batchWordProgressMap.value = {
    ...batchWordProgressMap.value,
    [speechId]: { done: 0, total: targets.length },
  }
  let readyCount = 0
  let fallbackCount = 0
  try {
    for (const item of targets) {
      await generateSingleWordAudio(item, strategy === 'all')
      const latest = wordMap.value[item.key]
      if (latest?.audioStatus === 'ready') readyCount += 1
      else fallbackCount += 1
      const curProg = batchWordProgressMap.value[speechId] ?? { done: 0, total: targets.length }
      batchWordProgressMap.value = {
        ...batchWordProgressMap.value,
        [speechId]: { done: curProg.done + 1, total: targets.length },
      }
    }
    if (props.draftSpeech?.id === speechId) {
      statusBanner.value =
        fallbackCount > 0
          ? {
              tone: 'warn',
              message: `单词音频处理完成：${readyCount} 词已缓存共享 WAV，${fallbackCount} 词将使用浏览器朗读`,
            }
          : {
              tone: 'ok',
              message: `已为 ${readyCount} 个单词变体生成并缓存共享发音音频`,
            }
    }
  } finally {
    batchWordAudioBusyMap.value = { ...batchWordAudioBusyMap.value, [speechId]: false }
  }
}

async function previewWord(item: WordStudioItem) {
  const key = `word-${item.key}`
  if (playingKey.value === key) {
    stopPreviewAudio()
    return
  }
  const spoken = item.word || item.key
  if (item.audioStatus === 'ready') {
    playAudioWithFallback(speaklabApi.wordAudioUrl(item.key, true), spoken, key)
    return
  }
  await generateSingleWordAudio(item, false)
  if (wordMap.value[item.key]?.audioStatus === 'ready') {
    playAudioWithFallback(speaklabApi.wordAudioUrl(item.key, true), spoken, key)
    return
  }
  speakWithBrowser(spoken, key)
}

function resetComposer() {
  stopPreviewAudio()
  titleInput.value = ''
  rawText.value = ''
  uploadedFileName.value = ''
  editingSentId.value = null
  splittingSentId.value = null
  sentenceAudioStatus.value = {}
  wordMap.value = {}
  statusBanner.value = null
  emit('setDraftSpeechId', null)
}

const ttsReadyCount = computed(
  () => splitSentences.value.filter((s) => sentenceAudioStatus.value[s.id] === 'ready' || s.hasTtsAudio).length,
)

const wordInfoReadyCount = computed(
  () => wordItems.value.filter((w) => w.infoStatus === 'ready').length,
)

const wordAudioReadyCount = computed(
  () => wordItems.value.filter((w) => w.audioStatus === 'ready').length,
)

onBeforeUnmount(() => {
  stopPreviewAudio()
})
</script>

<template>
  <Transition name="sl-comp-float">
    <aside
      v-if="open"
      class="sl-composer-card"
      role="region"
      :aria-label="draftSpeech ? '编辑口语文章与音频制作工作台' : '新增口语文章与音频制作工作台'"
      @click.stop
      @wheel.stop
    >
    <!-- Studio Header -->
    <header class="sl-comp-head">
      <div class="sl-comp-title-wrap">
        <span class="sl-comp-dot" aria-hidden="true" />
        <div class="sl-comp-titles">
          <h3 class="sl-comp-title">{{ draftSpeech ? '编辑文章 · 分句与音频工坊' : '新增文章 · 分句与音频工坊' }}</h3>
          <p class="sl-comp-sub">
            {{ draftSpeech ? `已创建「${draftSpeech.title}」· 所有微调实时入库` : '上传或输入英文/双语正文后点击「智能分句」即可微调并制备词句音频' }}
          </p>
        </div>
      </div>

      <div class="sl-comp-head-stats">
        <span class="sl-comp-stat">正文 {{ rawStats.words }} 词</span>
        <span class="sl-comp-stat">分句 {{ splitSentences.length }} 句</span>
        <span class="sl-comp-stat">句音频 {{ ttsReadyCount }}/{{ splitSentences.length }}</span>
        <span class="sl-comp-stat">词信息 {{ wordInfoReadyCount }}/{{ wordItems.length }}</span>
        <span class="sl-comp-stat">词音频 {{ wordAudioReadyCount }}/{{ wordItems.length }}</span>
      </div>

      <div class="sl-comp-head-actions">
        <button
          v-if="!draftSpeech && (titleInput || rawText)"
          type="button"
          class="sl-comp-ghost-btn"
          @click="resetComposer"
        >
          清空重置
        </button>
        <button
          v-if="draftSpeech"
          type="button"
          class="sl-comp-finish-btn"
          @click="$emit('finishAndPractice', draftSpeech.id)"
        >
          开始跟读本篇
        </button>
        <button
          type="button"
          class="sl-comp-close"
          title="关闭右侧工作台"
          aria-label="关闭右侧工作台"
          @click="$emit('close')"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M18 6 6 18M6 6l12 12" />
          </svg>
        </button>
      </div>
    </header>

    <!-- Status Feedback Banner -->
    <div v-if="statusBanner" class="sl-comp-banner" :class="statusBanner.tone" role="status">
      <span>{{ statusBanner.message }}</span>
      <button type="button" class="sl-banner-dismiss" aria-label="关闭提示" @click="statusBanner = null">×</button>
    </div>

    <!-- Two-Column Studio Workspace -->
    <div class="sl-comp-body">
      <!-- Left Column: Upload & Simple Editing -->
      <section class="sl-comp-left" aria-label="文章上传与正文编辑">
        <div class="sl-field-group">
          <label class="sl-field-label" for="sl-comp-title">文章标题</label>
          <input
            id="sl-comp-title"
            v-model="titleInput"
            type="text"
            class="sl-input"
            placeholder="例如：CET-6 演讲材料 / BBC 精听第 1 篇"
          />
        </div>

        <!-- Upload Dropzone -->
        <div
          class="sl-upload-zone"
          :class="{ over: dragOverFile }"
          role="button"
          tabindex="0"
          @click="fileInputRef?.click()"
          @keydown.enter.prevent="fileInputRef?.click()"
          @dragover.prevent="dragOverFile = true"
          @dragleave="dragOverFile = false"
          @drop.prevent="onFileDrop"
        >
          <input
            ref="fileInputRef"
            type="file"
            class="sl-hidden-file"
            accept=".txt,.md,.srt,.vtt,.csv,text/plain"
            @change="onFileChange"
          />
          <div class="sl-upload-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" y1="3" x2="12" y2="15" />
            </svg>
          </div>
          <div class="sl-upload-copy">
            <div class="sl-upload-main">
              {{ uploadedFileName ? `已选择：${uploadedFileName}（点击可重新上传）` : '点击或拖拽文件到此上传文章' }}
            </div>
            <div class="sl-upload-sub">支持 .txt / .md / .srt / .vtt，自动过滤字幕时间轴</div>
          </div>
        </div>

        <!-- Simple Text Editor + Quick Clean Actions -->
        <div class="sl-editor-box">
          <div class="sl-editor-toolbar">
            <span class="sl-field-label">正文简单编辑</span>
            <div class="sl-editor-tools">
              <button type="button" class="sl-tool-chip" :disabled="!rawText.trim()" @click="cleanBlankLines">
                整理空行
              </button>
              <button type="button" class="sl-tool-chip" :disabled="!rawText.trim()" @click="unwrapParagraphLines">
                合并断行
              </button>
              <button type="button" class="sl-tool-chip" @click="fillSampleText">
                填入示例
              </button>
              <button type="button" class="sl-tool-chip danger" :disabled="!rawText" @click="rawText = ''">
                清空
              </button>
            </div>
          </div>
          <div
            ref="editorRef"
            class="sl-textarea sl-para-editor"
            contenteditable="true"
            role="textbox"
            aria-multiline="true"
            aria-label="正文简单编辑"
            :data-empty="!rawText.trim()"
            data-placeholder="请粘贴、输入或上传英文文章（回车分段，段落间自动保持间距）..."
            @focus="onEditorFocus"
            @input="onEditorInput"
            @paste="onEditorPaste"
          />
          <div class="sl-editor-foot">
            <span class="sl-editor-meta">
              {{ rawStats.paragraphs }} 段 · 约 {{ rawStats.words }} 词 · 预计切分 {{ rawStats.estSentences }} 句
            </span>
            <button
              type="button"
              class="sl-split-cta"
              :disabled="splitting || !rawText.trim()"
              @click="handleSplitArticle"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="6" cy="6" r="3" />
                <circle cx="6" cy="18" r="3" />
                <line x1="20" y1="4" x2="8.12" y2="15.88" />
                <line x1="14.47" y1="14.48" x2="20" y2="20" />
                <line x1="8.12" y1="8.12" x2="12" y2="12" />
              </svg>
              <span>{{ splitting ? '处理中...' : draftSpeech ? '确认修改' : '进行文章分句' }}</span>
            </button>
          </div>
        </div>
      </section>

      <!-- Right Column: Split Fine-Tuning + Sentence Audio + Word Info & Audio -->
      <section class="sl-comp-right" aria-label="分句微调与词句音频制备">
        <!-- Segmented Tabs -->
        <div class="sl-comp-tabs-bar">
          <div class="sl-comp-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              class="sl-comp-tab"
              :class="{ active: activeTab === 'sentences' }"
              :aria-selected="activeTab === 'sentences'"
              @click="activeTab = 'sentences'"
            >
              <span>分句微调与句音频</span>
              <span class="sl-tab-badge">{{ splitSentences.length }}</span>
            </button>
            <button
              type="button"
              role="tab"
              class="sl-comp-tab"
              :class="{ active: activeTab === 'words' }"
              :aria-selected="activeTab === 'words'"
              @click="activeTab = 'words'"
            >
              <span>单词信息与音频</span>
              <span class="sl-tab-badge">{{ wordItems.length }}</span>
            </button>
          </div>

          <!-- Tab-Specific Batch Actions -->
          <div v-if="activeTab === 'sentences' && splitSentences.length" class="sl-batch-actions">
            <button
              type="button"
              class="sl-batch-btn"
              :disabled="batchTranslateBusy"
              @click="handleBatchTranslateClick"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="m5 8 6 6M4 14l6-6 2-3M2 5h12M7 2h1" />
                <path d="m22 22-5-10-5 10M14 18h6" />
              </svg>
              <span>{{ batchTranslateBusy ? '翻译生成中...' : '生成文章翻译' }}</span>
            </button>
            <button
              type="button"
              class="sl-batch-btn primary"
              :disabled="batchSentenceBusy"
              @click="handleBatchSentenceAudioClick"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
                <path d="M15.54 8.46a5 5 0 0 1 0 7.07" />
                <path d="M19.07 4.93a10 10 0 0 1 0 14.14" />
              </svg>
              <span>
                {{
                  batchSentenceBusy
                    ? `生成文章音频 ${batchSentencePct}%`
                    : '生成文章音频'
                }}
              </span>
            </button>
          </div>

          <div v-else-if="activeTab === 'words' && wordItems.length" class="sl-batch-actions">
            <button
              type="button"
              class="sl-tool-chip"
              :class="{ on: showAllWords }"
              @click="showAllWords = !showAllWords"
            >
              {{ showAllWords ? '显示全部词' : '仅重点词汇' }}
            </button>
            <button
              type="button"
              class="sl-batch-btn"
              :disabled="batchWordInfoBusy"
              @click="handleBatchWordInfoClick"
            >
              <span>
                {{
                  batchWordInfoBusy
                    ? `生成词信息 (${batchWordProgress.done}/${batchWordProgress.total})`
                    : `生成单词信息 (${wordInfoReadyCount}/${wordItems.length})`
                }}
              </span>
            </button>
            <button
              type="button"
              class="sl-batch-btn primary"
              :disabled="batchWordAudioBusy"
              @click="handleBatchWordAudioClick"
            >
              <span>
                {{
                  batchWordAudioBusy
                    ? `生成词音频 (${batchWordProgress.done}/${batchWordProgress.total})`
                    : `生成单词音频 (${wordAudioReadyCount}/${wordItems.length})`
                }}
              </span>
            </button>
          </div>
        </div>

        <!-- Sentence Audio Percentage Progress Bar -->
        <div
          v-if="activeTab === 'sentences' && batchSentenceBusy"
          class="sl-tts-prog-bar"
          role="progressbar"
          :aria-valuenow="batchSentencePct"
          aria-valuemin="0"
          aria-valuemax="100"
        >
          <div class="sl-tts-prog-head">
            <span>正在分段合成连贯语音并执行强制对齐切分...</span>
            <strong>{{ batchSentencePct }}%</strong>
          </div>
          <div class="sl-tts-prog-track">
            <div class="sl-tts-prog-fill" :style="{ width: `${batchSentencePct}%` }" />
          </div>
        </div>

        <!-- Inline Mode Choice Bar for sentence translation when partial/all translations already exist -->
        <div
          v-if="activeTab === 'sentences' && translateChoiceOpen && splitSentences.length"
          class="sl-word-choice-bar"
          role="dialog"
          aria-label="文章翻译生成选项"
        >
          <span class="sl-word-choice-text">
            已翻译 {{ translatedReadyCount }}/{{ splitSentences.length }} 句，剩余 {{ splitSentences.length - translatedReadyCount }} 句待补全
          </span>
          <div class="sl-word-choice-actions">
            <button
              type="button"
              class="sl-choice-pill"
              :disabled="splitSentences.length - translatedReadyCount === 0"
              @click="runBatchTranslate('missing')"
            >
              继续生成
            </button>
            <button
              type="button"
              class="sl-choice-pill primary"
              @click="runBatchTranslate('all')"
            >
              重新生成
            </button>
            <button
              type="button"
              class="sl-choice-close"
              aria-label="取消"
              @click="translateChoiceOpen = false"
            >
              ×
            </button>
          </div>
        </div>

        <!-- Inline Mode Choice Bar for sentence audio when partial/all audio already exists -->
        <div
          v-if="activeTab === 'sentences' && ttsAudioChoiceOpen && splitSentences.length"
          class="sl-word-choice-bar"
          role="dialog"
          aria-label="文章音频生成选项"
        >
          <span class="sl-word-choice-text">
            已生成 {{ ttsReadyCount }}/{{ splitSentences.length }} 句音频，剩余 {{ splitSentences.length - ttsReadyCount }} 句待补全
          </span>
          <div class="sl-word-choice-actions">
            <button
              type="button"
              class="sl-choice-pill"
              :disabled="splitSentences.length - ttsReadyCount === 0"
              @click="generateAllSentenceAudio('missing')"
            >
              继续生成
            </button>
            <button
              type="button"
              class="sl-choice-pill primary"
              @click="generateAllSentenceAudio('all')"
            >
              重新生成
            </button>
            <button
              type="button"
              class="sl-choice-close"
              aria-label="取消"
              @click="ttsAudioChoiceOpen = false"
            >
              ×
            </button>
          </div>
        </div>

        <!-- Inline Mode Choice Bar when partial/all word info already exists -->
        <div
          v-if="activeTab === 'words' && wordInfoChoiceOpen && wordItems.length"
          class="sl-word-choice-bar"
          role="dialog"
          aria-label="单词信息生成选项"
        >
          <span class="sl-word-choice-text">
            已生成 {{ wordInfoReadyCount }}/{{ wordItems.length }} 词，剩余 {{ wordItems.length - wordInfoReadyCount }} 词待补全
          </span>
          <div class="sl-word-choice-actions">
            <button
              type="button"
              class="sl-choice-pill"
              :disabled="wordItems.length - wordInfoReadyCount === 0"
              @click="runBatchWordInfo('missing')"
            >
              继续生成
            </button>
            <button
              type="button"
              class="sl-choice-pill primary"
              @click="runBatchWordInfo('all')"
            >
              重新生成
            </button>
            <button
              type="button"
              class="sl-choice-close"
              aria-label="取消"
              @click="wordInfoChoiceOpen = false"
            >
              ×
            </button>
          </div>
        </div>

        <!-- Inline Mode Choice Bar when partial/all shared word audio already exists -->
        <div
          v-if="activeTab === 'words' && wordAudioChoiceOpen && wordItems.length"
          class="sl-word-choice-bar"
          role="dialog"
          aria-label="单词音频生成选项"
        >
          <span class="sl-word-choice-text">
            已共享缓存 {{ wordAudioReadyCount }}/{{ wordItems.length }} 词，剩余 {{ wordItems.length - wordAudioReadyCount }} 词待生成
          </span>
          <div class="sl-word-choice-actions">
            <button
              type="button"
              class="sl-choice-pill"
              :disabled="wordItems.length - wordAudioReadyCount === 0"
              @click="generateAllWordAudio('missing')"
            >
              继续生成
            </button>
            <button
              type="button"
              class="sl-choice-pill primary"
              @click="generateAllWordAudio('all')"
            >
              重新生成
            </button>
            <button
              type="button"
              class="sl-choice-close"
              aria-label="取消"
              @click="wordAudioChoiceOpen = false"
            >
              ×
            </button>
          </div>
        </div>

        <!-- Empty State before splitting -->
        <div v-if="!splitSentences.length" class="sl-comp-empty">
          <div class="sl-comp-empty-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 6h16M4 12h10M4 18h14" />
              <circle cx="19" cy="14" r="3" />
            </svg>
          </div>
          <p class="sl-comp-empty-title">等待进行文章分句</p>
          <p class="sl-comp-empty-desc">
            在左侧上传文本或编辑正文后点击「进行文章分句」，即可在此逐句合并、拆分、编辑译文，并生成单词信息、单词音频与句子音频。
          </p>
        </div>

        <!-- Tab 1: Sentences Fine-Tuning + Sentence Audio -->
        <div v-else-if="activeTab === 'sentences'" class="sl-comp-scroll">
          <div class="sl-sent-list">
            <article
              v-for="(sent, idx) in splitSentences"
              :key="sent.id"
              class="sl-sent-card"
              :class="{ editing: editingSentId === sent.id, splitting: splittingSentId === sent.id }"
            >
              <div class="sl-sent-head">
                <div class="sl-sent-head-left">
                  <span class="sl-sent-idx">#{{ String(idx + 1).padStart(2, '0') }}</span>
                  <span class="sl-sent-words">{{ sent.en.split(/\s+/).filter(Boolean).length }} 词</span>
                  <span
                    class="sl-tts-pill"
                    :class="sentenceAudioStatus[sent.id] || 'idle'"
                  >
                    {{
                      sentenceAudioStatus[sent.id] === 'loading'
                        ? '生成中...'
                        : sentenceAudioStatus[sent.id] === 'ready'
                          ? '句子音频已生成'
                          : sentenceAudioStatus[sent.id] === 'fallback'
                            ? '浏览器朗读兜底'
                            : '音频待生成'
                    }}
                  </span>
                </div>

                <div class="sl-sent-actions">
                  <button
                    v-if="sentenceAudioStatus[sent.id] === 'ready' || sent.hasTtsAudio"
                    type="button"
                    class="sl-mini-act green"
                    :class="{ playing: playingKey === `sent-${sent.id}` }"
                    @click="previewSentence(sent)"
                  >
                    {{ playingKey === `sent-${sent.id}` ? '停止' : '播放' }}
                  </button>
                  <button
                    type="button"
                    class="sl-mini-act"
                    :disabled="sentenceAudioStatus[sent.id] === 'loading'"
                    @click="generateSingleSentenceAudio(sent, true)"
                  >
                    {{ sentenceAudioStatus[sent.id] === 'loading' ? '音频中...' : (sentenceAudioStatus[sent.id] === 'ready' || sent.hasTtsAudio) ? '重生成音频' : '生成音频' }}
                  </button>
                  <button
                    type="button"
                    class="sl-mini-act"
                    @click="beginEditSentence(sent)"
                  >
                    编辑
                  </button>
                  <button
                    type="button"
                    class="sl-mini-act"
                    :class="{ active: splittingSentId === sent.id }"
                    @click="toggleSplitPicker(sent.id)"
                  >
                    {{ splittingSentId === sent.id ? '取消拆分' : '拆分' }}
                  </button>
                  <button
                    type="button"
                    class="sl-mini-act"
                    :disabled="idx >= splitSentences.length - 1"
                    @click="draftSpeech && mergeNextFn(idx, draftSpeech.id)"
                  >
                    合并下句
                  </button>
                  <button
                    type="button"
                    class="sl-mini-act danger"
                    :disabled="splitSentences.length <= 1"
                    @click="draftSpeech && deleteSentenceFn(idx, draftSpeech.id)"
                  >
                    删除
                  </button>
                </div>
              </div>

              <!-- Inline Edit Form -->
              <div v-if="editingSentId === sent.id" class="sl-sent-edit-form">
                <textarea v-model="editEn" rows="2" class="sl-sent-input" placeholder="英文句子" />
                <input v-model="editZh" type="text" class="sl-sent-input" placeholder="中文译文（可选）" />
                <div class="sl-sent-edit-btns">
                  <button type="button" class="sl-mini-act green" @click="saveSentenceEdit(idx)">保存修改</button>
                  <button type="button" class="sl-mini-act" @click="editingSentId = null">取消</button>
                </div>
              </div>

              <!-- Precision Word-Boundary Split Mode -->
              <div v-else-if="splittingSentId === sent.id" class="sl-split-picker">
                <p class="sl-split-tip">点击两个词之间的「✂」即可在该位置将本句拆分为两句：</p>
                <div class="sl-split-tokens">
                  <template v-for="(tok, tIdx) in buildSplitTokens(sent.en)" :key="tIdx">
                    <span class="sl-split-word">{{ tok.label }}</span>
                    <button
                      v-if="tok.splitCharPos !== null"
                      type="button"
                      class="sl-split-cut-btn"
                      title="在此处拆分为两句"
                      @click="applySplitAt(idx, tok.splitCharPos)"
                    >
                      ✂
                    </button>
                  </template>
                </div>
              </div>

              <!-- Default Read View -->
              <div v-else class="sl-sent-content">
                <p class="sl-sent-en">{{ sent.en }}</p>
                <p v-if="sent.zh" class="sl-sent-zh">{{ sent.zh }}</p>
              </div>
            </article>
          </div>
        </div>

        <!-- Tab 2: Vocabulary Info & Word Audio -->
        <div v-else class="sl-comp-scroll">
          <div class="sl-word-grid">
            <article v-for="item in wordItems" :key="item.key" class="sl-word-card">
              <div class="sl-word-top">
                <div class="sl-word-head">
                  <span class="sl-word-text">{{ item.word }}</span>
                  <span v-if="item.result?.lemma && item.result.lemma !== item.word.toLowerCase()" class="sl-word-lemma">
                    → {{ item.result.lemma }}
                  </span>
                </div>
                <div class="sl-word-actions">
                  <button
                    type="button"
                    class="sl-mini-act"
                    :disabled="item.infoStatus === 'loading'"
                    @click="generateSingleWordInfo(item, item.infoStatus === 'ready')"
                  >
                    {{ item.infoStatus === 'loading' ? '生成中...' : item.infoStatus === 'ready' ? '刷新信息' : '生成信息' }}
                  </button>
                  <button
                    type="button"
                    class="sl-mini-act"
                    :class="{ green: item.audioStatus === 'ready' }"
                    :disabled="item.audioStatus === 'loading'"
                    :title="item.audioStatus === 'ready' ? '重新生成该词音频' : '生成该词音频'"
                    @click="generateSingleWordAudio(item, item.audioStatus === 'ready')"
                  >
                    {{ item.audioStatus === 'loading' ? '音频中...' : item.audioStatus === 'ready' ? '重生成音频' : '生成音频' }}
                  </button>
                </div>
              </div>

              <div v-if="item.result" class="sl-word-detail">
                <div class="sl-word-ipa-row">
                  <button
                    type="button"
                    class="sl-word-play-btn"
                    :class="{ playing: playingKey === `word-${item.key}` }"
                    :title="playingKey === `word-${item.key}` ? '停止' : '播放发音'"
                    @click="previewWord(item)"
                  >
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                      <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
                      <path d="M15.54 8.46a5 5 0 0 1 0 7.07" />
                    </svg>
                  </button>
                  <span class="sl-word-ipa">{{ item.result.ipa }}</span>
                </div>
                <div class="sl-word-defs">
                  <div v-for="(def, dIdx) in item.result.definitions.slice(0, 3)" :key="dIdx" class="sl-word-def-line">
                    <span v-if="def.isContextual" class="sl-word-ctx-tag">语境</span>
                    <span class="sl-word-pos">{{ def.pos }}</span>
                    <span>{{ def.meaning }}</span>
                  </div>
                </div>
              </div>
              <div v-else class="sl-word-placeholder sl-word-ipa-row">
                <button
                  type="button"
                  class="sl-word-play-btn"
                  :class="{ playing: playingKey === `word-${item.key}` }"
                  :title="playingKey === `word-${item.key}` ? '停止' : '播放发音'"
                  @click="previewWord(item)"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" />
                    <path d="M15.54 8.46a5 5 0 0 1 0 7.07" />
                  </svg>
                </button>
                <span>{{ item.infoStatus === 'loading' ? '正在查询音标与语境释义...' : '尚未生成单词信息，可点击右上角获取' }}</span>
              </div>
            </article>
          </div>
        </div>
      </section>
    </div>
  </aside>
  </Transition>
</template>

<style scoped>
.sl-composer-card {
  position: absolute;
  left: calc(var(--sl-edge-x, 24px) + var(--sl-left-card-w, clamp(270px, 22%, 380px)) + 16px);
  top: 8px;
  bottom: 18px;
  right: var(--sl-edge-x, 24px);
  z-index: 18;
  display: flex;
  flex-direction: column;
  border-radius: 22px;
  background: rgba(255, 254, 250, 0.96);
  backdrop-filter: blur(18px);
  border: 1px solid #cedbcb;
  box-shadow:
    0 24px 54px -14px rgba(24, 60, 52, 0.2),
    0 8px 20px -4px rgba(24, 60, 52, 0.08);
  overflow: hidden;
}
:global(.sl-stage.is-narrow) .sl-composer-card {
  left: var(--sl-edge-x, 16px);
  right: var(--sl-edge-x, 16px);
}

/* Header */
.sl-comp-head {
  padding: 13px 18px;
  border-bottom: 1px solid var(--line);
  background: linear-gradient(180deg, rgba(244, 248, 241, 0.92) 0%, rgba(255, 254, 250, 0.72) 100%);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-shrink: 0;
  flex-wrap: wrap;
}
.sl-comp-title-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.sl-comp-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--green);
  box-shadow: 0 0 0 4px rgba(35, 91, 75, 0.14);
  flex-shrink: 0;
}
.sl-comp-titles {
  min-width: 0;
}
.sl-comp-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--ink);
  line-height: 1.25;
}
.sl-comp-sub {
  margin: 2px 0 0;
  font-size: 11.5px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 480px;
}
.sl-comp-head-stats {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.sl-comp-stat {
  font-size: 11px;
  font-weight: 600;
  color: #4d6257;
  background: rgba(35, 91, 75, 0.07);
  border: 1px solid rgba(35, 91, 75, 0.12);
  border-radius: 999px;
  padding: 2px 9px;
  font-variant-numeric: tabular-nums;
}
.sl-comp-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.sl-comp-ghost-btn {
  height: 32px;
  padding: 0 12px;
  border-radius: 10px;
  border: 1px solid var(--line);
  background: #fff;
  color: var(--muted);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.sl-comp-ghost-btn:hover {
  color: var(--ink);
  border-color: #b5c6b0;
}
.sl-comp-finish-btn {
  height: 32px;
  padding: 0 14px;
  border-radius: 10px;
  border: 1px solid #1f5344;
  background: var(--green);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 4px 12px rgba(35, 91, 75, 0.25);
}
.sl-comp-finish-btn:hover {
  filter: brightness(1.06);
}
.sl-comp-close {
  width: 30px;
  height: 30px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.sl-comp-close:hover {
  background: rgba(35, 91, 75, 0.08);
  color: var(--ink);
}
.sl-comp-close svg {
  width: 16px;
  height: 16px;
}

/* Status Banner */
.sl-comp-banner {
  padding: 7px 16px;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-shrink: 0;
  border-bottom: 1px solid var(--line);
}
.sl-comp-banner.info {
  background: #eef4ec;
  color: #275847;
}
.sl-comp-banner.ok {
  background: #e4f2e8;
  color: #1c5b43;
}
.sl-comp-banner.warn {
  background: #fdf4e4;
  color: #8f5813;
}
.sl-banner-dismiss {
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
}

/* Main Split Grid */
.sl-comp-body {
  flex: 1;
  min-height: 0;
  display: flex;
  overflow: hidden;
}
.sl-comp-left {
  width: 38%;
  min-width: 290px;
  max-width: 430px;
  padding: 16px;
  border-right: 1px solid var(--line);
  background: rgba(248, 250, 245, 0.65);
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}
.sl-comp-right {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.sl-field-group {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.sl-field-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--ink);
}
.sl-input {
  height: 36px;
  padding: 0 11px;
  border-radius: 10px;
  border: 1px solid #cedacb;
  background: #fff;
  color: var(--ink);
  font-size: 13px;
  outline: none;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.sl-input:focus {
  border-color: var(--green);
  box-shadow: 0 0 0 3px rgba(35, 91, 75, 0.12);
}

/* Upload Dropzone */
.sl-upload-zone {
  border: 1.5px dashed #b7cab4;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.72);
  padding: 11px 12px;
  display: flex;
  align-items: center;
  gap: 11px;
  cursor: pointer;
  transition: border-color 150ms ease, background-color 150ms ease;
}
.sl-upload-zone:hover,
.sl-upload-zone.over {
  border-color: var(--green);
  background: #edf4ea;
}
.sl-hidden-file {
  display: none;
}
.sl-upload-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: rgba(35, 91, 75, 0.09);
  color: var(--green);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.sl-upload-icon svg {
  width: 17px;
  height: 17px;
}
.sl-upload-copy {
  min-width: 0;
}
.sl-upload-main {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sl-upload-sub {
  font-size: 11px;
  color: var(--muted);
  margin-top: 2px;
}

/* Textarea Editor */
.sl-editor-box {
  flex: 1;
  min-height: 220px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-editor-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.sl-editor-tools {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}
.sl-tool-chip {
  border: 1px solid #d3ddd0;
  background: #fff;
  color: #4f6358;
  border-radius: 999px;
  font-size: 11px;
  padding: 2px 9px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.sl-tool-chip:hover:not(:disabled) {
  background: #edf4ea;
  border-color: #9cb99b;
  color: var(--green);
}
.sl-tool-chip.on {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-tool-chip.danger:hover:not(:disabled) {
  background: #fbe8e6;
  border-color: #df9b96;
  color: #a6413b;
}
.sl-tool-chip:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.sl-textarea {
  flex: 1;
  min-height: 160px;
  width: 100%;
  resize: none;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid #cedacb;
  background: #fff;
  color: var(--ink);
  font-size: 13px;
  line-height: 1.65;
  outline: none;
  font-family: inherit;
  overflow-y: auto;
}
.sl-para-editor {
  position: relative;
  white-space: pre-wrap;
  word-break: break-word;
}
.sl-para-editor[data-empty='true']::before {
  content: attr(data-placeholder);
  color: #9aa79f;
  pointer-events: none;
  position: absolute;
  left: 14px;
  right: 14px;
  top: 12px;
}
.sl-textarea:focus {
  border-color: var(--green);
  box-shadow: 0 0 0 3px rgba(35, 91, 75, 0.11);
}
.sl-editor-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.sl-editor-meta {
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.sl-split-cta {
  height: 36px;
  padding: 0 15px;
  border-radius: 11px;
  border: 1px solid #1e4f41;
  background: linear-gradient(135deg, #286552 0%, var(--green) 100%);
  color: #fff;
  font-size: 12.5px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  box-shadow: 0 6px 16px -6px rgba(35, 91, 75, 0.4);
}
.sl-split-cta:hover:not(:disabled) {
  filter: brightness(1.06);
}
.sl-split-cta:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.sl-split-cta svg {
  width: 14px;
  height: 14px;
}

/* Right Workspace Tabs */
.sl-comp-tabs-bar {
  padding: 11px 16px;
  border-bottom: 1px solid var(--line);
  background: rgba(255, 254, 250, 0.85);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.sl-comp-tabs {
  display: inline-flex;
  padding: 3px;
  border-radius: 12px;
  background: #edf2e8;
  border: 1px solid #d5e0cf;
  gap: 3px;
}
.sl-comp-tab {
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: #53665b;
  font-size: 12.5px;
  font-weight: 600;
  padding: 5px 12px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}
.sl-comp-tab.active {
  background: #fff;
  color: var(--green);
  box-shadow: 0 2px 6px rgba(24, 60, 52, 0.08);
}
.sl-tab-badge {
  font-size: 10.5px;
  padding: 0 6px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.1);
  color: var(--green);
  font-variant-numeric: tabular-nums;
}
.sl-batch-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
}
.sl-batch-btn {
  height: 30px;
  padding: 0 11px;
  border-radius: 9px;
  border: 1px solid #c9d8c5;
  background: #fff;
  color: var(--ink);
  font-size: 11.5px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
}
.sl-batch-btn:hover:not(:disabled) {
  background: #edf4ea;
  border-color: #96b594;
}
.sl-batch-btn.primary {
  background: var(--green);
  border-color: #1f5344;
  color: #fff;
}
.sl-batch-btn.primary:hover:not(:disabled) {
  filter: brightness(1.06);
  background: var(--green);
}
.sl-batch-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.sl-batch-btn svg {
  width: 14px;
  height: 14px;
}

/* Empty Prompt */
.sl-comp-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 36px 28px;
}
.sl-comp-empty-icon {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  background: rgba(35, 91, 75, 0.08);
  color: var(--green);
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 12px;
}
.sl-comp-empty-icon svg {
  width: 24px;
  height: 24px;
}
.sl-comp-empty-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 700;
  color: var(--ink);
}
.sl-comp-empty-desc {
  margin: 6px 0 0;
  max-width: 420px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--muted);
}

/* Scrollable Panels */
.sl-comp-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 14px 16px;
}
.sl-comp-scroll::-webkit-scrollbar {
  width: 5px;
}
.sl-comp-scroll::-webkit-scrollbar-thumb {
  background: rgba(35, 91, 75, 0.2);
  border-radius: 999px;
}

/* Sentence List */
.sl-sent-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.sl-sent-card {
  border: 1px solid #dce5d7;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.86);
  padding: 11px 13px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.sl-sent-card:hover {
  border-color: #bfd0b8;
  box-shadow: 0 4px 12px -4px rgba(24, 60, 52, 0.09);
}
.sl-sent-card.editing,
.sl-sent-card.splitting {
  border-color: var(--green);
  background: #f9fcf7;
}
.sl-sent-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 7px;
}
.sl-sent-head-left {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sl-sent-idx {
  font-size: 11px;
  font-weight: 700;
  color: var(--green);
  background: rgba(35, 91, 75, 0.09);
  border-radius: 999px;
  padding: 1px 7px;
  font-variant-numeric: tabular-nums;
}
.sl-sent-words {
  font-size: 11px;
  color: var(--muted);
}
.sl-tts-pill {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 999px;
}
.sl-tts-pill.idle {
  color: #6c7e73;
  background: #eef2ec;
}
.sl-tts-pill.loading {
  color: #945d14;
  background: #fbf0dd;
}
.sl-tts-pill.ready {
  color: #1f634a;
  background: #dff0e5;
}
.sl-tts-pill.fallback {
  color: #8f5813;
  background: #fdf2de;
}
.sl-sent-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.sl-mini-act {
  border: 1px solid #d5dfd1;
  background: #fff;
  color: #495d52;
  border-radius: 8px;
  font-size: 11px;
  font-weight: 500;
  padding: 3px 8px;
  cursor: pointer;
  transition: background-color 130ms ease, border-color 130ms ease, color 130ms ease;
}
.sl-mini-act:hover:not(:disabled) {
  background: #edf4ea;
  border-color: #9ebda0;
  color: var(--ink);
}
.sl-mini-act.green {
  color: var(--green);
  border-color: #b7cfb6;
  background: #f2f7ef;
}
.sl-mini-act.green:hover:not(:disabled) {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-mini-act.playing,
.sl-mini-act.active {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-mini-act.danger:hover:not(:disabled) {
  background: #fbe8e6;
  border-color: #e09c97;
  color: #aa3f39;
}
.sl-mini-act:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.sl-sent-en {
  margin: 0;
  font-family: Georgia, 'Times New Roman', serif;
  font-size: 14.5px;
  line-height: 1.5;
  color: var(--ink);
}
.sl-sent-zh {
  margin: 4px 0 0;
  font-size: 12px;
  line-height: 1.45;
  color: var(--muted);
}

.sl-sent-edit-form {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sl-sent-input {
  width: 100%;
  padding: 7px 10px;
  border-radius: 9px;
  border: 1px solid #c6d5c2;
  background: #fff;
  color: var(--ink);
  font-size: 12.5px;
  font-family: inherit;
  outline: none;
}
.sl-sent-input:focus {
  border-color: var(--green);
}
.sl-sent-edit-btns {
  display: flex;
  gap: 6px;
}

.sl-split-tip {
  margin: 0 0 8px;
  font-size: 11.5px;
  color: var(--green);
  font-weight: 500;
}
.sl-split-tokens {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px;
  line-height: 1.8;
}
.sl-split-word {
  font-family: Georgia, 'Times New Roman', serif;
  font-size: 14px;
  color: var(--ink);
}
.sl-split-cut-btn {
  border: 1px dashed #b2c7b0;
  background: #f1f6ee;
  color: var(--green);
  border-radius: 6px;
  font-size: 11px;
  padding: 0 5px;
  height: 20px;
  cursor: pointer;
}
.sl-split-cut-btn:hover {
  background: var(--green);
  border-style: solid;
  border-color: var(--green);
  color: #fff;
}

/* Vocabulary Grid */
.sl-word-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(225px, 1fr));
  gap: 10px;
}
.sl-word-card {
  border: 1px solid #dce5d7;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.88);
  padding: 11px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-word-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px;
}
.sl-word-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}
.sl-word-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px;
  min-width: 0;
}
.sl-word-text {
  font-size: 14.5px;
  font-weight: 700;
  color: var(--ink);
  word-break: break-word;
}
.sl-word-lemma {
  font-size: 11px;
  color: var(--muted);
}
.sl-word-badge {
  flex-shrink: 0;
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: #eef2ec;
  color: #6a7d71;
}
.sl-word-badge.ready {
  background: #dff0e5;
  color: #1f634a;
}
.sl-word-badge.loading {
  background: #fbf0dd;
  color: #945d14;
}
.sl-word-badge.fallback {
  background: #fdf2de;
  color: #8f5813;
}
.sl-word-detail {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.sl-word-ipa-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sl-word-play-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 999px;
  border: 1px solid #c9dac3;
  background: #f2f8ef;
  color: var(--green);
  cursor: pointer;
  flex-shrink: 0;
  padding: 0;
}
.sl-word-play-btn svg {
  width: 13px;
  height: 13px;
}
.sl-word-play-btn:hover,
.sl-word-play-btn.playing {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-word-ipa {
  font-size: 12px;
  color: var(--green);
  font-family: 'Lucida Sans Unicode', 'Segoe UI', sans-serif;
}
.sl-word-defs {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.sl-word-def-line {
  font-size: 11.5px;
  line-height: 1.4;
  color: #3a4a41;
}
.sl-word-ctx-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 5px;
  border-radius: 4px;
  background: #e4f2e7;
  color: var(--green);
  font-size: 10.5px;
  font-weight: 700;
  margin-right: 4px;
}
.sl-word-pos {
  font-weight: 700;
  color: var(--green);
  margin-right: 4px;
}
.sl-word-placeholder {
  flex: 1;
  font-size: 11.5px;
  color: #8c9c92;
  line-height: 1.45;
}
.sl-word-foot {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
  padding-top: 6px;
  border-top: 1px dashed var(--line);
}
.sl-word-choice-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 14px;
  background: #f3f7f1;
  border-bottom: 1px solid var(--line);
}
.sl-word-choice-text {
  font-size: 12px;
  color: #3a4a41;
  font-weight: 500;
}
.sl-word-choice-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sl-choice-pill {
  padding: 4px 10px;
  border-radius: 7px;
  border: 1px solid #c6d5c2;
  background: #fff;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}
.sl-choice-pill:hover:not(:disabled) {
  border-color: var(--green);
  background: #edf5ea;
}
.sl-choice-pill:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.sl-choice-pill.primary {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-choice-pill.primary:hover:not(:disabled) {
  filter: brightness(1.05);
}
.sl-choice-close {
  border: none;
  background: transparent;
  color: var(--muted);
  font-size: 16px;
  line-height: 1;
  padding: 2px 6px;
  cursor: pointer;
}
.sl-tts-prog-bar {
  padding: 8px 14px;
  background: #f3f7f1;
  border-bottom: 1px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.sl-tts-prog-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: #3a4a41;
}
.sl-tts-prog-head strong {
  color: var(--green);
  font-variant-numeric: tabular-nums;
}
.sl-tts-prog-track {
  height: 6px;
  border-radius: 999px;
  background: #dce6d9;
  overflow: hidden;
}
.sl-tts-prog-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #2d7a5e, #48a17e);
  transition: width 0.4s ease;
}
.sl-comp-float-enter-active {
  transition:
    opacity 240ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 260ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-comp-float-leave-active {
  transition:
    opacity 160ms ease,
    transform 170ms ease;
}
.sl-comp-float-enter-from,
.sl-comp-float-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.98);
}
@media (prefers-reduced-motion: reduce) {
  .sl-comp-float-enter-active,
  .sl-comp-float-leave-active {
    transition: opacity 140ms ease;
  }
  .sl-comp-float-enter-from,
  .sl-comp-float-leave-to {
    transform: none;
  }
}
</style>

<style>
.sl-para-editor p,
.sl-para-editor div {
  margin: 0 0 16px;
  min-height: 1.65em;
}
.sl-para-editor p:last-child,
.sl-para-editor div:last-child {
  margin-bottom: 0;
}
</style>
