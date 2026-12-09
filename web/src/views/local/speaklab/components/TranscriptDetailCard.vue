<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { speaklabApi } from '../../../../api/modules/speaklab'
import type { SpeechSentence, WordLookupResult } from '../types'
import { tokenizeSentenceWords } from '../utils/speechUtils'

import { speakEnglishFast } from '../utils/speechUtils'

const props = defineProps<{
  open: boolean
  speechId: string
  speechTitle: string
  sentence: SpeechSentence | null
  activeIndex: number
  totalCount: number
  wordCache: Record<string, WordLookupResult>
  wordLoadingMap: Record<string, boolean>
  ensureWordLookupFn: (word: string, contextSentence: string, force?: boolean) => Promise<WordLookupResult | null>
  ensureSentenceWordsFn: (sentenceEn: string, forceAll?: boolean) => Promise<void>
  updateWordAudioMetaFn: (
    wordKey: string,
    hasAudio: boolean,
    sizeBytes?: number | null,
    durationSec?: number | null,
    audioUrl?: string,
  ) => void
  mergeNextFn: (index: number, speechId?: string) => Promise<void>
  splitSentenceFn: (index: number, charPos: number, speechId?: string) => Promise<void>
  toggleKeyFn: (index: number, speechId?: string) => Promise<void>
  updateSentenceFn: (index: number, en: string, zh: string, speechId?: string) => Promise<void>
  retranslateSentenceFn: (index: number, speechId?: string) => Promise<{ source: string; message: string }>
  markTtsReadyFn: (speechId: string, sentenceId: string, sizeBytes?: number | null, durationSec?: number | null) => void
}>()

defineEmits<{
  close: []
}>()

// ---- Feedback Banner ----
const banner = ref<{ tone: 'info' | 'warn' | 'ok'; message: string } | null>(null)

// ---- Sentence Split / Merge / Inline Translation Edit ----
const splittingMode = ref(false)
const editingZh = ref(false)
const editZhInput = ref('')
const retranslatingSent = ref(false)

// ---- Sentence Audio State ----
const sentenceAudioLoading = ref(false)
const sentenceAudioFallback = ref(false)
const playingTarget = ref<string | null>(null)
let audioPlayer: HTMLAudioElement | null = null

// ---- Per-word Audio State ----
const wordAudioLoadingMap = ref<Record<string, boolean>>({})
const wordAudioFallbackMap = ref<Record<string, boolean>>({})

interface WordEntry {
  key: string
  word: string
  detail: WordLookupResult | null
  infoLoading: boolean
  audioLoading: boolean
  audioFallback: boolean
}

const wordEntries = computed<WordEntry[]>(() => {
  const en = props.sentence?.en ?? ''
  if (!en) return []
  const seen = new Set<string>()
  const list: WordEntry[] = []
  for (const tok of tokenizeSentenceWords(en)) {
    if (!tok.clickable || !tok.clean) continue
    const key = tok.clean.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    list.push({
      key,
      word: tok.clean,
      detail: props.wordCache[key] ?? null,
      infoLoading: Boolean(props.wordLoadingMap[key]),
      audioLoading: Boolean(wordAudioLoadingMap.value[key]),
      audioFallback: Boolean(wordAudioFallbackMap.value[key]),
    })
  }
  return list
})

function stopPlayback() {
  if (audioPlayer) {
    audioPlayer.onended = null
    audioPlayer.onerror = null
    audioPlayer.pause()
    audioPlayer.removeAttribute('src')
    audioPlayer = null
  }
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
  playingTarget.value = null
}

function speakBrowser(text: string, target: string) {
  stopPlayback()
  playingTarget.value = target
  speakEnglishFast(text, {
    rate: 0.96,
    onEnd: () => {
      if (playingTarget.value === target) playingTarget.value = null
    },
  })
}

function playUrlOrBrowser(url: string, text: string, target: string, onFallback?: () => void) {
  if (playingTarget.value === target) {
    stopPlayback()
    return
  }
  stopPlayback()
  playingTarget.value = target
  const audio = new Audio(url)
  audioPlayer = audio
  audio.onended = () => {
    if (playingTarget.value === target) playingTarget.value = null
  }
  audio.onerror = () => {
    onFallback?.()
    speakBrowser(text, target)
  }
  audio.play().catch(() => {
    onFallback?.()
    speakBrowser(text, target)
  })
}

