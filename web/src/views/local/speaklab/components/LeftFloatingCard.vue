<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { OrbitGeometry, SpeechDocument, SpeechSentence } from '../types'

const props = defineProps<{
  mode: 'empty' | 'catalog' | 'transcript'
  geometry: OrbitGeometry
  speeches: SpeechDocument[]
  activeSpeechId: string
  sentences: SpeechSentence[]
  activeIndex: number
  wordProgress: { ready: number; total: number; pct: number; loading: boolean }
  composerOpen: boolean
  zhHidden: boolean
  weakOnly: boolean
  weakCount: number
  retranslateSpeechFn: (
    speechId?: string,
    mode?: 'missing' | 'all',
  ) => Promise<{ source: string; message: string; translatedCount: number }>
  generateAllTtsFn: (
    speechId?: string,
    mode?: 'missing' | 'all',
    onProgress?: (done: number, total: number) => void,
  ) => Promise<{ readyCount: number; skippedCount: number; fallbackCount: number; total: number }>
  ensureAllWordsFn: (forceAll?: boolean) => Promise<void>
}>()

const emit = defineEmits<{
  switchMode: [mode: 'catalog' | 'transcript']
  toggleTranslation: []
  toggleWeakMode: []
  selectSpeech: [speechId: string]
  editSpeech: [speechId: string]
  deleteSpeech: [speechId: string]
  reorderSpeeches: [orderedIds: string[]]
  selectTranscriptSentence: [index: number]
  mergeTranscriptNext: [index: number]
  openComposer: []
  closeCatalog: []
}>()

const footNotice = ref<{ tone: 'ok' | 'warn'; message: string } | null>(null)
let noticeTimer: number | null = null

function showFootNotice(tone: 'ok' | 'warn', message: string) {
  footNotice.value = { tone, message }
  if (noticeTimer !== null) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    footNotice.value = null
    noticeTimer = null
  }, 4400)
}

// ---- Transcript Drag-to-Merge (Adjacent Previous or Next Sentence) ----
const dragTranscriptIdx = ref<number | null>(null)
const mergeHoverIdx = ref<number | null>(null)

function onTransDragStart(ev: DragEvent, idx: number) {
  if (props.sentences.length <= 1) {
    ev.preventDefault()
    return
  }
  dragTranscriptIdx.value = idx
  mergeHoverIdx.value = null
  if (ev.dataTransfer) {
    ev.dataTransfer.effectAllowed = 'move'
    ev.dataTransfer.setData('text/plain', String(idx))
  }
}

function isAdjacentMergeTarget(srcIdx: number | null, targetIdx: number): boolean {
  if (srcIdx === null) return false
  return targetIdx === srcIdx + 1 || targetIdx === srcIdx - 1
}

function mergeCueLabel(targetIdx: number): string {
  const srcIdx = dragTranscriptIdx.value
  if (srcIdx === null) return '松开合并'
  return targetIdx < srcIdx ? '松开并入上一句' : '松开合并下一句'
}

function onTransDragOver(ev: DragEvent, targetIdx: number) {
  const srcIdx = dragTranscriptIdx.value
  if (!isAdjacentMergeTarget(srcIdx, targetIdx)) {
    if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'none'
    mergeHoverIdx.value = null
    return
  }
  ev.preventDefault()
  if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move'
  mergeHoverIdx.value = targetIdx
}

function onTransDragLeave(targetIdx: number) {
  if (mergeHoverIdx.value === targetIdx) {
    mergeHoverIdx.value = null
  }
}

function onTransDrop(ev: DragEvent, targetIdx: number) {
  const srcIdx = dragTranscriptIdx.value
  dragTranscriptIdx.value = null
  mergeHoverIdx.value = null
  if (!isAdjacentMergeTarget(srcIdx, targetIdx) || srcIdx === null) return
  ev.preventDefault()
  const mergeStartIdx = Math.min(srcIdx, targetIdx)
  emit('mergeTranscriptNext', mergeStartIdx)
  showFootNotice(
    'ok',
    `已合并第 ${mergeStartIdx + 1}、${mergeStartIdx + 2} 句（原句信息已归档保留，新句请生成音频与翻译）`,
  )
}

function onTransDragEnd() {
  dragTranscriptIdx.value = null
  mergeHoverIdx.value = null
}

const transcriptListRef = ref<HTMLElement | null>(null)
const transcriptRowRefs = new Map<number, HTMLElement>()

function setTranscriptRowRef(index: number, el: unknown) {
  if (el instanceof HTMLElement) {
    transcriptRowRefs.set(index, el)
  } else {
    transcriptRowRefs.delete(index)
  }
}

watch(
  () => [props.mode, props.activeIndex] as const,
  async ([mode, idx]) => {
    if (mode !== 'transcript') return
    await nextTick()
    const row = transcriptRowRefs.get(idx)
    if (row && transcriptListRef.value) {
      row.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    }
  },
)

