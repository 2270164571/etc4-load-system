import { ref, shallowRef, reactive, computed, watch, nextTick, onActivated } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import type { CropRegion, Part, PartQuality, Preview } from '../../../../../api/types'
import type { LocalOverrideWorkspace, PatchPublishPreview } from '../../../../../api/community-types'
import { communityApi } from '../../../../../api/modules/community'
import { showConfirm, showError, showSuccess } from '../../../../../composables/useFeedbackPopup'
import type { ExamDocument, JsonValue, OverrideIssue } from '../types'
import { partNames, partOrder, partPaths, getPart, putPart, fieldDiff, displayValue } from './editor-data'
import { serializeMarkdown } from './markdown-serialize'
import { parseMarkdown } from './markdown-parse'
import { fingerprint, markdownCache, storeMarkdown, markdownIssues, reconcileMarkdown } from './markdown-cache'
import { useRegionExtract } from './useRegionExtract'
import { useContentFeedback } from './useContentFeedback'
import { usePartPatches } from './usePartPatches'
import { usePdfFeedback, type PdfFeedbackKind } from './usePdfFeedback'
import { useAnswerOverride } from './useAnswerOverride'
import type { AnswerTextSelection } from './answer-markdown'
import type MarkdownEditor from '../components/MarkdownEditor.vue'
import type { EditorTextSelection } from '../components/MarkdownEditor'

function deepClone<T>(val: T): T {
  return JSON.parse(JSON.stringify(val ?? null)) as T
}

function buildDocFromWorkspace(ws: LocalOverrideWorkspace): ExamDocument {
  const doc: ExamDocument = {}
  for (const p of partOrder) {
    putPart(doc, p, deepClone((ws.parts[p]?.effective ?? null) as JsonValue | null))
  }
  return doc
}