// ---- Split Boundary Picker ----
interface SplitWordToken {
  label: string
  splitCharPos: number | null
}

const splitTokens = computed<SplitWordToken[]>(() => {
  const en = props.sentence?.en ?? ''
  const hits: Array<{ word: string; start: number }> = []
  let offset = 0
  for (const tok of tokenizeSentenceWords(en)) {
    const start = offset
    offset += tok.raw.length
    if (!tok.raw.trim()) continue
    hits.push({ word: tok.raw, start })
  }
  return hits.map((h, i) => ({
    label: h.word,
    splitCharPos: hits[i + 1] ? hits[i + 1].start : null,
  }))
})

async function handleSplitAt(charPos: number | null) {
  if (charPos === null) return
  splittingMode.value = false
  await props.splitSentenceFn(props.activeIndex, charPos, props.speechId)
  banner.value = {
    tone: 'info',
    message: '已完成拆分：若片段已有历史缓存则已自动恢复，全新片段请重新生成翻译与音频',
  }
}

async function handleMergeNext() {
  if (props.activeIndex >= props.totalCount - 1) return
  splittingMode.value = false
  await props.mergeNextFn(props.activeIndex, props.speechId)
  banner.value = {
    tone: 'info',
    message: '已合并下一句（原有分句数据已归档保留，新合并句请按需生成音频与翻译）',
  }
}

async function handleToggleKeySentence() {
  if (!props.sentence) return
  const nextState = !props.sentence.isKey
  await props.toggleKeyFn(props.activeIndex, props.speechId)
  banner.value = {
    tone: 'ok',
    message: nextState ? '已设为重点句，可在「重点难句」筛选中集中强化练习' : '已取消重点句标记',
  }
}

// ---- Translation Actions ----
function openManualZhEdit() {
  editingZh.value = true
  editZhInput.value = props.sentence?.zh ?? ''
}

async function saveManualZhEdit() {
  if (!props.sentence) return
  await props.updateSentenceFn(props.activeIndex, props.sentence.en, editZhInput.value.trim(), props.speechId)
  editingZh.value = false
  banner.value = { tone: 'ok', message: '已保存本句中文译文' }
}

async function handleRetranslateSentence() {
  if (retranslatingSent.value) return
  retranslatingSent.value = true
  try {
    const res = await props.retranslateSentenceFn(props.activeIndex, props.speechId)
    banner.value = {
      tone: res.source === 'llm' ? 'ok' : 'warn',
      message: res.message,
    }
  } finally {
    retranslatingSent.value = false
  }
}

// ---- Sentence Audio Inspection & Regeneration ----
async function regenerateSentenceAudio() {
  if (!props.sentence || sentenceAudioLoading.value) return
  sentenceAudioLoading.value = true
  sentenceAudioFallback.value = false
  try {
    const res = await speaklabApi.generateSentenceTts(props.speechId, props.sentence.id, true)
    props.markTtsReadyFn(props.speechId, props.sentence.id, res.sizeBytes, res.durationSec)
    banner.value = { tone: 'ok', message: '已重新生成本句标准发音音频' }
  } catch {
    sentenceAudioFallback.value = true
    banner.value = { tone: 'warn', message: '本地 TTS 服务未启动或不可用，试听将使用浏览器语音兜底' }
  } finally {
    sentenceAudioLoading.value = false
  }
}

function previewSentenceAudio() {
  if (!props.sentence) return
  if (sentenceAudioFallback.value) {
    speakBrowser(props.sentence.en, 'sentence')
    return
  }
  playUrlOrBrowser(
    speaklabApi.sentenceTtsUrl(props.speechId, props.sentence.id, true),
    props.sentence.en,
    'sentence',
    () => {
      sentenceAudioFallback.value = true
    },
  )
}

// ---- Word Info & Audio Regeneration (All Words Directly Listed) ----
async function regenerateSingleWordInfo(entry: WordEntry) {
  if (!props.sentence || entry.infoLoading) return
  await props.ensureWordLookupFn(entry.word, props.sentence.en, true)
  banner.value = { tone: 'ok', message: `已重新生成单词「${entry.word}」的基础信息` }
}