// ---- Inline Two-Step Delete Confirm ----
const confirmDeleteId = ref<string | null>(null)
let confirmTimer: number | null = null

function clearConfirmTimer() {
  if (confirmTimer !== null) {
    window.clearTimeout(confirmTimer)
    confirmTimer = null
  }
}

function requestDelete(speechId: string) {
  if (confirmDeleteId.value === speechId) {
    clearConfirmTimer()
    confirmDeleteId.value = null
    emit('deleteSpeech', speechId)
    return
  }
  clearConfirmTimer()
  confirmDeleteId.value = speechId
  confirmTimer = window.setTimeout(() => {
    confirmDeleteId.value = null
    confirmTimer = null
  }, 3600)
}

function cancelDelete() {
  clearConfirmTimer()
  confirmDeleteId.value = null
}

// ---- Drag & Drop Sorting ----
const draggingId = ref<string | null>(null)
const dropTargetId = ref<string | null>(null)
const dropPos = ref<'before' | 'after'>('before')

function onDragStart(ev: DragEvent, speechId: string) {
  draggingId.value = speechId
  confirmDeleteId.value = null
  if (ev.dataTransfer) {
    ev.dataTransfer.effectAllowed = 'move'
    ev.dataTransfer.setData('text/plain', speechId)
  }
}

function onDragOver(ev: DragEvent, targetId: string) {
  if (!draggingId.value || draggingId.value === targetId) return
  ev.preventDefault()
  if (ev.dataTransfer) {
    ev.dataTransfer.dropEffect = 'move'
  }
  const el = ev.currentTarget as HTMLElement | null
  if (el) {
    const rect = el.getBoundingClientRect()
    dropPos.value = ev.clientY < rect.top + rect.height / 2 ? 'before' : 'after'
  }
  dropTargetId.value = targetId
}

function onDragLeave(targetId: string) {
  if (dropTargetId.value === targetId) {
    dropTargetId.value = null
  }
}

function onDrop(ev: DragEvent, targetId: string) {
  ev.preventDefault()
  const sourceId = draggingId.value || ev.dataTransfer?.getData('text/plain') || null
  const pos = dropPos.value
  draggingId.value = null
  dropTargetId.value = null
  if (!sourceId || sourceId === targetId) return

  const ids = props.speeches.map((s) => s.id)
  const fromIdx = ids.indexOf(sourceId)
  if (fromIdx < 0) return
  ids.splice(fromIdx, 1)

  let toIdx = ids.indexOf(targetId)
  if (toIdx < 0) return
  if (pos === 'after') toIdx += 1
  ids.splice(toIdx, 0, sourceId)
  emit('reorderSpeeches', ids)
}

function onDragEnd() {
  draggingId.value = null
  dropTargetId.value = null
}

// ---- Metadata Formatters ----
function formatDate(ts: number): string {
  if (!ts) return '未知时间'
  const d = new Date(ts)
  const yyyy = d.getFullYear()
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  const hh = String(d.getHours()).padStart(2, '0')
  const min = String(d.getMinutes()).padStart(2, '0')
  return `${yyyy}-${mm}-${dd} ${hh}:${min}`
}

function docStats(doc: SpeechDocument) {
  const sents = doc.sentences || []
  const total = sents.length
  const practiced = sents.filter((s) => s.hasSavedAudio && s.attempts > 0)
  const scored = practiced.filter((s) => s.bestScore !== null)
  const avg = scored.length
    ? Math.round(scored.reduce((sum, s) => sum + (s.bestScore ?? 0), 0) / scored.length)
    : null
  const wordCount = sents.reduce((sum, s) => sum + (s.en ? s.en.trim().split(/\s+/).filter(Boolean).length : 0), 0)
  return { total, practiced: practiced.length, avg, wordCount }
}

const totalDocs = computed(() => props.speeches.length)

const cardStyle = computed(() => {
  const topPx = 8
  const gapAboveControls = 12
  const height = Math.max(200, Math.round(props.geometry.lowerTop - gapAboveControls - topPx))
  return {
    top: `${topPx}px`,
    bottom: 'auto',
    height: `${height}px`,
  }
})

onBeforeUnmount(() => {
  clearConfirmTimer()
  if (noticeTimer !== null) {
    window.clearTimeout(noticeTimer)
    noticeTimer = null
  }
})
</script>

