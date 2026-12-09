import { computed, onMounted, ref } from 'vue'
import { speaklabApi } from '../../../../api/modules/speaklab'
import type { PlayMode, RepeatCount, SentenceScoreReport, SpeechDocument, SpeechSentence, WordLookupResult } from '../types'
import { createSampleSpeeches, parseImportedText, tokenizeSentenceWords } from '../utils/speechUtils'

const PROGRESS_STORAGE_KEY = 'speaklab_learning_progress_v1'

interface StoredProgress {
  activeSpeechId?: string
  indexBySpeech?: Record<string, number>
}

function loadStoredProgress(): StoredProgress {
  if (typeof window === 'undefined' || !window.localStorage) return {}
  try {
    const raw = window.localStorage.getItem(PROGRESS_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

export function useSpeakLabStore() {
  const speeches = ref<SpeechDocument[]>(createSampleSpeeches())
  const storedProgress = loadStoredProgress()
  const indexBySpeech = ref<Record<string, number>>({ ...(storedProgress.indexBySpeech ?? {}) })
  const activeSpeechId = ref<string>(speeches.value[0]?.id ?? '')
  const activeIndex = ref<number>(0)

  function persistProgress() {
    if (typeof window === 'undefined' || !window.localStorage) return
    try {
      const payload: StoredProgress = {
        activeSpeechId: activeSpeechId.value,
        indexBySpeech: indexBySpeech.value,
      }
      window.localStorage.setItem(PROGRESS_STORAGE_KEY, JSON.stringify(payload))
    } catch {
      // ignore storage quota errors
    }
  }

  function clampIndexForSpeech(speechId: string, idx: number): number {
    const doc = speeches.value.find((s) => s.id === speechId)
    const max = (doc?.sentences.length ?? 0) - 1
    if (max < 0) return 0
    return Math.max(0, Math.min(max, idx))
  }

  function saveCurrentSpeechProgress() {
    if (!activeSpeechId.value) return
    indexBySpeech.value = {
      ...indexBySpeech.value,
      [activeSpeechId.value]: activeIndex.value,
    }
    persistProgress()
  }

  const scriptHidden = ref(true)
  const immersiveMode = ref(false)
  const zhHidden = ref(false)
  const editMode = ref(false)
  const weakOnly = ref(false)

  const speed = ref<number>(1.0)
  const slowActive = ref<boolean>(false)
  const repeatCount = ref<RepeatCount>(1)
  const playMode = ref<PlayMode>('single')

  function upsertDoc(doc: SpeechDocument) {
    const idx = speeches.value.findIndex((s) => s.id === doc.id)
    const existing = idx >= 0 ? speeches.value[idx] : null
    doc.sentences.forEach((s) => {
      if (!s.hasSavedAudio) {
        s.attempts = 0
        s.bestScore = null
        s.lastReport = undefined
        s.history = []
        return
      }
      const prevSent = existing?.sentences.find((ps) => ps.id === s.id)
      if (prevSent?.history?.length) {
        s.history = prevSent.history
      } else if (s.lastReport && s.hasSavedAudio) {
        s.history = [
          {
            id: `persisted-${s.lastReport.timestamp}`,
            report: s.lastReport,
            audioUrl: s.savedAudioUrl,
            isSavedAudio: s.hasSavedAudio,
          },
        ]
      } else {
        s.history = s.history ?? []
      }
    })
    if (idx >= 0) {
      speeches.value[idx] = doc
    } else {
      speeches.value.unshift(doc)
    }
  }

  async function hydrateFromBackend() {
    try {
      const items = await speaklabApi.listSpeeches()
      if (!items.length) return
      const loaded = await Promise.all(items.map((item) => speaklabApi.getSpeech(item.id)))
      if (loaded.length) {
        loaded.forEach((doc) => {
          doc.sentences.forEach((s) => {
            if (!s.hasSavedAudio) {
              s.attempts = 0
              s.bestScore = null
              s.lastReport = undefined
              s.history = []
            }
          })
        })
        speeches.value = loaded
        const savedSpeechId = loadStoredProgress().activeSpeechId
        const targetDoc =
          (savedSpeechId ? loaded.find((d) => d.id === savedSpeechId) : undefined) ?? loaded[0]
        activeSpeechId.value = targetDoc.id
        const savedIdx = indexBySpeech.value[targetDoc.id] ?? 0
        activeIndex.value = clampIndexForSpeech(targetDoc.id, savedIdx)
        persistProgress()
        await hydrateSpeechWordCache(targetDoc.id)
      }
    } catch {
      // Keep built-in samples if backend is unavailable in standalone frontend preview
    }
  }

  onMounted(() => {
    hydrateFromBackend()
  })

  const activeSpeech = computed<SpeechDocument | null>(
    () => speeches.value.find((s) => s.id === activeSpeechId.value) ?? speeches.value[0] ?? null,
  )

  const sentences = computed<SpeechSentence[]>(() => activeSpeech.value?.sentences ?? [])

  const visibleSentences = computed<Array<{ sentence: SpeechSentence; originalIndex: number }>>(() => {
    const all = sentences.value.map((sentence, originalIndex) => ({ sentence, originalIndex }))
    if (!weakOnly.value) return all
    const filtered = all.filter(
      (item) => item.sentence.isKey || (item.sentence.bestScore !== null && item.sentence.bestScore < 75),
    )
    return filtered.length ? filtered : all
  })

  const currentSentence = computed<SpeechSentence | null>(
    () => sentences.value[activeIndex.value] ?? null,
  )

  const stats = computed(() => {
    const list = sentences.value
    const total = list.length
    const practiced = list.filter((s) => s.hasSavedAudio && s.attempts > 0 && s.bestScore !== null)
    const avg = practiced.length
      ? Math.round(practiced.reduce((acc, s) => acc + (s.bestScore ?? 0), 0) / practiced.length)
      : 0
    const weakCount = list.filter((s) => s.isKey || (s.bestScore !== null && s.bestScore < 75)).length
    return {
      total,
      practicedCount: practiced.length,
      avgScore: avg,
      weakCount,
      progressPct: total ? Math.round((practiced.length / total) * 100) : 0,
    }
  })

  async function selectSpeech(id: string) {
    const isSameSpeech = activeSpeechId.value === id
    if (!isSameSpeech) {
      saveCurrentSpeechProgress()
      activeSpeechId.value = id
      const savedIdx = indexBySpeech.value[id] ?? 0
      activeIndex.value = clampIndexForSpeech(id, savedIdx)
      persistProgress()
      // Clear previous speech's word cache immediately before loading the target speech
      wordCache.value = {}
      wordLoadingMap.value = {}
      hydratedWordSpeechId.value = ''
    }
    try {
      const [doc] = await Promise.all([
        speaklabApi.getSpeech(id),
        hydrateSpeechWordCache(id, false),
      ])
      upsertDoc(doc)
      if (activeSpeechId.value === id) {
        activeIndex.value = clampIndexForSpeech(id, activeIndex.value)
        saveCurrentSpeechProgress()
      }
    } catch {
      // fallback to local in-memory doc
    }
  }

  function setActiveIndex(idx: number) {
    const max = sentences.value.length - 1
    if (max < 0) {
      activeIndex.value = 0
      saveCurrentSpeechProgress()
      return
    }
    activeIndex.value = Math.max(0, Math.min(max, idx))
    saveCurrentSpeechProgress()
  }

  function resolveSteppedIndex(delta: number): number {
    if (!weakOnly.value) {
      const max = sentences.value.length - 1
      if (max < 0) return 0
      return Math.max(0, Math.min(max, activeIndex.value + delta))
    }
    const items = visibleSentences.value
    if (!items.length) return activeIndex.value + delta
    const pos = items.findIndex((item) => item.originalIndex === activeIndex.value)
    if (pos < 0) {
      return delta >= 0 ? items[0].originalIndex : items[items.length - 1].originalIndex
    }
    const nextPos = Math.max(0, Math.min(items.length - 1, pos + (delta > 0 ? 1 : -1)))
    return items[nextPos].originalIndex
  }

  function stepSentence(delta: number) {
    setActiveIndex(resolveSteppedIndex(delta))
  }

  function cycleRepeat() {
    repeatCount.value =
      repeatCount.value === 1
        ? 2
        : repeatCount.value === 2
          ? 3
          : repeatCount.value === 3
            ? 'infinite'
            : 1
  }

  function setRepeatCount(val: RepeatCount) {
    repeatCount.value = val
  }

  async function importSpeech(title: string, rawText: string): Promise<SpeechDocument | null> {
    try {
      const doc = await speaklabApi.importSpeech(title, rawText)
      upsertDoc(doc)
      activeSpeechId.value = doc.id
      activeIndex.value = 0
      return doc
    } catch {
      // Offline fallback
    }
    const pairs = parseImportedText(rawText)
    if (!pairs.length) return null
    const id = `speech-${Date.now()}`
    const doc: SpeechDocument = {
      id,
      title: title.trim() || `演讲稿 ${speeches.value.length + 1}`,
      createdAt: Date.now(),
      updatedAt: Date.now(),
      sentences: pairs.map((p, idx) => ({
        id: `${id}-${idx + 1}`,
        en: p.en,
        zh: p.zh,
        bestScore: null,
        attempts: 0,
        hasSavedAudio: false,
        hasTtsAudio: false,
      })),
    }
    speeches.value.unshift(doc)
    activeSpeechId.value = doc.id
    activeIndex.value = 0
    return doc
  }

  async function replaceSpeechSentences(
    speechId: string,
    title: string,
    rawText: string,
  ): Promise<SpeechDocument | null> {
    try {
      const doc = await speaklabApi.replaceSpeechSentences(speechId, title, rawText)
      upsertDoc(doc)
      if (activeSpeechId.value === doc.id) {
        activeIndex.value = clampIndexForSpeech(doc.id, activeIndex.value)
        saveCurrentSpeechProgress()
      }
      return doc
    } catch {
      const existing = speeches.value.find((s) => s.id === speechId)
      if (!existing) return null
      const pairs = parseImportedText(rawText)
      if (!pairs.length) return null
      if (title.trim()) existing.title = title.trim()
      existing.updatedAt = Date.now()
      existing.sentences = pairs.map((p, idx) => ({
        id: `${speechId}-${Date.now()}-${idx + 1}`,
        en: p.en,
        zh: p.zh,
        bestScore: null,
        attempts: 0,
        hasSavedAudio: false,
        hasTtsAudio: false,
      }))
      if (activeSpeechId.value === existing.id) {
        activeIndex.value = clampIndexForSpeech(existing.id, activeIndex.value)
        saveCurrentSpeechProgress()
      }
      return existing
    }
  }

  async function deleteSpeech(speechId: string) {
    const idx = speeches.value.findIndex((s) => s.id === speechId)
    if (idx < 0) return
    const deletingActive = activeSpeechId.value === speechId
    speeches.value.splice(idx, 1)
    if (deletingActive) {
      const fallback = speeches.value[idx] ?? speeches.value[idx - 1] ?? speeches.value[0] ?? null
      activeSpeechId.value = fallback?.id ?? ''
      activeIndex.value = fallback ? clampIndexForSpeech(fallback.id, indexBySpeech.value[fallback.id] ?? 0) : 0
      persistProgress()
    }
    try {
      await speaklabApi.deleteSpeech(speechId)
    } catch {
      // keep optimistic removal if backend offline
    }
  }

  async function reorderSpeeches(orderedIds: string[]) {
    const map = new Map(speeches.value.map((s) => [s.id, s]))
    const nextList: SpeechDocument[] = []
    orderedIds.forEach((id) => {
      const doc = map.get(id)
      if (doc) {
        nextList.push(doc)
        map.delete(id)
      }
    })
    map.forEach((doc) => nextList.push(doc))
    speeches.value = nextList
    try {
      await speaklabApi.reorderSpeeches(nextList.map((s) => s.id))
    } catch {
      // keep optimistic UI order if backend offline
    }
  }

  function resolveDoc(targetSpeechId?: string): SpeechDocument | null {
    if (targetSpeechId) {
      return speeches.value.find((s) => s.id === targetSpeechId) ?? null
    }
    return activeSpeech.value
  }

  async function updateSentenceText(index: number, en: string, zh: string, targetSpeechId?: string) {
    const doc = resolveDoc(targetSpeechId)
    const sent = doc?.sentences[index]
    if (!doc || !sent) return
    sent.en = en.trim()
    sent.zh = zh.trim()
    sent.hasTtsAudio = false
    try {
      const updated = await speaklabApi.updateSentence(doc.id, sent.id, en, zh)
      upsertDoc(updated)
    } catch {
      // keep optimistic update
    }
  }

  // Local fallback archive preserving original translation/audio across merge/split even offline
  const localArchives: Record<
    string,
    Record<
      string,
      {
        zh: string
        isKey: boolean
        hasTtsAudio: boolean
        ttsSizeBytes?: number | null
        ttsDurationSec?: number | null
      }
    >
  > = {}

  function archiveKey(en: string): string {
    return en.trim().replace(/\s+/g, ' ')
  }

  function archiveLocalSentence(speechId: string, sent: SpeechSentence) {
    const key = archiveKey(sent.en)
    if (!key) return
    const bucket = (localArchives[speechId] ??= {})
    const prev = bucket[key]
    bucket[key] = {
      zh: sent.zh.trim() || prev?.zh || '',
      isKey: Boolean(sent.isKey || prev?.isKey),
      hasTtsAudio: Boolean(sent.hasTtsAudio || prev?.hasTtsAudio),
      ttsSizeBytes: sent.ttsSizeBytes ?? prev?.ttsSizeBytes ?? null,
      ttsDurationSec: sent.ttsDurationSec ?? prev?.ttsDurationSec ?? null,
    }
  }

  async function toggleKeySentence(index: number, targetSpeechId?: string) {
    const doc = resolveDoc(targetSpeechId)
    const sent = doc?.sentences[index]
    if (!doc || !sent) return
    sent.isKey = !sent.isKey
    archiveLocalSentence(doc.id, sent)
    try {
      const updated = await speaklabApi.toggleKeySentence(doc.id, sent.id)
      upsertDoc(updated)
    } catch {
      // keep optimistic update offline
    }
  }

  async function mergeWithNext(index: number, targetSpeechId?: string) {
    const doc = resolveDoc(targetSpeechId)
    const sent = doc?.sentences[index]
    if (!doc || !sent || index >= doc.sentences.length - 1) return
    const next = doc.sentences[index + 1]
    archiveLocalSentence(doc.id, sent)
    archiveLocalSentence(doc.id, next)
    try {
      const updated = await speaklabApi.mergeNext(doc.id, sent.id)
      upsertDoc(updated)
      return
    } catch {
      const mergedEn = `${sent.en} ${next.en}`.trim()
      const restored = localArchives[doc.id]?.[archiveKey(mergedEn)]
      sent.en = mergedEn
      sent.zh = restored?.zh ?? ''
      sent.isKey = restored?.isKey ?? false
      sent.hasTtsAudio = restored?.hasTtsAudio ?? false
      sent.ttsSizeBytes = restored?.ttsSizeBytes ?? null
      sent.ttsDurationSec = restored?.ttsDurationSec ?? null
      sent.bestScore = null
      sent.attempts = 0
      sent.hasSavedAudio = false
      sent.savedAudioUrl = undefined
      sent.lastReport = undefined
      doc.sentences.splice(index + 1, 1)
    }
  }

  async function splitSentenceAt(index: number, charPos: number, targetSpeechId?: string) {
    const doc = resolveDoc(targetSpeechId)
    const sent = doc?.sentences[index]
    if (!doc || !sent) return
    archiveLocalSentence(doc.id, sent)
    try {
      const updated = await speaklabApi.splitSentence(doc.id, sent.id, charPos)
      upsertDoc(updated)
      return
    } catch {
      const en = sent.en
      const pos = Math.max(1, Math.min(en.length - 1, charPos))
      const left = en.slice(0, pos).trim()
      const right = en.slice(pos).trim()
      if (!left || !right) return
      const leftArchived = localArchives[doc.id]?.[archiveKey(left)]
      const rightArchived = localArchives[doc.id]?.[archiveKey(right)]

      sent.en = left
      sent.zh = leftArchived?.zh ?? ''
      sent.isKey = leftArchived?.isKey ?? false
      sent.hasTtsAudio = leftArchived?.hasTtsAudio ?? false
      sent.ttsSizeBytes = leftArchived?.ttsSizeBytes ?? null
      sent.ttsDurationSec = leftArchived?.ttsDurationSec ?? null
      sent.bestScore = null
      sent.attempts = 0
      sent.hasSavedAudio = false
      sent.savedAudioUrl = undefined
      sent.lastReport = undefined

      doc.sentences.splice(index + 1, 0, {
        id: `${doc.id}-split-${Date.now()}`,
        en: right,
        zh: rightArchived?.zh ?? '',
        isKey: rightArchived?.isKey ?? false,
        bestScore: null,
        attempts: 0,
        hasSavedAudio: false,
        hasTtsAudio: rightArchived?.hasTtsAudio ?? false,
        ttsSizeBytes: rightArchived?.ttsSizeBytes ?? null,
        ttsDurationSec: rightArchived?.ttsDurationSec ?? null,
      })
    }
  }

  async function deleteSentence(index: number, targetSpeechId?: string) {
    const doc = resolveDoc(targetSpeechId)
    const sent = doc?.sentences[index]
    if (!doc || !sent || doc.sentences.length <= 1) return
    try {
      const updated = await speaklabApi.deleteSentence(doc.id, sent.id)
      upsertDoc(updated)
    } catch {
      doc.sentences.splice(index, 1)
    }
    if (activeSpeechId.value === doc.id && activeIndex.value >= doc.sentences.length) {
      activeIndex.value = Math.max(0, doc.sentences.length - 1)
    }
  }

  function markSentenceTtsReady(
    speechId: string,
    sentenceId: string,
    sizeBytes?: number | null,
    durationSec?: number | null,
  ) {
    const doc = speeches.value.find((s) => s.id === speechId)
    const sent = doc?.sentences.find((s) => s.id === sentenceId)
    if (sent) {
      sent.hasTtsAudio = true
      if (sizeBytes !== undefined) sent.ttsSizeBytes = sizeBytes
      if (durationSec !== undefined) sent.ttsDurationSec = durationSec
    }
  }

  async function retranslateSentence(
    index: number,
    targetSpeechId?: string,
  ): Promise<{ source: string; message: string }> {
    const doc = resolveDoc(targetSpeechId)
    const sent = doc?.sentences[index]
    if (!doc || !sent) {
      return { source: 'error', message: '当前句子不存在' }
    }
    try {
      const res = await speaklabApi.retranslateSentence(doc.id, sent.id)
      upsertDoc(res.doc)
      return { source: res.source, message: res.message }
    } catch {
      return { source: 'offline', message: '后端服务未连接，无法调用翻译接口，您可直接在下方手动修改译文' }
    }
  }

  async function retranslateSpeech(
    targetSpeechId?: string,
    mode: 'missing' | 'all' = 'all',
  ): Promise<{ source: string; message: string; translatedCount: number }> {
    const doc = resolveDoc(targetSpeechId)
    if (!doc) {
      return { source: 'error', message: '未找到文稿', translatedCount: 0 }
    }
    if (mode === 'missing' && !doc.sentences.some((s) => !s.zh.trim())) {
      return { source: 'noop', message: '全文所有句子均已有翻译，无需继续生成', translatedCount: 0 }
    }
    try {
      const res = await speaklabApi.retranslateSpeech(doc.id, mode)
      upsertDoc(res.doc)
      return { source: res.source, message: res.message, translatedCount: res.translatedCount }
    } catch {
      return {
        source: 'offline',
        message: '后端服务未连接，无法重译整篇文章',
        translatedCount: 0,
      }
    }
  }

  // ---- Word Info Cache & Progress for Current Sentence ----
  const wordCache = ref<Record<string, WordLookupResult>>({})
  const wordLoadingMap = ref<Record<string, boolean>>({})
  const hydratedWordSpeechId = ref('')

  async function hydrateSpeechWordCache(speechId: string, clearFirst = true): Promise<void> {
    if (clearFirst) {
      wordCache.value = {}
      wordLoadingMap.value = {}
    }
    if (!speechId) return
    try {
      const items = await speaklabApi.getSpeechWordsCache(speechId)
      if (activeSpeechId.value === speechId) {
        wordCache.value = items
        hydratedWordSpeechId.value = speechId
      }
    } catch {
      // ignore cache hydration failure in offline mode
    }
  }

  function extractSentenceWordTokens(en: string): Array<{ key: string; word: string }> {
    const seen = new Set<string>()
    const list: Array<{ key: string; word: string }> = []
    for (const tok of tokenizeSentenceWords(en)) {
      if (!tok.clickable || !tok.clean) continue
      const key = tok.clean.toLowerCase()
      if (!seen.has(key)) {
        seen.add(key)
        list.push({ key, word: tok.clean })
      }
    }
    return list
  }

  async function ensureWordLookup(word: string, contextSentence: string, force = false): Promise<WordLookupResult | null> {
    const clean = word.trim()
    const key = clean.toLowerCase()
    if (!key) return null
    if (!force && wordCache.value[key]) {
      return wordCache.value[key]
    }
    wordLoadingMap.value = { ...wordLoadingMap.value, [key]: true }
    try {
      const res = await speaklabApi.lookupWord(clean, contextSentence, force, activeSpeechId.value)
      wordCache.value = { ...wordCache.value, [key]: res }
      return res
    } catch {
      const fallback: WordLookupResult = {
        word: clean,
        lemma: key,
        ipa: `/${key}/`,
        definitions: [{ pos: '词条', meaning: '当前处于离线状态，无法查询词典服务', isContextual: true }],
        hasAudio: false,
      }
      wordCache.value = { ...wordCache.value, [key]: fallback }
      return fallback
    } finally {
      const next = { ...wordLoadingMap.value }
      delete next[key]
      wordLoadingMap.value = next
    }
  }

  async function ensureSentenceWordsLoaded(sentenceEn: string, forceAll = false): Promise<void> {
    const tokens = extractSentenceWordTokens(sentenceEn)
    const pending = forceAll ? tokens : tokens.filter((t) => !wordCache.value[t.key])
    if (!pending.length) return
    const chunkSize = 4
    for (let i = 0; i < pending.length; i += chunkSize) {
      const batch = pending.slice(i, i + chunkSize)
      await Promise.all(batch.map((t) => ensureWordLookup(t.word, sentenceEn, forceAll)))
    }
  }

  async function ensureAllSpeechWordsLoaded(forceAll = false): Promise<void> {
    const sents = sentences.value
    if (!sents.length) return
    if (!forceAll && activeSpeechId.value && hydratedWordSpeechId.value !== activeSpeechId.value) {
      await hydrateSpeechWordCache(activeSpeechId.value, false)
    }
    const seen = new Set<string>()
    const entries: Array<{ key: string; word: string; contextSentence: string }> = []
    for (const s of sents) {
      for (const tok of extractSentenceWordTokens(s.en)) {
        if (!seen.has(tok.key)) {
          seen.add(tok.key)
          entries.push({ key: tok.key, word: tok.word, contextSentence: s.en })
        }
      }
    }
    if (forceAll) {
      const cleared = { ...wordCache.value }
      for (const e of entries) {
        delete cleared[e.key]
      }
      wordCache.value = cleared
    }
    const pending = forceAll ? entries : entries.filter((e) => !wordCache.value[e.key])
    if (!pending.length) return
    const chunkSize = 4
    for (let i = 0; i < pending.length; i += chunkSize) {
      const batch = pending.slice(i, i + chunkSize)
      await Promise.all(batch.map((e) => ensureWordLookup(e.word, e.contextSentence, forceAll)))
    }
  }

  async function generateAllSpeechTts(
    targetSpeechId?: string,
    mode: 'missing' | 'all' = 'missing',
    onProgress?: (done: number, total: number) => void,
  ): Promise<{ readyCount: number; skippedCount: number; fallbackCount: number; total: number }> {
    const doc = resolveDoc(targetSpeechId)
    if (!doc || !doc.sentences.length) {
      return { readyCount: 0, skippedCount: 0, fallbackCount: 0, total: 0 }
    }
    const targets = mode === 'missing' ? doc.sentences.filter((s) => !s.hasTtsAudio) : [...doc.sentences]
    const skippedCount = doc.sentences.length - targets.length
    if (!targets.length) {
      onProgress?.(doc.sentences.length, doc.sentences.length)
      return { readyCount: 0, skippedCount, fallbackCount: 0, total: 0 }
    }
    onProgress?.(0, targets.length)
    try {
      const res = await speaklabApi.generateSpeechTtsBatch(doc.id, mode)
      upsertDoc(res.doc)
      onProgress?.(targets.length, targets.length)
      return {
        readyCount: res.readyCount,
        skippedCount: res.skippedCount,
        fallbackCount: res.fallbackCount,
        total: targets.length,
      }
    } catch {
      return { readyCount: 0, skippedCount, fallbackCount: targets.length, total: targets.length }
    }
  }

  function updateWordAudioMeta(
    wordKey: string,
    hasAudio: boolean,
    sizeBytes?: number | null,
    durationSec?: number | null,
    audioUrl?: string,
  ) {
    const key = wordKey.toLowerCase()
    const existing = wordCache.value[key]
    if (!existing) return
    wordCache.value = {
      ...wordCache.value,
      [key]: {
        ...existing,
        hasAudio,
        audioSizeBytes: sizeBytes ?? existing.audioSizeBytes ?? null,
        audioDurationSec: durationSec ?? existing.audioDurationSec ?? null,
        audioUrl: audioUrl ?? existing.audioUrl,
      },
    }
  }

  const speechWordProgress = computed(() => {
    const sents = sentences.value
    if (!sents.length) return { ready: 0, total: 0, pct: 0, loading: false }
    const seen = new Set<string>()
    const tokens: Array<{ key: string; word: string }> = []
    for (const s of sents) {
      for (const tok of extractSentenceWordTokens(s.en)) {
        if (!seen.has(tok.key)) {
          seen.add(tok.key)
          tokens.push(tok)
        }
      }
    }
    const total = tokens.length
    const ready = tokens.filter((t) => Boolean(wordCache.value[t.key])).length
    const loading = tokens.some((t) => Boolean(wordLoadingMap.value[t.key]))
    const pct = total ? Math.round((ready / total) * 100) : 0
    return { ready, total, pct, loading }
  })

  function recordScore(index: number, report: SentenceScoreReport, audioUrl?: string) {
    const doc = activeSpeech.value
    const s = doc?.sentences[index]
    if (!doc || !s) return
    s.attempts += 1
    s.bestScore = s.bestScore === null ? report.total : Math.max(s.bestScore, report.total)
    s.lastReport = report
    if (!s.history) s.history = []
    s.history.unshift({
      id: `att-${report.timestamp}-${Math.random().toString(36).slice(2, 6)}`,
      report,
      audioUrl,
      isSavedAudio: false,
    })
    doc.updatedAt = Date.now()
  }

  function saveSentenceAudio(index: number, audioUrl: string) {
    const doc = activeSpeech.value
    const s = doc?.sentences[index]
    if (!doc || !s) return
    s.hasSavedAudio = true
    s.savedAudioUrl = audioUrl
    if (s.history?.length) {
      s.history[0] = {
        ...s.history[0],
        audioUrl,
        isSavedAudio: true,
      }
    }
    doc.updatedAt = Date.now()
  }

  return {
    speeches,
    activeSpeechId,
    activeSpeech,
    activeIndex,
    sentences,
    visibleSentences,
    currentSentence,
    stats,
    scriptHidden,
    immersiveMode,
    zhHidden,
    editMode,
    weakOnly,
    speed,
    slowActive,
    repeatCount,
    playMode,
    selectSpeech,
    setActiveIndex,
    resolveSteppedIndex,
    stepSentence,
    cycleRepeat,
    setRepeatCount,
    importSpeech,
    replaceSpeechSentences,
    deleteSpeech,
    reorderSpeeches,
    updateSentenceText,
    mergeWithNext,
    splitSentenceAt,
    toggleKeySentence,
    deleteSentence,
    markSentenceTtsReady,
    retranslateSentence,
    retranslateSpeech,
    wordCache,
    wordLoadingMap,
    speechWordProgress,
    ensureWordLookup,
    ensureSentenceWordsLoaded,
    ensureAllSpeechWordsLoaded,
    generateAllSpeechTts,
    updateWordAudioMeta,
    recordScore,
    saveSentenceAudio,
  }
}