async function regenerateSingleWordAudio(entry: WordEntry, force = true): Promise<'ready' | 'fallback'> {
  if (!props.sentence) return 'fallback'
  const wordKey = entry.key
  wordAudioLoadingMap.value = { ...wordAudioLoadingMap.value, [wordKey]: true }
  wordAudioFallbackMap.value = { ...wordAudioFallbackMap.value, [wordKey]: false }
  try {
    const res = await speaklabApi.generateWordAudio(wordKey, force)
    props.updateWordAudioMetaFn(wordKey, true, res.sizeBytes, res.durationSec, res.audioUrl)
    return 'ready'
  } catch {
    wordAudioFallbackMap.value = { ...wordAudioFallbackMap.value, [wordKey]: true }
    return 'fallback'
  } finally {
    wordAudioLoadingMap.value = { ...wordAudioLoadingMap.value, [wordKey]: false }
  }
}

async function handleRegenerateSingleWordAudio(entry: WordEntry) {
  if (entry.audioLoading) return
  const res = await regenerateSingleWordAudio(entry, true)
  banner.value =
    res === 'ready'
      ? { tone: 'ok', message: `已重新生成单词「${entry.word}」的音频文件` }
      : { tone: 'warn', message: `本地 TTS 服务未就绪，单词「${entry.word}」将使用浏览器朗读` }
}

async function previewWordAudio(entry: WordEntry) {
  const key = `word-${entry.key}`
  if (playingTarget.value === key) {
    stopPlayback()
    return
  }
  if (entry.detail?.hasAudio) {
    playUrlOrBrowser(speaklabApi.wordAudioUrl(entry.key, true), entry.word, key)
    return
  }
  const res = await regenerateSingleWordAudio(entry, false)
  if (res === 'ready') {
    playUrlOrBrowser(speaklabApi.wordAudioUrl(entry.key, true), entry.word, key)
    return
  }
  speakBrowser(entry.word, key)
}

// Auto-reset edit modes & auto-load all words when active sentence changes
watch(
  () => [props.open, props.sentence?.id, props.sentence?.en] as const,
  ([isOpen, , en]) => {
    splittingMode.value = false
    editingZh.value = false
    sentenceAudioFallback.value = false
    stopPlayback()
    if (isOpen && en) {
      props.ensureSentenceWordsFn(en, false)
    }
  },
  { immediate: true },
)

function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  return `${(bytes / 1024).toFixed(1)} KB`
}

function formatDuration(sec?: number | null): string {
  if (!sec || sec <= 0) return '—'
  return `${sec.toFixed(2)} s`
}

onBeforeUnmount(() => {
  stopPlayback()
})
</script>