<template>
  <Transition name="sl-left-slide">
    <aside
      v-if="mode !== 'empty'"
      class="sl-left-card"
      :class="{ 'is-catalog': mode === 'catalog', 'is-transcript': mode === 'transcript' }"
      :style="cardStyle"
      role="region"
      :aria-label="mode === 'catalog' ? '文件管理目录' : '文章全文句子列表'"
      @click.stop
      @wheel.stop
    >
    <template v-if="mode === 'catalog'">
      <!-- Catalog Header -->
      <header class="sl-cat-head">
        <div class="sl-cat-title-row">
          <div class="sl-mode-switch" role="tablist" aria-label="左侧面板切换">
            <button
              type="button"
              role="tab"
              class="sl-mode-tab active"
              aria-selected="true"
              @click="$emit('switchMode', 'catalog')"
            >
              文件管理
            </button>
            <button
              type="button"
              role="tab"
              class="sl-mode-tab"
              aria-selected="false"
              @click="$emit('switchMode', 'transcript')"
            >
              文章全文
            </button>
          </div>
          <span class="sl-cat-count">{{ totalDocs }} 篇</span>
        </div>
        <p class="sl-cat-hint">点击切换当前文稿 · 拖拽左侧手柄排序</p>
      </header>

      <!-- Scrollable Document Catalog -->
      <div class="sl-cat-list" role="list" aria-label="口语文章列表">
        <div v-if="!speeches.length" class="sl-cat-empty">
          <div class="sl-cat-empty-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
              <path d="M14 2v6h6M12 18v-6M9 15h6" />
            </svg>
          </div>
          <p class="sl-cat-empty-text">暂无口语文章</p>
          <p class="sl-cat-empty-sub">点击底部「增加文章」上传并生成跟读材料</p>
        </div>

        <article
          v-for="doc in speeches"
          :key="doc.id"
          role="listitem"
          draggable="true"
          class="sl-cat-card"
          :class="{
            active: doc.id === activeSpeechId,
            dragging: draggingId === doc.id,
            'drop-before': dropTargetId === doc.id && dropPos === 'before',
            'drop-after': dropTargetId === doc.id && dropPos === 'after',
          }"
          @click="$emit('selectSpeech', doc.id)"
          @dragstart="onDragStart($event, doc.id)"
          @dragover="onDragOver($event, doc.id)"
          @dragleave="onDragLeave(doc.id)"
          @drop="onDrop($event, doc.id)"
          @dragend="onDragEnd"
        >
          <span v-if="doc.id === activeSpeechId" class="sl-cat-active-stripe" aria-hidden="true" />

          <!-- Row 1: Drag Grip + Active Badge / Created Time + Inline Delete -->
          <div class="sl-cat-card-top">
            <div class="sl-cat-top-left">
              <span class="sl-cat-grip" title="按住拖动排序" aria-label="拖动排序手柄">
                <svg viewBox="0 0 16 20" fill="currentColor" aria-hidden="true">
                  <circle cx="5" cy="4" r="1.4" />
                  <circle cx="11" cy="4" r="1.4" />
                  <circle cx="5" cy="10" r="1.4" />
                  <circle cx="11" cy="10" r="1.4" />
                  <circle cx="5" cy="16" r="1.4" />
                  <circle cx="11" cy="16" r="1.4" />
                </svg>
              </span>
              <span v-if="doc.id === activeSpeechId" class="sl-cat-active-tag">
                <i class="sl-cat-active-dot" aria-hidden="true" />
                <span>练习中</span>
              </span>
              <span class="sl-cat-time" :title="`创建时间：${formatDate(doc.createdAt)}`">
                {{ formatDate(doc.createdAt) }}
              </span>
            </div>

            <div class="sl-cat-actions" @click.stop>
              <template v-if="confirmDeleteId === doc.id">
                <button
                  type="button"
                  class="sl-cat-del-confirm"
                  @click="requestDelete(doc.id)"
                >
                  确认删除
                </button>
                <button
                  type="button"
                  class="sl-cat-del-cancel"
                  @click="cancelDelete"
                >
                  取消
                </button>
              </template>
              <template v-else>
                <button
                  type="button"
                  class="sl-cat-del-btn sl-cat-edit-btn"
                  title="编辑与管理文章"
                  :aria-label="`编辑 ${doc.title}`"
                  @click="$emit('editSpeech', doc.id)"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M12 20h9" />
                    <path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z" />
                  </svg>
                </button>
                <button
                  type="button"
                  class="sl-cat-del-btn"
                  title="删除文章"
                  :aria-label="`删除 ${doc.title}`"
                  @click="requestDelete(doc.id)"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
                  </svg>
                </button>
              </template>
            </div>
          </div>

          <!-- Row 2: Full-Width Document Title -->
          <h4 class="sl-cat-doc-title" :title="doc.title">{{ doc.title }}</h4>

          <!-- Row 3: Compact Metrics + Progress Bar -->
          <div class="sl-cat-card-foot">
            <div class="sl-cat-stats-text">
              <span>{{ docStats(doc).total }} 句</span>
              <span class="sl-cat-sep" aria-hidden="true">·</span>
              <span>{{ docStats(doc).wordCount }} 词</span>
            </div>
            <span v-if="docStats(doc).avg !== null" class="sl-cat-pill score">
              均分 {{ docStats(doc).avg }} · {{ docStats(doc).practiced }}/{{ docStats(doc).total }}
            </span>
            <span v-else class="sl-cat-pill">
              已练 {{ docStats(doc).practiced }}/{{ docStats(doc).total }}
            </span>
          </div>

          <div class="sl-cat-card-progress" aria-hidden="true">
            <div
              class="sl-cat-card-progress-fill"
              :style="{
                width: `${docStats(doc).total ? Math.round((docStats(doc).practiced / docStats(doc).total) * 100) : 0}%`,
              }"
            />
          </div>
        </article>
      </div>

      <!-- Sticky Bottom CTA -->
      <footer class="sl-cat-foot">
        <button
          type="button"
          class="sl-cat-add-btn"
          :class="{ open: composerOpen }"
          @click="$emit('openComposer')"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true">
            <path d="M12 5v14M5 12h14" />
          </svg>
          <span>{{ composerOpen ? '正在新增 · 聚焦工作台' : '增加文章' }}</span>
        </button>
      </footer>
    </template>

    <!-- Narrow Transcript Card: Sentences Only + Audio/Translation Rings + Word Info Progress -->
    <template v-else-if="mode === 'transcript'">
      <header class="sl-cat-head">
        <div class="sl-cat-title-row">
          <div class="sl-mode-switch" role="tablist" aria-label="左侧面板切换">
            <button
              type="button"
              role="tab"
              class="sl-mode-tab"
              aria-selected="false"
              @click="$emit('switchMode', 'catalog')"
            >
              文件管理
            </button>
            <button
              type="button"
              role="tab"
              class="sl-mode-tab active"
              aria-selected="true"
              @click="$emit('switchMode', 'transcript')"
            >
              文章全文
            </button>
          </div>
          <span class="sl-cat-count">{{ sentences.length }} 句</span>
        </div>
        <div class="sl-trans-legend">
          <div class="sl-trans-legend-col" aria-hidden="true">
            <span class="sl-legend-item">
              <span class="sl-ring-dot audio ready" />
              <span>句子音频</span>
            </span>
            <span class="sl-legend-item">
              <span class="sl-ring-dot trans ready" />
              <span>中文翻译</span>
            </span>
          </div>
          <div class="sl-trans-toggles">
            <button
              type="button"
              role="switch"
              class="sl-trans-switch-btn"
              :class="{ on: !zhHidden }"
              :aria-checked="!zhHidden"
              title="打开或关闭中文译文显示 (T)"
              @click="$emit('toggleTranslation')"
            >
              <span class="sl-switch-label">中文</span>
              <span class="sl-switch-track" aria-hidden="true">
                <span class="sl-switch-thumb" />
              </span>
            </button>
            <button
              type="button"
              role="switch"
              class="sl-trans-switch-btn amber"
              :class="{ on: weakOnly }"
              :aria-checked="weakOnly"
              :title="`开启或关闭重点句训练 (K)${weakCount ? ` · 共 ${weakCount} 句` : ''}`"
              @click="$emit('toggleWeakMode')"
            >
              <span class="sl-switch-label">重点句</span>
              <span class="sl-switch-track" aria-hidden="true">
                <span class="sl-switch-thumb" />
              </span>
            </button>
          </div>
        </div>
      </header>

      <div ref="transcriptListRef" class="sl-trans-list" role="listbox" aria-label="文章句子列表">
        <button
          v-for="(sent, idx) in sentences"
          :key="sent.id"
          :ref="(el) => setTranscriptRowRef(idx, el)"
          type="button"
          role="option"
          :draggable="sentences.length > 1"
          class="sl-trans-row"
          :class="{
            active: idx === activeIndex,
            'is-key': Boolean(sent.isKey),
            dragging: dragTranscriptIdx === idx,
            'merge-target': mergeHoverIdx === idx,
          }"
          :aria-selected="idx === activeIndex"
          :title="sentences.length > 1 ? '向上或向下拖至相邻句子即可合并' : ''"
          @click="$emit('selectTranscriptSentence', idx)"
          @dragstart="onTransDragStart($event, idx)"
          @dragover="onTransDragOver($event, idx)"
          @dragleave="onTransDragLeave(idx)"
          @drop="onTransDrop($event, idx)"
          @dragend="onTransDragEnd"
        >
          <span
            v-if="idx === activeIndex || sent.isKey"
            class="sl-trans-stripe"
            :class="{ key: Boolean(sent.isKey) }"
            aria-hidden="true"
          />
          <span class="sl-trans-sentence">{{ sent.en }}</span>
          <span v-if="mergeHoverIdx === idx" class="sl-trans-merge-cue">{{ mergeCueLabel(idx) }}</span>
          <span v-else class="sl-trans-rings" aria-hidden="true">
            <span
              class="sl-status-ring audio"
              :class="{ ready: Boolean(sent.hasTtsAudio) }"
              :title="sent.hasTtsAudio ? '句子音频已生成' : '句子音频未生成'"
            />
            <span
              class="sl-status-ring trans"
              :class="{ ready: Boolean(sent.zh && sent.zh.trim()) }"
              :title="sent.zh && sent.zh.trim() ? '句子翻译已生成' : '句子翻译未生成'"
            />
          </span>
        </button>
      </div>

      <footer class="sl-trans-foot" aria-label="全文单词信息进度">
        <div v-if="footNotice" class="sl-trans-notice" :class="footNotice.tone" role="status">
          <span>{{ footNotice.message }}</span>
        </div>

        <div class="sl-trans-prog-wrap">
          <div class="sl-trans-prog-head">
            <span class="sl-trans-prog-label">
              {{ wordProgress.loading ? '正在生成全文单词信息...' : '全文单词信息生成进度' }}
            </span>
            <span class="sl-trans-prog-num">{{ wordProgress.ready }}/{{ wordProgress.total }} · {{ wordProgress.pct }}%</span>
          </div>
          <div class="sl-trans-prog-track" role="progressbar" :aria-valuenow="wordProgress.pct" aria-valuemin="0" aria-valuemax="100">
            <div
              class="sl-trans-prog-fill"
              :class="{ loading: wordProgress.loading }"
              :style="{ width: `${wordProgress.pct}%` }"
            />
          </div>
        </div>
      </footer>
    </template>
    </aside>
  </Transition>