export function useLocalOverridePage() {
  const route = useRoute()
  const router = useRouter()

  const workspace = ref<LocalOverrideWorkspace | null>(null)
  const draft = shallowRef<ExamDocument | null>(null)
  const savedFingerprints = ref<Record<Part, string>>({
    writing: '',
    listening: '',
    reading_a: '',
    reading_b: '',
    reading_c: '',
    translation: '',
  })
  const savedNote = ref('')
  const note = ref('')
  const activePart = ref<Part>('writing')
  const tab = ref<'edit' | 'answers' | 'audio' | 'metadata' | 'diffs'>('edit')
  const reviewSlide = ref(0)
  const reviewSlides = ['正文', '结构检查结果', '本板块官方差异']

  const loading = ref(false)
  const saving = ref(false)
  const busy = ref(false)
  const mediaBusy = ref(false)
  const mediaVersion = ref(0)
  const error = ref('')
  const notice = ref('')
  const showSource = ref(false)

  const liveQuality = ref<Partial<Record<Part, PartQuality>>>({})
  const markdownEditor = ref<InstanceType<typeof MarkdownEditor> | null>(null)
  const regionExtract = reactive(useRegionExtract(() => workspace.value?.exam_id ?? null, () => activePart.value))
  const contentFeedback = reactive(useContentFeedback(() => workspace.value?.exam_id ?? null, () => activePart.value))
  const answerOverride = reactive(useAnswerOverride(() => workspace.value?.exam_id ?? null))
  const partPatches = reactive(
    usePartPatches(
      () => workspace.value?.exam_id ?? null,
      () => activePart.value,
      async () => {
        if (workspace.value?.exam_id) await load(workspace.value.exam_id, true)
        if (answerOverride.workspace) await answerOverride.load(true, true)
      },
      () => answerOverride.activeUnit,
    ),
  )
  const pdfFeedback = reactive(usePdfFeedback(() => workspace.value?.exam_id ?? null))
  const leftMode = ref<'editor' | 'pdf_feedback'>('editor')

  const answerSelection = ref<AnswerTextSelection | null>(null)
  const audioCurrentTime = ref(0)

  const sourceView = ref<
    'pdf' | 'draft' | 'patches' | 'feedback' | 'answer_pdf' | 'answer_material' | 'answer_patches' | 'answer_feedback' | 'listening_ref' | 'audio_feedback' | 'metadata_feedback'
  >('pdf')
  const lastNonFeedbackView = ref<'pdf' | 'draft'>('pdf')
  const preview = ref<Preview | null>(null)
  const previewLoading = ref(false)
  const previewError = ref('')
  let previewSeq = 0

  watch(error, msg => {
    if (!msg) return
    showError(
      '操作失败',
      msg,
      workspace.value
        ? {
            label: '重新读取',
            onClick: () => {
              void reload()
            },
          }
        : undefined,
    )
    error.value = ''
  })

  watch(notice, msg => {
    if (!msg) return
    showSuccess('操作完成', msg)
    notice.value = ''
  })

  watch(previewError, msg => {
    if (!msg) return
    showError('生成预览失败', msg, {
      label: '重试',
      onClick: () => {
        void refreshPreview()
      },
    })
    previewError.value = ''
  })

  const examLevel = computed(() => workspace.value?.metadata?.level || 'cet4')
  const isPartView = computed(() => tab.value === 'edit')
  const sourceUrl = computed(() =>
    workspace.value ? `/api/exams/${encodeURIComponent(workspace.value.exam_id)}/source?v=${mediaVersion.value}` : '',
  )
  const answerPdfUrl = computed(() =>
    workspace.value ? `/api/exams/${encodeURIComponent(workspace.value.exam_id)}/answer-pdf?v=${mediaVersion.value}` : '',
  )
  const audioUrl = computed(() =>
    workspace.value ? `/api/exams/${encodeURIComponent(workspace.value.exam_id)}/audio?v=${mediaVersion.value}` : '',
  )
  const listeningEffectiveData = computed<JsonValue | null>(() =>
    draft.value ? getPart(draft.value, 'listening') : null,
  )

  const activePartValue = computed<JsonValue | null>(() =>
    draft.value ? getPart(draft.value, activePart.value) : null,
  )
  const activeMarkdownCache = computed(() =>
    draft.value ? markdownCache(draft.value, activePart.value) : null,
  )
  const markdownText = computed(() =>
    activeMarkdownCache.value?.source === fingerprint(activePartValue.value)
      ? activeMarkdownCache.value.text
      : serializeMarkdown(activePart.value, activePartValue.value),
  )
  const markdownAnalysis = computed(() =>
    parseMarkdown(activePart.value, markdownText.value, activePartValue.value, examLevel.value),
  )

  function updateMarkdown(text: string) {
    if (!draft.value) return
    const p = activePart.value
    const parsed = parseMarkdown(p, text, getPart(draft.value, p), examLevel.value)
    if (!parsed.errors.length) {
      putPart(draft.value, p, parsed.value)
    }
    storeMarkdown(draft.value, p, {
      text,
      source: fingerprint(getPart(draft.value, p)),
      errors: parsed.errors,
    })
  }

  watch(
    () => [workspace.value?.exam_id, activePart.value, fingerprint(activePartValue.value), activeMarkdownCache.value?.source] as const,
    () => {
      const entry = activeMarkdownCache.value
      if (draft.value && entry && entry.source !== fingerprint(activePartValue.value)) {
        storeMarkdown(
          draft.value,
          activePart.value,
          reconcileMarkdown(activePart.value, entry, activePartValue.value, examLevel.value),
        )
      }
    },
    { flush: 'post' },
  )

  const formatIssues = computed<OverrideIssue[]>(() => (draft.value ? markdownIssues(draft.value) : []))

  const dirtyParts = computed<Part[]>(() => {
    if (!draft.value || !workspace.value) return []
    return partOrder.filter(p => fingerprint(getPart(draft.value!, p)) !== savedFingerprints.value[p])
  })

  const dirty = computed(() => {
    if (!workspace.value || !draft.value) return false
    if (dirtyParts.value.length > 0) return true
    if (formatIssues.value.length > 0) return true
    if (note.value.trim() !== savedNote.value.trim()) return true
    return false
  })

  const effectiveQuality = computed<Partial<Record<Part, PartQuality>>>(() => ({
    ...(workspace.value?.quality || {}),
    ...liveQuality.value,
  }))

  const structureIssues = computed<OverrideIssue[]>(() => {
    const issues: OverrideIssue[] = []
    for (const p of partOrder) {
      const q = effectiveQuality.value[p]
      if (!q?.issues?.length) continue
      q.issues.forEach((message, idx) => {
        issues.push({
          id: `quality-${p}-${idx}`,
          part: p,
          path: partPaths[p],
          message,
          severity: q.available ? 'warning' : 'error',
        })
      })
    }
    return [...issues, ...formatIssues.value]
  })

  const partIssues = computed(() => structureIssues.value.filter(i => i.part === activePart.value))

  const livePartDiffs = computed(() => {
    if (!workspace.value || !draft.value) return []
    return partOrder
      .map(p => {
        const officialVal = (workspace.value!.parts[p]?.official ?? null) as JsonValue | null
        const currentVal = getPart(draft.value!, p)
        const changes = fieldDiff(officialVal, currentVal, partPaths[p])
        return {
          part: p,
          label: partNames[p],
          savedModified: Boolean(workspace.value!.parts[p]?.modified),
          unsaved: dirtyParts.value.includes(p),
          changes,
        }
      })
      .filter(item => item.changes.length > 0)
  })

  const activePartDiff = computed(() => livePartDiffs.value.find(item => item.part === activePart.value) || null)

  const partStatuses = computed(() => {
    const ws = workspace.value
    const map = {} as Record<Part, { short: string; label: string; tone: string; title: string; issues: number }>
    for (const p of partOrder) {
      if (!ws) {
        map[p] = { short: '', label: '结构完整', tone: 'status-green', title: '', issues: 0 }
        continue
      }
      const pInfo = ws.parts[p]
      const omission = ws.omission_specs?.find(spec => spec.part === p)
      const pIssues = structureIssues.value.filter(i => i.part === p)
      const q = effectiveQuality.value[p]
      const isDirty = dirtyParts.value.includes(p)

      if (pInfo?.conflict) {
        map[p] = { short: '冲', label: '存在同步冲突', tone: 'status-red', title: '官方新版与本地修改冲突', issues: pIssues.length }
      } else if (formatIssues.value.some(i => i.part === p)) {
        const count = formatIssues.value.filter(i => i.part === p).length
        map[p] = { short: '格', label: `${count} 项格式提示`, tone: 'status-red', title: 'Markdown 格式存在错误，请先修正', issues: pIssues.length }
      } else if (isDirty) {
        map[p] = { short: '改', label: '有未保存修订', tone: 'status-amber', title: '当前板块有未保存修改', issues: pIssues.length }
      } else if (pInfo?.modified) {
        map[p] = { short: '已', label: '本地已修订', tone: 'status-blue', title: '相对官方基线有本地修订', issues: pIssues.length }
      } else if (omission) {
        if (omission.state === 'not_provided') {
          map[p] = { short: '缺', label: '源文件未提供', tone: 'status-red', title: '源文件未提供该板块', issues: pIssues.length }
        } else if (omission.source_ids?.length) {
          map[p] = { short: '联', label: '已关联来源', tone: 'status-blue', title: '原卷省略，已关联其他套卷来源', issues: pIssues.length }
        } else {
          map[p] = { short: '略', label: '已标记省略', tone: 'status-muted', title: '原卷省略，尚未关联来源', issues: pIssues.length }
        }
      } else if (q && !q.available) {
        map[p] = { short: '缺', label: '内容缺失', tone: 'status-red', title: q.issues?.join('；') || '内容缺失', issues: pIssues.length }
      } else if (pIssues.length) {
        map[p] = { short: String(pIssues.length), label: `${pIssues.length} 项结构提示`, tone: 'status-amber', title: pIssues.map(i => i.message).slice(0, 3).join('；'), issues: pIssues.length }
      } else {
        map[p] = { short: '', label: '结构完整', tone: 'status-green', title: '结构完整', issues: 0 }
      }
    }
    return map
  })

  function applyWorkspace(ws: LocalOverrideWorkspace, preserveTab = false) {
    workspace.value = ws
    const nextDoc = reactive(buildDocFromWorkspace(ws) as object) as ExamDocument
    draft.value = nextDoc
    const fps = {} as Record<Part, string>
    for (const p of partOrder) {
      fps[p] = fingerprint(getPart(nextDoc, p))
    }
    savedFingerprints.value = fps
    note.value = ws.note || ''
    savedNote.value = ws.note || ''
    liveQuality.value = ws.quality ? { ...ws.quality } : {}
    if (!preserveTab) {
      if (route.query.tab === 'answers') {
        if (typeof route.query.unit === 'string' && route.query.unit) {
          answerOverride.activeUnitId = route.query.unit
        }
        switchTab('answers')
        return
      }
      tab.value = 'edit'
      reviewSlide.value = 0
      preview.value = null
      previewError.value = ''
      sourceView.value = ws.has_exam_pdf ? 'pdf' : 'draft'
      lastNonFeedbackView.value = ws.has_exam_pdf ? 'pdf' : 'draft'
      if (!ws.has_exam_pdf) void refreshPreview()
    }
  }

  async function refreshExternalDiffs() {
    const id = workspace.value?.exam_id
    if (!id) return
    try {
      const ws = await communityApi.getOverride(id)
      if (workspace.value && workspace.value.exam_id === id) {
        workspace.value.answer_diffs = ws.answer_diffs || []
        workspace.value.media_diffs = ws.media_diffs || []
      }
    } catch {
      // ignore transient refresh errors
    }
  }

  watch(
    [() => answerOverride.saving, () => answerOverride.generating],
    ([s, g], [ps, pg]) => {
      if ((ps && !s) || (pg && !g)) {
        void refreshExternalDiffs()
      }
    },
  )

  async function load(examId?: string, preserveTab = false) {
    const id = examId || String(route.params.examId || '')
    if (!id) return
    loading.value = true
    error.value = ''
    notice.value = ''
    try {
      const ws = await communityApi.getOverride(id)
      applyWorkspace(ws, preserveTab)
      void partPatches.loadExamPatches(ws.exam_id)
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  }

  function currentDraftPartsMap(): Record<string, unknown> {
    const result: Record<string, unknown> = {}
    if (!draft.value) return result
    for (const p of partOrder) {
      result[p] = deepClone(getPart(draft.value, p))
    }
    return result
  }

  async function refreshPreview() {
    const id = workspace.value?.exam_id
    if (!id) return
    if (formatIssues.value.length) {
      preview.value = null
      previewError.value = `Markdown 格式尚未修正：${formatIssues.value[0].message}`
      return
    }
    const seq = ++previewSeq
    previewLoading.value = true
    previewError.value = ''
    try {
      const result = await communityApi.previewOverride(id, currentDraftPartsMap())
      if (seq !== previewSeq || workspace.value?.exam_id !== id) return
      preview.value = result
      if (result.parts) liveQuality.value = { ...result.parts }
    } catch (e) {
      if (seq === previewSeq) previewError.value = (e as Error).message
    } finally {
      if (seq === previewSeq) previewLoading.value = false
    }
  }

  function showPdf() {
    sourceView.value = 'pdf'
    lastNonFeedbackView.value = 'pdf'
  }

  async function showDraft() {
    sourceView.value = 'draft'
    lastNonFeedbackView.value = 'draft'
    await refreshPreview()
  }

  function showFeedback() {
    if (sourceView.value === 'feedback') return
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    if (sourceView.value === 'pdf' || sourceView.value === 'draft') {
      lastNonFeedbackView.value = sourceView.value
    }
    if (regionExtract.active) regionExtract.close()
    const currentSelection = markdownEditor.value?.getSelection() ?? null
    contentFeedback.initForCurrentPart(currentSelection)
    sourceView.value = 'feedback'
    showSource.value = true
  }

  function closeContentFeedback() {
    const target = lastNonFeedbackView.value
    sourceView.value = target
    if (target === 'draft' && !preview.value) void refreshPreview()
  }

  function cancelContentFeedback() {
    contentFeedback.resetForm(false)
    closeContentFeedback()
  }

  function toggleContentFeedback() {
    if (sourceView.value === 'feedback') {
      cancelContentFeedback()
      return
    }
    showFeedback()
  }

  function showPatches() {
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    if (sourceView.value === 'pdf' || sourceView.value === 'draft') {
      lastNonFeedbackView.value = sourceView.value
    }
    if (regionExtract.active) regionExtract.close()
    sourceView.value = 'patches'
    showSource.value = true
    if (!partPatches.allExamPatches.length && !partPatches.loading) {
      void partPatches.loadExamPatches()
    }
  }

  function closePatches() {
    const target = lastNonFeedbackView.value
    sourceView.value = target
    if (target === 'draft' && !preview.value) void refreshPreview()
  }

  function openPdfFeedback(kind: PdfFeedbackKind = 'exam_pdf') {
    if (regionExtract.active) regionExtract.close()
    if (kind === 'answer_pdf') {
      sourceView.value = 'answer_pdf'
    } else if (sourceView.value !== 'pdf') {
      showPdf()
    }
    pdfFeedback.initForCurrentExam(kind)
    leftMode.value = 'pdf_feedback'
    showSource.value = false
  }

  function closePdfFeedback() {
    leftMode.value = 'editor'
  }

  function cancelPdfFeedback() {
    pdfFeedback.resetForm()
    leftMode.value = 'editor'
  }

  function togglePdfFeedback(kind: PdfFeedbackKind = 'exam_pdf') {
    if (leftMode.value === 'pdf_feedback' && pdfFeedback.pdfKind === kind) {
      cancelPdfFeedback()
      return
    }
    openPdfFeedback(kind)
  }

  function switchTab(nextTab: 'edit' | 'answers' | 'audio' | 'metadata' | 'diffs') {
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    if (regionExtract.active && nextTab !== 'edit') regionExtract.close()
    tab.value = nextTab
    if (nextTab === 'edit' || nextTab === 'diffs') {
      if (nextTab === 'diffs') void refreshExternalDiffs()
      if (!['pdf', 'draft', 'patches', 'feedback'].includes(sourceView.value)) {
        sourceView.value = workspace.value?.has_exam_pdf ? 'pdf' : 'draft'
        if (sourceView.value === 'draft') void refreshPreview()
      }
    } else if (nextTab === 'answers') {
      void answerOverride.load()
      sourceView.value = workspace.value?.has_answer_pdf ? 'answer_pdf' : 'answer_material'
    } else if (nextTab === 'audio') {
      sourceView.value = 'listening_ref'
    } else if (nextTab === 'metadata') {
      void answerOverride.load()
      sourceView.value = 'pdf'
    }
  }

  function toggleAnswerFeedback() {
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    if (sourceView.value === 'answer_feedback') {
      sourceView.value = workspace.value?.has_answer_pdf ? 'answer_pdf' : 'answer_material'
      return
    }
    sourceView.value = 'answer_feedback'
    showSource.value = true
  }

  function showAnswerPatches() {
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    sourceView.value = 'answer_patches'
    showSource.value = true
    if (!partPatches.allExamPatches.length && !partPatches.loading) {
      void partPatches.loadExamPatches()
    }
  }

  function closeAnswerPatches() {
    sourceView.value = workspace.value?.has_answer_pdf ? 'answer_pdf' : 'answer_material'
  }

  function handleAnswerTextSelect(sel: AnswerTextSelection) {
    if (sourceView.value === 'answer_feedback') {
      answerSelection.value = { ...sel }
    }
  }

  function toggleAudioFeedback() {
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    if (sourceView.value === 'audio_feedback') {
      sourceView.value = 'listening_ref'
      return
    }
    sourceView.value = 'audio_feedback'
    showSource.value = true
  }

  function toggleMetadataFeedback() {
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    if (sourceView.value === 'metadata_feedback') {
      sourceView.value = 'pdf'
      return
    }
    sourceView.value = 'metadata_feedback'
    showSource.value = true
  }

  async function uploadLocalMedia(mediaType: 'exam_pdf' | 'answer_pdf' | 'audio', file: File) {
    const examId = workspace.value?.exam_id
    if (!examId) return
    mediaBusy.value = true
    error.value = ''
    notice.value = ''
    try {
      await communityApi.uploadLocalMedia(examId, mediaType, file)
      mediaVersion.value++
      pdfFeedback.invalidatePageCache()
      const ws = await communityApi.getOverride(examId)
      workspace.value = ws
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      const labelMap = { exam_pdf: '原卷 PDF', answer_pdf: '答案 PDF', audio: '听力音频' }
      notice.value = `已导入并替换为本地${labelMap[mediaType]}（仅写入 local/media，不影响官方资源）。`
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      mediaBusy.value = false
    }
  }

  async function revertLocalMedia(mediaType: 'exam_pdf' | 'answer_pdf' | 'audio') {
    const examId = workspace.value?.exam_id
    if (!examId) return
    const labelMap = { exam_pdf: '原卷 PDF', answer_pdf: '答案 PDF', audio: '听力音频' }
    if (
      !(await showConfirm({
        title: '还原官方资源',
        message: `确认移除本地替换的${labelMap[mediaType]}并还原为官方资源？`,
        tone: 'warn',
        confirmText: '确认还原',
        confirmVariant: 'danger',
      }))
    ) {
      return
    }
    mediaBusy.value = true
    error.value = ''
    notice.value = ''
    try {
      await communityApi.deleteLocalMedia(examId, mediaType)
      mediaVersion.value++
      pdfFeedback.invalidatePageCache()
      const ws = await communityApi.getOverride(examId)
      workspace.value = ws
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      notice.value = `已移除本地${labelMap[mediaType]}并还原为官方默认资源。`
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      mediaBusy.value = false
    }
  }

  const pdfCaptureMode = computed(
    () =>
      (regionExtract.active && sourceView.value === 'pdf') ||
      (leftMode.value === 'pdf_feedback' &&
        ((pdfFeedback.pdfKind === 'exam_pdf' && sourceView.value === 'pdf' && Boolean(workspace.value?.has_exam_pdf)) ||
          (pdfFeedback.pdfKind === 'answer_pdf' && sourceView.value === 'answer_pdf' && Boolean(workspace.value?.has_answer_pdf)))),
  )

  const pdfCaptureRegions = computed<CropRegion[]>(() =>
    leftMode.value === 'pdf_feedback' ? pdfFeedback.captureRegions : regionExtract.regions,
  )

  function handlePdfAddRegion(region: CropRegion) {
    if (leftMode.value === 'pdf_feedback') {
      void pdfFeedback.captureRegion(region)
      return
    }
    regionExtract.addRegion(region)
  }

  function handlePdfRemoveRegion(index: number) {
    if (leftMode.value === 'pdf_feedback') {
      pdfFeedback.clearCapture()
      return
    }
    regionExtract.removeRegion(index)
  }

  function handleEditorTextSelect(selection: EditorTextSelection) {
    if (sourceView.value === 'feedback') {
      contentFeedback.applySelection(selection)
    }
  }

  async function navigateSource(event: KeyboardEvent) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const order =
      tab.value === 'answers'
        ? (['answer_pdf', 'answer_material', 'answer_patches', 'answer_feedback'] as const)
        : tab.value === 'audio'
          ? (['listening_ref', 'pdf', 'audio_feedback'] as const)
          : tab.value === 'metadata'
            ? (['pdf', 'metadata_feedback'] as const)
            : (['pdf', 'draft', 'patches', 'feedback'] as const)
    const idx = Math.max(0, (order as readonly string[]).indexOf(sourceView.value))
    const target =
      event.key === 'Home'
        ? order[0]
        : event.key === 'End'
          ? order[order.length - 1]
          : order[(idx + (event.key === 'ArrowRight' ? 1 : order.length - 1)) % order.length]
    if (target === 'pdf') showPdf()
    else if (target === 'draft') void showDraft()
    else if (target === 'patches') showPatches()
    else if (target === 'feedback') showFeedback()
    else sourceView.value = target
    await nextTick()
    document.getElementById(`override-source-tab-${target}`)?.focus()
  }

  function selectReviewSlide(index: number) {
    reviewSlide.value = index
  }

  function navigateReviewSlides(event: KeyboardEvent) {
    const key = event.key
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(key)) return
    event.preventDefault()
    const total = reviewSlides.length
    const index = key === 'Home' ? 0 : key === 'End' ? total - 1 : (reviewSlide.value + (key === 'ArrowRight' ? 1 : total - 1)) % total
    selectReviewSlide(index)
    document.getElementById(`override-review-dot-${index}`)?.focus()
  }

  async function focusIssue(issue: OverrideIssue) {
    activePart.value = issue.part
    tab.value = 'edit'
    selectReviewSlide(0)
    await nextTick()
    markdownEditor.value?.focusField(issue.path, issue.line)
  }

  async function checkStructure() {
    if (!workspace.value) return
    leftMode.value = 'editor'
    tab.value = 'edit'
    if (formatIssues.value.length) {
      activePart.value = formatIssues.value[0].part
      selectReviewSlide(1)
      error.value = '存在 Markdown 格式提示，请先修正后再次检查。'
      return
    }
    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      const res = await communityApi.previewOverride(workspace.value.exam_id, currentDraftPartsMap())
      if (res.parts) liveQuality.value = { ...res.parts }
      if (sourceView.value === 'draft') preview.value = res
      selectReviewSlide(1)
      notice.value = `整份试卷结构检查完成，共 ${structureIssues.value.length} 项提示；各板块已更新状态。`
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      busy.value = false
    }
  }

  async function save(): Promise<boolean> {
    if (!workspace.value || !draft.value) return false
    if (formatIssues.value.length) {
      const first = formatIssues.value[0]
      activePart.value = first.part
      tab.value = 'edit'
      selectReviewSlide(0)
      await nextTick()
      markdownEditor.value?.focusField(first.path, first.line)
      error.value = `无法保存：${partNames[first.part]}存在 Markdown 格式提示（${first.message}），请修正后再保存。`
      return false
    }

    const partsToSave: Record<string, unknown> = {}
    const targets = dirtyParts.value.length
      ? dirtyParts.value
      : workspace.value.modified_parts.length
        ? workspace.value.modified_parts
        : [activePart.value]

    for (const p of targets) {
      partsToSave[p] = deepClone(getPart(draft.value, p))
    }

    saving.value = true
    error.value = ''
    notice.value = ''
    try {
      const updated = await communityApi.saveOverride(workspace.value.exam_id, {
        parts_data: partsToSave,
        base_revision: workspace.value.official_revision,
        note: note.value,
      })
      applyWorkspace(updated, true)
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      if (sourceView.value === 'draft') void refreshPreview()
      const savedLabels = targets.map(p => partNames[p]).join('、')
      notice.value = updated.local_modified
        ? `已保存「${savedLabels}」本地修订（仅写入 local 覆盖层，不改动官方基线）。`
        : '内容已与官方基线一致，本地覆盖记录已自动清理。'
      return true
    } catch (e) {
      error.value = (e as Error).message
      return false
    } finally {
      saving.value = false
    }
  }

  async function discardUnsaved() {
    if (!workspace.value) return
    if (
      dirty.value &&
      !(await showConfirm({
        title: '放弃未保存修改',
        message: '放弃当前所有未保存的修改并恢复到上次保存状态？',
        tone: 'warn',
        confirmText: '放弃修改',
        confirmVariant: 'danger',
      }))
    ) {
      return
    }
    applyWorkspace(workspace.value, true)
    notice.value = '已放弃未保存的修改。'
    if (sourceView.value === 'draft') void refreshPreview()
  }

  async function revert(parts?: Part[]) {
    if (!workspace.value) return
    const label = parts ? `「${parts.map(p => partNames[p]).join('、')}」` : '整份试卷'
    if (
      !(await showConfirm({
        title: '还原为官方基线',
        message: `确认将${label}还原为官方基线版本？`,
        tone: 'warn',
        confirmText: '确认还原',
        confirmVariant: 'danger',
      }))
    ) {
      return
    }
    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      const updated = await communityApi.revertOverride(workspace.value.exam_id, parts)
      applyWorkspace(updated, true)
      window.dispatchEvent(new Event('exam-catalogue-changed'))
      if (sourceView.value === 'draft') void refreshPreview()
      notice.value = parts ? `已将${label}还原为官方基线版本。` : '已整卷还原为官方基线版本。'
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      busy.value = false
    }
  }

  async function reload() {
    if (!workspace.value) return
    if (
      dirty.value &&
      !(await showConfirm({
        title: '重新读取确认',
        message: '刷新会丢弃当前未保存的修改，是否继续？',
        tone: 'warn',
        confirmText: '继续刷新',
        confirmVariant: 'danger',
      }))
    ) {
      return
    }
    await load(workspace.value.exam_id, true)
    notice.value = '已重新读取最新本地修订与官方基线。'
    if (sourceView.value === 'draft') void refreshPreview()
  }

  function goBack() {
    void router.push('/')
  }

  const publishModalOpen = ref(false)
  const publishLoading = ref(false)
  const publishSubmitting = ref(false)
  const publishPreview = ref<PatchPublishPreview | null>(null)
  const selectedExamPatchParts = ref<Part[]>([])
  const selectedAnswerPatchParts = ref<Part[]>([])
  const publishNote = ref('')
  const alsoSubmitToReview = ref(false)
  const publishError = ref('')

  async function openPublishPatchModal() {
    if (!workspace.value) return
    if (dirty.value) {
      const ok = await save()
      if (!ok) return
    }
    publishModalOpen.value = true
    publishLoading.value = true
    publishError.value = ''
    publishNote.value = ''
    alsoSubmitToReview.value = false
    try {
      const data = await communityApi.getPatchPublishPreview(workspace.value.exam_id)
      publishPreview.value = data
      selectedExamPatchParts.value = data.exam_parts.filter(p => !p.already_submitted).map(p => p.part)
      selectedAnswerPatchParts.value = data.answer_parts.filter(p => !p.already_submitted).map(p => p.part)
    } catch (e) {
      publishError.value = (e as Error).message
    } finally {
      publishLoading.value = false
    }
  }

  function closePublishPatchModal() {
    publishModalOpen.value = false
    publishError.value = ''
  }

  function toggleExamPatchPart(part: Part) {
    selectedExamPatchParts.value = selectedExamPatchParts.value.includes(part)
      ? selectedExamPatchParts.value.filter(p => p !== part)
      : [...selectedExamPatchParts.value, part]
  }

  function toggleAnswerPatchPart(part: Part) {
    selectedAnswerPatchParts.value = selectedAnswerPatchParts.value.includes(part)
      ? selectedAnswerPatchParts.value.filter(p => p !== part)
      : [...selectedAnswerPatchParts.value, part]
  }

  async function submitPublishPatches() {
    if (!workspace.value || publishSubmitting.value) return
    if (!selectedExamPatchParts.value.length && !selectedAnswerPatchParts.value.length) {
      publishError.value = '请至少勾选一个要发布的题目类型。'
      return
    }
    publishSubmitting.value = true
    publishError.value = ''
    try {
      const res = await communityApi.publishExamPatches(workspace.value.exam_id, {
        exam_parts: selectedExamPatchParts.value,
        answer_parts: selectedAnswerPatchParts.value,
        note: publishNote.value.trim(),
        also_submit: alsoSubmitToReview.value,
      })
      publishModalOpen.value = false
      const ids = res.items.map(i => i.patch_id).join('、')
      const suffix = res.also_submit
        ? '，并已同步提交至「投稿贡献」审核队列。'
        : '，同步社区索引后即可在「社区补丁」查看。'
      showSuccess('社区补丁已发布', `已发布 ${res.count} 份社区补丁（${ids}）${suffix}`)
    } catch (e) {
      publishError.value = (e as Error).message
    } finally {
      publishSubmitting.value = false
    }
  }

  async function goSubmitPatch() {
    await openPublishPatchModal()
  }

  function toggleRegionExtract() {
    if (regionExtract.active) {
      regionExtract.close()
      return
    }
    if (leftMode.value === 'pdf_feedback') closePdfFeedback()
    regionExtract.open()
    showPdf()
    showSource.value = true
  }

  function applyRegionReplace() {
    if (!draft.value || !regionExtract.result?.data) return
    const part = activePart.value
    putPart(draft.value, part, deepClone(regionExtract.result.data as unknown as JsonValue))
    regionExtract.close()
    tab.value = 'edit'
    selectReviewSlide(0)
    notice.value = `已用截图提取结果替换「${partNames[part]}」板块，核对无误后请点击「保存修订」`
  }

  function applyRegionAppend() {
    if (!draft.value || !regionExtract.result) return
    const addition = (regionExtract.result.markdown || regionExtract.result.raw_text).trim()
    if (!addition) return
    const current = markdownText.value.trimEnd()
    updateMarkdown(current ? `${current}\n\n${addition}` : addition)
    regionExtract.close()
    tab.value = 'edit'
    selectReviewSlide(0)
    notice.value = `已将截图提取内容追加到「${partNames[activePart.value]}」正文末尾，核对无误后请点击「保存修订」`
  }

  function jumpToEditPart(p: Part) {
    activePart.value = p
    tab.value = 'edit'
    selectReviewSlide(0)
  }

  watch(
    () => route.params.examId,
    nextId => {
      const id = String(nextId || '')
      if (id && id !== workspace.value?.exam_id) {
        regionExtract.close()
        cancelPdfFeedback()
        void load(id, false)
      }
    },
    { immediate: true },
  )

  onActivated(() => {
    const id = String(route.params.examId || '')
    if (id && !dirty.value) {
      void load(id, id === workspace.value?.exam_id)
    }
  })

  watch(activePart, async () => {
    await nextTick()
    document.querySelectorAll('.override-carousel-slide').forEach(el => {
      el.scrollTop = 0
    })
  })

  onBeforeRouteLeave(async () => {
    if (!dirty.value && !answerOverride.dirty) return true
    return await showConfirm({
      title: '离开页面确认',
      message: '当前有未保存的本地修订（正文或答案），离开将丢失未保存编辑，是否继续？',
      tone: 'warn',
      confirmText: '继续离开',
      cancelText: '留在此页',
      confirmVariant: 'danger',
    })
  })

  return {
    workspace,
    draft,
    note,
    activePart,
    tab,
    switchTab,
    isPartView,
    reviewSlide,
    reviewSlides,
    loading,
    saving,
    busy,
    mediaBusy,
    error,
    notice,
    showSource,
    sourceUrl,
    answerPdfUrl,
    audioUrl,
    listeningEffectiveData,
    sourceView,
    preview,
    previewLoading,
    previewError,
    markdownEditor,
    markdownText,
    markdownAnalysis,
    updateMarkdown,
    dirty,
    dirtyParts,
    formatIssues,
    structureIssues,
    partIssues,
    partStatuses,
    livePartDiffs,
    activePartDiff,
    partNames,
    partOrder,
    displayValue,
    selectReviewSlide,
    navigateReviewSlides,
    focusIssue,
    checkStructure,
    save,
    discardUnsaved,
    revert,
    reload,
    goBack,
    goSubmitPatch,
    publishModalOpen,
    publishLoading,
    publishSubmitting,
    publishPreview,
    selectedExamPatchParts,
    selectedAnswerPatchParts,
    publishNote,
    alsoSubmitToReview,
    publishError,
    openPublishPatchModal,
    closePublishPatchModal,
    toggleExamPatchPart,
    toggleAnswerPatchPart,
    submitPublishPatches,
    jumpToEditPart,
    regionExtract,
    toggleRegionExtract,
    applyRegionReplace,
    applyRegionAppend,
    contentFeedback,
    toggleContentFeedback,
    closeContentFeedback,
    cancelContentFeedback,
    showFeedback,
    partPatches,
    showPatches,
    closePatches,
    showAnswerPatches,
    closeAnswerPatches,
    handleEditorTextSelect,
    leftMode,
    pdfFeedback,
    togglePdfFeedback,
    openPdfFeedback,
    closePdfFeedback,
    cancelPdfFeedback,
    pdfCaptureMode,
    pdfCaptureRegions,
    handlePdfAddRegion,
    handlePdfRemoveRegion,
    answerOverride,
    answerSelection,
    toggleAnswerFeedback,
    handleAnswerTextSelect,
    audioCurrentTime,
    toggleAudioFeedback,
    toggleMetadataFeedback,
    uploadLocalMedia,
    revertLocalMedia,
    showPdf,
    showDraft,
    refreshPreview,
    navigateSource,
  }
}