<template>
  <Transition name="sl-td-float">
    <aside
      v-if="open && sentence"
      class="sl-td-card"
      role="region"
      aria-label="全文句词信息与微调卡片"
      @click.stop
      @wheel.stop
    >
    <!-- Header -->
    <header class="sl-td-head">
      <div class="sl-td-head-left">
        <span class="sl-td-dot" aria-hidden="true" />
        <div class="sl-td-titles">
          <h3 class="sl-td-title">第 {{ activeIndex + 1 }} / {{ totalCount }} 句 · 全文句词详情</h3>
          <p class="sl-td-sub" :title="speechTitle">{{ speechTitle }}</p>
        </div>
      </div>

      <div class="sl-td-head-actions">
        <button
          type="button"
          class="sl-td-key-btn"
          :class="{ active: Boolean(sentence.isKey) }"
          :aria-pressed="Boolean(sentence.isKey)"
          @click="handleToggleKeySentence"
        >
          <svg viewBox="0 0 24 24" :fill="sentence.isKey ? 'currentColor' : 'none'" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
          </svg>
          <span>{{ sentence.isKey ? '已设重点句' : '设为重点句' }}</span>
        </button>
        <button
          type="button"
          class="sl-td-close"
          title="关闭详情面板"
          aria-label="关闭详情面板"
          @click="$emit('close')"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
            <path d="M18 6 6 18M6 6l12 12" />
          </svg>
        </button>
      </div>
    </header>

    <!-- Status Notice -->
    <div v-if="banner" class="sl-td-banner" :class="banner.tone" role="status">
      <span>{{ banner.message }}</span>
      <button type="button" class="sl-td-banner-x" aria-label="关闭提示" @click="banner = null">×</button>
    </div>

    <!-- Main Body -->
    <div class="sl-td-body">
      <!-- Section 1: Sentence Text + Split / Merge -->
      <section class="sl-td-block sl-td-fixed-block" aria-label="句子结构微调">
        <div class="sl-td-block-head">
          <span class="sl-td-block-label">句子原文与分句微调</span>
          <div class="sl-td-btn-group">
            <button
              type="button"
              class="sl-td-btn"
              :class="{ active: splittingMode }"
              @click="splittingMode = !splittingMode"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="6" cy="6" r="3" />
                <circle cx="6" cy="18" r="3" />
                <line x1="20" y1="4" x2="8.12" y2="15.88" />
                <line x1="14.47" y1="14.48" x2="20" y2="20" />
                <line x1="8.12" y1="8.12" x2="12" y2="12" />
              </svg>
              <span>{{ splittingMode ? '取消拆分' : '拆分句子' }}</span>
            </button>
            <button
              type="button"
              class="sl-td-btn"
              :disabled="activeIndex >= totalCount - 1"
              @click="handleMergeNext"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="m8 6 4 4 4-4M8 18l4-4 4 4M4 12h16" />
              </svg>
              <span>合并下句</span>
            </button>
          </div>
        </div>

        <div v-if="splittingMode" class="sl-td-split-box">
          <p class="sl-td-split-hint">点击单词之间的切分标记，在此处将句子拆分为两句：</p>
          <div class="sl-td-split-tokens">
            <template v-for="(tok, tIdx) in splitTokens" :key="tIdx">
              <span class="sl-td-split-word">{{ tok.label }}</span>
              <button
                v-if="tok.splitCharPos !== null"
                type="button"
                class="sl-td-cut-btn"
                title="在此位置拆分为两句"
                @click="handleSplitAt(tok.splitCharPos)"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <circle cx="6" cy="6" r="2.5" />
                  <circle cx="6" cy="18" r="2.5" />
                  <line x1="19" y1="5" x2="8" y2="16" />
                  <line x1="8" y1="8" x2="19" y2="19" />
                </svg>
              </button>
            </template>
          </div>
        </div>
        <p v-else class="sl-td-en">{{ sentence.en }}</p>
      </section>

      <!-- Section 2: Sentence Translation & Sentence Audio Data -->
      <section class="sl-td-block sl-td-fixed-block" aria-label="句子信息与音频">
        <div class="sl-td-block-head">
          <span class="sl-td-block-label">句子信息（翻译与音频数据）</span>
          <div class="sl-td-btn-group">
            <button
              type="button"
              class="sl-td-btn green"
              :disabled="retranslatingSent"
              @click="handleRetranslateSentence"
            >
              <span>{{ retranslatingSent ? '翻译中...' : '重新翻译本句' }}</span>
            </button>
            <button
              type="button"
              class="sl-td-btn"
              @click="editingZh ? (editingZh = false) : openManualZhEdit()"
            >
              <span>{{ editingZh ? '取消编辑' : '编辑译文' }}</span>
            </button>
          </div>
        </div>

        <div v-if="editingZh" class="sl-td-zh-edit">
          <textarea v-model="editZhInput" rows="2" class="sl-td-zh-textarea" placeholder="请输入中文翻译..." />
          <div class="sl-td-zh-actions">
            <button type="button" class="sl-td-btn green" @click="saveManualZhEdit">保存译文</button>
          </div>
        </div>
        <p v-else class="sl-td-zh" :class="{ muted: !sentence.zh }">
          {{ sentence.zh || '暂无中文译文，可点击右上角「重新翻译本句」或「编辑译文」补充' }}
        </p>

        <!-- Sentence Audio Data Strip -->
        <div class="sl-td-audio-bar">
          <div class="sl-td-audio-meta">
            <span
              class="sl-td-status-pill"
              :class="sentenceAudioLoading ? 'loading' : sentenceAudioFallback ? 'fallback' : sentence.hasTtsAudio ? 'ready' : 'idle'"
            >
              {{
                sentenceAudioLoading
                  ? '音频生成中'
                  : sentenceAudioFallback
                    ? '浏览器语音兜底'
                    : sentence.hasTtsAudio
                      ? '句子音频已缓存 (WAV)'
                      : '句子音频待生成'
              }}
            </span>
            <span class="sl-td-data-chip">体积 {{ formatBytes(sentence.ttsSizeBytes) }}</span>
            <span class="sl-td-data-chip">时长 {{ formatDuration(sentence.ttsDurationSec) }}</span>
          </div>
        </div>
      </section>

      <!-- Section 3: ALL Words Info & Audio Directly Listed with Built-in Scrollbar -->
      <section class="sl-td-block sl-td-words-block" aria-label="本句全部单词信息与音频">
        <div class="sl-td-block-head">
          <div class="sl-td-words-title-row">
            <span class="sl-td-block-label">本句单词信息（全部展示）</span>
            <span class="sl-td-word-count">共 {{ wordEntries.length }} 词</span>
          </div>
        </div>

        <div class="sl-td-words-scroll" role="list" aria-label="句子单词列表">
          <article v-for="entry in wordEntries" :key="entry.key" role="listitem" class="sl-td-word-card">
            <div class="sl-td-word-top">
              <div class="sl-td-word-identity">
                <span class="sl-td-word-main">{{ entry.detail?.word || entry.word }}</span>
                <span
                  v-if="entry.detail?.lemma && entry.detail.lemma !== entry.key"
                  class="sl-td-word-lemma"
                >
                  词元 {{ entry.detail.lemma }}
                </span>
                <span v-if="entry.detail?.ipa" class="sl-td-word-ipa">{{ entry.detail.ipa }}</span>
              </div>

              <div class="sl-td-btn-group">
                <button
                  type="button"
                  class="sl-td-btn"
                  :disabled="entry.infoLoading"
                  @click="regenerateSingleWordInfo(entry)"
                >
                  <span>{{ entry.infoLoading ? '生成中...' : '重生成信息' }}</span>
                </button>
                <button
                  type="button"
                  class="sl-td-btn"
                  :disabled="entry.audioLoading"
                  @click="handleRegenerateSingleWordAudio(entry)"
                >
                  <span>{{ entry.audioLoading ? '音频中...' : entry.detail?.hasAudio ? '重生成音频' : '生成音频' }}</span>
                </button>
                <button
                  type="button"
                  class="sl-td-btn green"
                  :class="{ active: playingTarget === `word-${entry.key}` }"
                  @click="previewWordAudio(entry)"
                >
                  <span>{{ playingTarget === `word-${entry.key}` ? '停止' : '播放' }}</span>
                </button>
              </div>
            </div>

            <div v-if="entry.infoLoading && !entry.detail" class="sl-td-word-loading">
              正在查询单词音标与语境释义...
            </div>
            <div v-else-if="entry.detail?.definitions?.length" class="sl-td-word-defs">
              <div v-for="(def, dIdx) in entry.detail.definitions" :key="dIdx" class="sl-td-word-def">
                <span v-if="def.isContextual" class="sl-td-pos" style="background:#e4f2e7;color:var(--green)">语境</span>
                <span class="sl-td-pos">{{ def.pos }}</span>
                <span class="sl-td-meaning">{{ def.meaning }}</span>
              </div>
            </div>

            <div class="sl-td-word-audio-row">
              <span
                class="sl-td-status-pill"
                :class="entry.audioLoading ? 'loading' : entry.audioFallback ? 'fallback' : entry.detail?.hasAudio ? 'ready' : 'idle'"
              >
                {{
                  entry.audioLoading
                    ? '音频生成中'
                    : entry.audioFallback
                      ? '浏览器朗读兜底'
                      : entry.detail?.hasAudio
                        ? '词音频已缓存 (WAV)'
                        : '词音频待生成'
                }}
              </span>
              <span class="sl-td-data-chip">体积 {{ formatBytes(entry.detail?.audioSizeBytes) }}</span>
              <span class="sl-td-data-chip">时长 {{ formatDuration(entry.detail?.audioDurationSec) }}</span>
            </div>
          </article>
        </div>
      </section>
    </div>
    </aside>
  </Transition>