</template>

<style scoped>
.sl-left-card {
  position: absolute;
  left: calc(var(--sl-edge-x, 24px) - 10px);
  top: 8px;
  bottom: 18px;
  width: var(--sl-left-card-w, clamp(270px, 22%, 380px));
  z-index: 15;
  display: flex;
  flex-direction: column;
  border-radius: 20px;
  background: rgba(255, 254, 250, 0.94);
  backdrop-filter: blur(16px);
  border: 1px solid #d4dfd0;
  box-shadow:
    0 18px 42px -12px rgba(24, 60, 52, 0.14),
    0 4px 12px rgba(24, 60, 52, 0.05);
  overflow: hidden;
}

/* Header */
.sl-cat-head {
  padding: 10px 14px 11px;
  border-bottom: 1px solid var(--line);
  background: linear-gradient(180deg, rgba(244, 248, 241, 0.9) 0%, rgba(255, 254, 250, 0.65) 100%);
  flex-shrink: 0;
}
.sl-cat-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 7px;
  min-height: 40px;
  padding-left: 46px;
}
.sl-mode-switch {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  border-radius: 10px;
  background: rgba(35, 91, 75, 0.08);
  border: 1px solid rgba(35, 91, 75, 0.12);
  gap: 2px;
  min-width: 0;
}
.sl-mode-tab {
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #5b6d63;
  font-size: 12.5px;
  font-weight: 600;
  padding: 4px 9px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 150ms ease, color 150ms ease, box-shadow 150ms ease;
}
.sl-mode-tab:hover {
  color: var(--ink);
}
.sl-mode-tab.active {
  background: #fffefa;
  color: var(--green);
  font-weight: 700;
  box-shadow: 0 2px 6px rgba(24, 60, 52, 0.1);
}
.sl-cat-count {
  flex-shrink: 0;
  font-size: 11px;
  font-weight: 600;
  color: var(--green);
  background: rgba(35, 91, 75, 0.09);
  border: 1px solid rgba(35, 91, 75, 0.16);
  padding: 1px 7px;
  border-radius: 999px;
  font-variant-numeric: tabular-nums;
}
.sl-cat-hint {
  margin: 5px 0 0;
  font-size: 11px;
  color: #7c8e83;
}

/* List */
.sl-cat-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-cat-list::-webkit-scrollbar {
  width: 4px;
}
.sl-cat-list::-webkit-scrollbar-thumb {
  background: rgba(35, 91, 75, 0.2);
  border-radius: 999px;
}
.sl-cat-list::-webkit-scrollbar-track {
  background: transparent;
}

.sl-cat-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 24px 14px;
  color: var(--muted);
}
.sl-cat-empty-icon {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: rgba(35, 91, 75, 0.08);
  color: var(--green);
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 10px;
}
.sl-cat-empty-icon svg {
  width: 20px;
  height: 20px;
}
.sl-cat-empty-text {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}
.sl-cat-empty-sub {
  margin: 4px 0 0;
  font-size: 11.5px;
  color: var(--muted);
  line-height: 1.45;
}

/* Catalog Card Item */
.sl-cat-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 11px 12px 10px 13px;
  border-radius: 14px;
  border: 1px solid #dfe7da;
  background: rgba(255, 255, 255, 0.78);
  cursor: pointer;
  transition: background-color 150ms ease, border-color 150ms ease, box-shadow 150ms ease, opacity 150ms ease;
}
.sl-cat-card:hover {
  background: #f5f9f2;
  border-color: #c2d3bc;
  box-shadow: 0 4px 12px -4px rgba(24, 60, 52, 0.1);
}
.sl-cat-card.active {
  background: linear-gradient(155deg, #f0f7ec 0%, #e7f1e3 100%);
  border-color: #93b592;
  box-shadow: 0 8px 18px -8px rgba(35, 91, 75, 0.24);
}
.sl-cat-active-stripe {
  position: absolute;
  left: 0;
  top: 10px;
  bottom: 10px;
  width: 3.5px;
  border-radius: 0 4px 4px 0;
  background: var(--green);
  pointer-events: none;
}
.sl-cat-card.dragging {
  opacity: 0.45;
}
.sl-cat-card.drop-before::before,
.sl-cat-card.drop-after::after {
  content: '';
  position: absolute;
  left: 8px;
  right: 8px;
  height: 2.5px;
  border-radius: 999px;
  background: var(--green);
  box-shadow: 0 0 8px rgba(35, 91, 75, 0.35);
  pointer-events: none;
  z-index: 2;
}
.sl-cat-card.drop-before::before {
  top: -5px;
}
.sl-cat-card.drop-after::after {
  bottom: -5px;
}

.sl-cat-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  min-height: 22px;
}
.sl-cat-top-left {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1;
}
.sl-cat-grip {
  width: 16px;
  height: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #a1b0a6;
  cursor: grab;
  flex-shrink: 0;
  border-radius: 5px;
  transition: color 140ms ease, background-color 140ms ease;
}
.sl-cat-grip:active {
  cursor: grabbing;
}
.sl-cat-card:hover .sl-cat-grip {
  color: var(--green);
  background: rgba(35, 91, 75, 0.08);
}
.sl-cat-grip svg {
  width: 10px;
  height: 14px;
}