</template>

<style scoped>
.sl-td-card {
  position: absolute;
  left: calc(var(--sl-edge-x, 24px) + var(--sl-left-card-w, clamp(270px, 22%, 380px)) + 16px);
  top: 8px;
  bottom: 18px;
  width: min(640px, calc(100% - var(--sl-left-card-w, clamp(270px, 22%, 380px)) - var(--sl-edge-x, 24px) * 2 - 16px));
  z-index: 17;
  display: flex;
  flex-direction: column;
  border-radius: 22px;
  background: rgba(255, 254, 250, 0.96);
  backdrop-filter: blur(18px);
  border: 1px solid #cedbcb;
  box-shadow:
    0 24px 54px -14px rgba(24, 60, 52, 0.19),
    0 8px 20px -4px rgba(24, 60, 52, 0.08);
  overflow: hidden;
}
:global(.sl-stage.is-narrow) .sl-td-card {
  left: var(--sl-edge-x, 16px);
  right: var(--sl-edge-x, 16px);
  width: auto;
}

/* Header */
.sl-td-head {
  padding: 13px 16px;
  border-bottom: 1px solid var(--line);
  background: linear-gradient(180deg, rgba(244, 248, 241, 0.92) 0%, rgba(255, 254, 250, 0.72) 100%);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-shrink: 0;
}
.sl-td-head-left {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}
.sl-td-dot {
  width: 8.5px;
  height: 8.5px;
  border-radius: 50%;
  background: var(--green);
  box-shadow: 0 0 0 3.5px rgba(35, 91, 75, 0.14);
  flex-shrink: 0;
}
.sl-td-titles {
  min-width: 0;
}
.sl-td-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--ink);
  line-height: 1.25;
}
.sl-td-sub {
  margin: 2px 0 0;
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 300px;
}
.sl-td-head-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-shrink: 0;
}
.sl-td-key-btn {
  height: 30px;
  padding: 0 11px;
  border-radius: 9px;
  border: 1px solid #c9d7c5;
  background: #fff;
  color: #465b50;
  font-size: 11.5px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}