.sl-cat-active-tag {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  font-weight: 700;
  color: var(--green);
  background: rgba(35, 91, 75, 0.12);
  border: 1px solid rgba(35, 91, 75, 0.22);
  padding: 1px 7px 1px 5px;
  border-radius: 999px;
  line-height: 1.4;
}
.sl-cat-active-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--green);
}
.sl-cat-time {
  font-size: 10.5px;
  color: #7c8d83;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sl-cat-doc-title {
  margin: 0;
  font-size: 13.5px;
  font-weight: 650;
  line-height: 1.4;
  color: var(--ink);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}
.sl-cat-card.active .sl-cat-doc-title {
  color: #16372d;
}

.sl-cat-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.sl-cat-stats-text {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.sl-cat-sep {
  opacity: 0.55;
}
.sl-cat-pill {
  font-size: 10.5px;
  color: #54665c;
  background: rgba(35, 91, 75, 0.07);
  border: 1px solid rgba(35, 91, 75, 0.11);
  border-radius: 999px;
  padding: 1px 7px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.sl-cat-pill.score {
  color: #1c5b43;
  background: #daf0e2;
  border-color: rgba(31, 99, 74, 0.24);
  font-weight: 650;
}

.sl-cat-card-progress {
  height: 3px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.1);
  overflow: hidden;
}
.sl-cat-card-progress-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #3c7d67 0%, var(--green) 100%);
  transition: width 240ms ease;
}

.sl-cat-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}
.sl-cat-del-btn {
  width: 22px;
  height: 22px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #96a49a;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  opacity: 0.55;
  transition: opacity 140ms ease, background-color 140ms ease, color 140ms ease;
}
.sl-cat-card:hover .sl-cat-del-btn,
.sl-cat-card.active .sl-cat-del-btn {
  opacity: 1;
}
.sl-cat-del-btn:hover {
  background: #fbe8e6;
  color: #b4433d;
}
.sl-cat-del-btn svg {
  width: 13px;
  height: 13px;
}
.sl-cat-del-confirm {
  border: 1px solid #d78a85;
  background: #b9443e;
  color: #fff;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 600;
  padding: 2px 8px;
  cursor: pointer;
  line-height: 1.3;
}
.sl-cat-del-cancel {
  border: 1px solid var(--line);
  background: #fff;
  color: var(--muted);
  border-radius: 999px;
  font-size: 10px;
  padding: 2px 7px;
  cursor: pointer;
  line-height: 1.3;
}