.sl-td-key-btn svg {
  width: 13px;
  height: 13px;
}
.sl-td-key-btn:hover {
  background: #f3f7ef;
  border-color: #9cb899;
  color: var(--ink);
}
.sl-td-key-btn.active {
  background: linear-gradient(135deg, #b8731e 0%, var(--amber) 100%);
  border-color: #965c14;
  color: #fff;
  box-shadow: 0 4px 12px -4px rgba(170, 107, 32, 0.42);
}
.sl-td-close {
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--muted);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.sl-td-close:hover {
  background: rgba(35, 91, 75, 0.08);
  color: var(--ink);
}
.sl-td-close svg {
  width: 15px;
  height: 15px;
}

/* Banner */
.sl-td-banner {
  padding: 7px 14px;
  font-size: 11.5px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}
.sl-td-banner.ok {
  background: #e4f2e8;
  color: #1c5b43;
}
.sl-td-banner.warn {
  background: #fdf4e4;
  color: #8f5813;
}
.sl-td-banner.info {
  background: #eef4ec;
  color: #275847;
}
.sl-td-banner-x {
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 15px;
  line-height: 1;
  cursor: pointer;
}

/* Body */
.sl-td-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 13px 15px 15px;
  display: flex;
  flex-direction: column;
  gap: 11px;
}
.sl-td-body::-webkit-scrollbar {
  width: 5px;
}
.sl-td-body::-webkit-scrollbar-thumb {
  background: rgba(35, 91, 75, 0.18);
  border-radius: 999px;
}