/* Sticky Bottom Add Button */
.sl-cat-foot {
  padding: 11px 12px 12px;
  border-top: 1px solid var(--line);
  background: rgba(255, 254, 250, 0.94);
  flex-shrink: 0;
}
.sl-cat-add-btn {
  width: 100%;
  height: 40px;
  border-radius: 12px;
  border: 1px solid #1e4f41;
  background: linear-gradient(135deg, #276452 0%, var(--green) 100%);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  cursor: pointer;
  box-shadow: 0 8px 18px -6px rgba(35, 91, 75, 0.42);
  transition: transform 140ms ease, box-shadow 140ms ease, filter 140ms ease;
}
.sl-cat-add-btn:hover {
  filter: brightness(1.05);
  transform: translateY(-1px);
  box-shadow: 0 10px 22px -6px rgba(35, 91, 75, 0.5);
}
.sl-cat-add-btn.open {
  background: #edf4ea;
  color: var(--green);
  border-color: #9ebda0;
  box-shadow: none;
}
.sl-cat-add-btn svg {
  width: 15px;
  height: 15px;
}

/* Narrow Transcript Card (Sentences Only + Rings + Word Progress Footer) */
.sl-trans-legend {
  margin-top: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 8px;
  font-size: 10.5px;
  color: #77897f;
}
.sl-trans-legend-col {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}
.sl-legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.sl-trans-toggles {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.sl-trans-switch-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 7px;
  border-radius: 999px;
  border: 1px solid #d4dfd0;
  background: rgba(255, 254, 250, 0.9);
  color: #5b6d63;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  transition: border-color 150ms ease, background-color 150ms ease, color 150ms ease;
}
.sl-trans-switch-btn:hover {
  border-color: #a4baa6;
  color: var(--ink);
}
.sl-trans-switch-btn.on {
  border-color: #93b8a2;
  background: #edf5ef;
  color: var(--green);
}
.sl-trans-switch-btn.amber.on {
  border-color: #dfb77d;
  background: #fdf4e4;
  color: #8b5614;
}
.sl-switch-track {
  position: relative;
  width: 24px;
  height: 14px;
  border-radius: 999px;
  background: #cad5ca;
  transition: background-color 160ms ease;
  flex-shrink: 0;
}
.sl-trans-switch-btn.on .sl-switch-track {
  background: var(--green);
}
.sl-trans-switch-btn.amber.on .sl-switch-track {
  background: var(--amber);
}
.sl-switch-thumb {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 1px 2px rgba(24, 60, 52, 0.2);
  transition: transform 160ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-trans-switch-btn.on .sl-switch-thumb {
  transform: translateX(10px);
}
.sl-ring-dot,
.sl-status-ring {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  flex-shrink: 0;
  border: 2px solid #cbd6ca;
  background: transparent;
  transition: border-color 180ms ease, background-color 180ms ease, box-shadow 180ms ease;
}
.sl-ring-dot.audio.ready,
.sl-status-ring.audio.ready {
  border-color: var(--green);
  background: radial-gradient(circle, var(--green) 42%, transparent 48%);
  box-shadow: 0 0 0 2px rgba(35, 91, 75, 0.14);
}
.sl-ring-dot.trans.ready,
.sl-status-ring.trans.ready {
  border-color: var(--amber);
  background: radial-gradient(circle, var(--amber) 42%, transparent 48%);
  box-shadow: 0 0 0 2px rgba(170, 107, 32, 0.14);
}

.sl-trans-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.sl-trans-list::-webkit-scrollbar {
  width: 4px;
}
.sl-trans-list::-webkit-scrollbar-thumb {
  background: rgba(35, 91, 75, 0.2);
  border-radius: 999px;
}
.sl-trans-row {
  position: relative;
  width: 100%;
  text-align: left;
  border: 1px solid #e2eadf;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.78);
  padding: 10px 11px 10px 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, box-shadow 140ms ease;
}
.sl-trans-row:hover {
  background: #f5f9f2;
  border-color: #c2d3bc;
}
.sl-trans-row.active {
  background: linear-gradient(155deg, #f0f7ec 0%, #e7f1e3 100%);
  border-color: #93b592;
  box-shadow: 0 6px 16px -8px rgba(35, 91, 75, 0.22);
}
.sl-trans-row.is-key {
  background: linear-gradient(155deg, #fffaf0 0%, #fcefd4 100%);
  border-color: #e4bd7a;
}
.sl-trans-row.is-key:hover {
  background: linear-gradient(155deg, #fff6e4 0%, #fae7be 100%);
  border-color: #d59f4b;
}
.sl-trans-row.is-key .sl-trans-sentence {
  color: #673d08;
}
.sl-trans-row.is-key.active {
  background: linear-gradient(155deg, #fff4db 0%, #fae4b7 100%);
  border-color: #c2842e;
  box-shadow: 0 7px 18px -6px rgba(170, 107, 32, 0.28);
}
.sl-trans-row.is-key.active .sl-trans-sentence {
  color: #4f2d04;
  font-weight: 600;
}
.sl-trans-row.dragging {
  opacity: 0.45;
}
.sl-trans-row.merge-target {
  border-style: dashed;
  border-color: var(--green);
  background: #e4f1e6;
  box-shadow: 0 0 0 3px rgba(35, 91, 75, 0.14);
}
.sl-trans-merge-cue {
  flex-shrink: 0;
  font-size: 10px;
  font-weight: 700;
  color: #fff;
  background: var(--green);
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}
.sl-trans-stripe {
  position: absolute;
  left: 0;
  top: 9px;
  bottom: 9px;
  width: 3.5px;
  border-radius: 0 4px 4px 0;
  background: var(--green);
}
.sl-trans-stripe.key {
  background: var(--amber);
}
.sl-trans-sentence {
  flex: 1;
  min-width: 0;
  font-family: Georgia, 'Times New Roman', serif;
  font-size: 13px;
  line-height: 1.5;
  color: var(--ink);
  word-break: break-word;
}
.sl-trans-row.active .sl-trans-sentence {
  color: #16372d;
  font-weight: 500;
}
.sl-trans-rings {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.sl-trans-foot {
  padding: 10px 12px 12px;
  border-top: 1px solid var(--line);
  background: linear-gradient(180deg, rgba(255, 254, 250, 0.9) 0%, rgba(244, 248, 241, 0.96) 100%);
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.sl-trans-notice {
  font-size: 10.5px;
  line-height: 1.35;
  padding: 5px 8px;
  border-radius: 8px;
}
.sl-trans-notice.ok {
  background: #e3f2e7;
  color: #1c5b43;
}
.sl-trans-notice.warn {
  background: #fdf3e1;
  color: #8f5813;
}
.sl-trans-choice-box {
  border: 1px solid #bfd2bb;
  border-radius: 12px;
  background: #fffefa;
  padding: 9px 10px;
  box-shadow: 0 8px 20px -8px rgba(24, 60, 52, 0.16);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sl-choice-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 6px;
}
.sl-choice-title {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--ink);
}
.sl-choice-sub {
  font-size: 10.5px;
  color: var(--muted);
  margin-top: 1px;
  font-variant-numeric: tabular-nums;
}
.sl-choice-x {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
}
.sl-choice-x:hover {
  background: rgba(35, 91, 75, 0.08);
  color: var(--ink);
}
.sl-choice-btns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}
.sl-choice-btn {
  height: 28px;
  border-radius: 8px;
  border: 1px solid #c7d6c3;
  background: #f4f8f1;
  color: var(--ink);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.sl-choice-btn:hover {
  background: #e6efe2;
  border-color: #96b594;
}
.sl-choice-btn.primary {
  background: var(--green);
  border-color: #1e4f41;
  color: #fff;
}
.sl-choice-btn.primary:hover {
  filter: brightness(1.06);
}
.sl-trans-foot-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 5px;
}
.sl-trans-action-btn {
  height: 31px;
  padding: 0 6px;
  border-radius: 10px;
  border: 1px solid #c5d5c1;
  background: #fff;
  color: var(--ink);
  font-size: 11px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, box-shadow 140ms ease, filter 140ms ease;
}
.sl-trans-action-btn.picking {
  border-color: var(--green);
  box-shadow: 0 0 0 2px rgba(35, 91, 75, 0.16);
}
.sl-trans-action-btn:hover:not(:disabled) {
  background: #edf4ea;
  border-color: #93b592;
}
.sl-trans-action-btn.primary {
  background: linear-gradient(135deg, #276452 0%, var(--green) 100%);
  border-color: #1e4f41;
  color: #fff;
}
.sl-trans-action-btn.primary:hover:not(:disabled) {
  filter: brightness(1.06);
}
.sl-trans-action-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.sl-trans-action-btn svg {
  width: 13px;
  height: 13px;
  flex-shrink: 0;
}
.sl-trans-prog-wrap {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sl-trans-prog-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.sl-trans-prog-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sl-trans-prog-num {
  font-size: 11px;
  font-weight: 700;
  color: var(--green);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.sl-trans-prog-track {
  height: 6px;
  border-radius: 999px;
  background: rgba(35, 91, 75, 0.12);
  overflow: hidden;
}
.sl-trans-prog-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #397a63 0%, var(--green) 100%);
  transition: width 260ms cubic-bezier(0.22, 1, 0.36, 1);
}
.sl-trans-prog-fill.loading {
  background: linear-gradient(90deg, #397a63 0%, #52a286 50%, var(--green) 100%);
  background-size: 200% 100%;
  animation: slProgShimmer 1.2s infinite linear;
}
@keyframes slProgShimmer {
  0% {
    background-position: 200% 0;
  }
  100% {
    background-position: -200% 0;
  }
}
.sl-left-slide-enter-active {
  transition:
    opacity 230ms cubic-bezier(0.16, 1, 0.3, 1),
    transform 250ms cubic-bezier(0.16, 1, 0.3, 1);
}
.sl-left-slide-leave-active {
  transition:
    opacity 160ms ease,
    transform 170ms ease;
}
.sl-left-slide-enter-from,
.sl-left-slide-leave-to {
  opacity: 0;
  transform: translateX(-16px);
}
@media (prefers-reduced-motion: reduce) {
  .sl-trans-prog-fill.loading {
    animation: none;
  }
  .sl-left-slide-enter-active,
  .sl-left-slide-leave-active {
    transition: opacity 140ms ease;
  }
  .sl-left-slide-enter-from,
  .sl-left-slide-leave-to {
    transform: none;
  }
}
</style>