.sl-td-block {
  border: 1px solid #dce6d7;
  border-radius: 15px;
  background: rgba(255, 255, 255, 0.85);
  padding: 11px 13px;
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.sl-td-fixed-block {
  flex-shrink: 0;
}
.sl-td-words-block {
  flex: 1;
  min-height: 220px;
  overflow: hidden;
}
.sl-td-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.sl-td-words-title-row {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}
.sl-td-block-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--ink);
}
.sl-td-word-count {
  font-size: 11px;
  color: var(--green);
  background: rgba(35, 91, 75, 0.08);
  border-radius: 999px;
  padding: 1px 7px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.sl-td-btn-group {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}
.sl-td-btn {
  height: 25px;
  padding: 0 8.5px;
  border-radius: 8px;
  border: 1px solid #d2ddd0;
  background: #fff;
  color: #495d52;
  font-size: 11px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.sl-td-btn svg {
  width: 12px;
  height: 12px;
}
.sl-td-btn:hover:not(:disabled) {
  background: #edf4ea;
  border-color: #9cb99b;
  color: var(--ink);
}
.sl-td-btn.green {
  color: var(--green);
  border-color: #b7cfb6;
  background: #f2f7ef;
}
.sl-td-btn.green:hover:not(:disabled) {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-td-btn.active {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.sl-td-btn:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}

.sl-td-en {
  margin: 0;
  font-family: Georgia, 'Times New Roman', serif;
  font-size: 16px;
  line-height: 1.5;
  color: var(--ink);
}

.sl-td-split-box {
  background: #f6faf3;
  border: 1px dashed #aec5aa;
  border-radius: 12px;
  padding: 9px 11px;
}
.sl-td-split-hint {
  margin: 0 0 7px;
  font-size: 11.5px;
  color: var(--green);
  font-weight: 500;
}
.sl-td-split-tokens {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  line-height: 1.8;
}
.sl-td-split-word {
  font-family: Georgia, 'Times New Roman', serif;
  font-size: 14.5px;
  color: var(--ink);
}
.sl-td-cut-btn {
  width: 22px;
  height: 20px;
  border: 1px dashed #a9c2a6;
  border-radius: 6px;
  background: #fff;
  color: var(--green);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.sl-td-cut-btn:hover {
  background: var(--green);
  border-style: solid;
  border-color: var(--green);
  color: #fff;
}
.sl-td-cut-btn svg {
  width: 11px;
  height: 11px;
}

.sl-td-zh {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
  color: #2f4238;
}
.sl-td-zh.muted {
  color: var(--muted);
  font-size: 12px;
}
.sl-td-zh-edit {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sl-td-zh-textarea {
  width: 100%;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid #c6d6c2;
  font-size: 13px;
  font-family: inherit;
  color: var(--ink);
  outline: none;
}
.sl-td-zh-textarea:focus {
  border-color: var(--green);
}
.sl-td-zh-actions {
  display: flex;
  justify-content: flex-end;
}

.sl-td-audio-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 8px;
  border-top: 1px dashed var(--line);
}
.sl-td-audio-meta,
.sl-td-word-audio-row {
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
}
.sl-td-word-audio-row {
  padding-top: 6px;
  border-top: 1px dashed rgba(35, 91, 75, 0.12);
}
.sl-td-status-pill {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 999px;
}
.sl-td-status-pill.idle {
  background: #eef2ec;
  color: #6a7d71;
}
.sl-td-status-pill.loading {
  background: #fbf0dd;
  color: #945d14;
}
.sl-td-status-pill.ready {
  background: #dff0e5;
  color: #1f634a;
}
.sl-td-status-pill.fallback {
  background: #fdf2de;
  color: #8f5813;
}
.sl-td-data-chip {
  font-size: 10.5px;
  color: var(--muted);
  background: rgba(35, 91, 75, 0.06);
  border-radius: 999px;
  padding: 1px 7px;
  font-variant-numeric: tabular-nums;
}

/* Built-in Scrollbar List of All Words */
.sl-td-words-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-right: 6px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-td-words-scroll::-webkit-scrollbar {
  width: 5px;
}
.sl-td-words-scroll::-webkit-scrollbar-thumb {
  background: rgba(35, 91, 75, 0.24);
  border-radius: 999px;
}
.sl-td-words-scroll::-webkit-scrollbar-track {
  background: rgba(35, 91, 75, 0.05);
  border-radius: 999px;
}

.sl-td-word-card {
  border: 1px solid #d9e4d4;
  border-radius: 12px;
  background: #f8fbf6;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.sl-td-word-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.sl-td-word-identity {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 7px;
}
.sl-td-word-main {
  font-size: 15px;
  font-weight: 700;
  color: var(--ink);
}
.sl-td-word-lemma {
  font-size: 11px;
  color: var(--muted);
  background: rgba(35, 91, 75, 0.08);
  padding: 1px 6px;
  border-radius: 999px;
}
.sl-td-word-ipa {
  font-size: 12px;
  color: var(--green);
  font-family: 'Lucida Sans Unicode', 'Segoe UI', sans-serif;
}
.sl-td-word-loading {
  font-size: 12px;
  color: var(--muted);
}
.sl-td-word-defs {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.sl-td-word-def {
  font-size: 12px;
  line-height: 1.42;
  color: #2f4238;
}
.sl-td-pos {
  font-weight: 700;
  color: var(--green);
  margin-right: 5px;
}
.sl-td-float-enter-active {
  transition:
    opacity 230ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 250ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-td-float-leave-active {
  transition:
    opacity 150ms ease,
    transform 160ms ease;
}
.sl-td-float-enter-from,
.sl-td-float-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.975);
}
@media (prefers-reduced-motion: reduce) {
  .sl-td-float-enter-active,
  .sl-td-float-leave-active {
    transition: opacity 140ms ease;
  }
  .sl-td-float-enter-from,
  .sl-td-float-leave-to {
    transform: none;
  }
}
</style>
