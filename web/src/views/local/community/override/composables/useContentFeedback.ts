import { ref, computed, watch } from 'vue'
import type { Part } from '../../../../../api/types'
import type { FeedbackSubtypeDef, FeedbackTaxonomy, MyFeedbackItem, SimilarFeedback } from '../../../../../api/community-types'
import { communityApi } from '../../../../../api/modules/community'
import { showError, showSuccess } from '../../../../../composables/useFeedbackPopup'
import type { EditorTextSelection } from '../components/MarkdownEditor'
import { partNames, partOrder } from './editor-data'

const FALLBACK_CONTENT_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'CONTENT_TYPO_OCR', label: '文字错漏 / OCR 识别错误', description: '拼写错误、多字漏字、标点错误、乱码或 OCR 误识', require_note: false },
  { code: 'CONTENT_MISSING', label: '题目 / 段落缺失', description: '缺少整题、选项、文章段落或写作/翻译题干', require_note: false },
  { code: 'CONTENT_ORDER_MISMATCH', label: '题号 / 选项错位', description: '题号跳号/重复、选项 ABCD 错位、题目归错板块', require_note: false },
  { code: 'CONTENT_FORMAT', label: '排版与格式异常', description: '换行错乱、下划线/空格位丢失、词库/表格结构错位', require_note: false },
  { code: 'CONTENT_OTHER', label: '其他正文问题', description: '以上未涵盖的正文类问题', require_note: true },
]

const FALLBACK_PDF_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'EXAM_PDF_MISSING_PAGE', label: '缺页或内容残缺', description: '缺少部分页面或边缘裁切导致文字不全', require_note: false },
  { code: 'EXAM_PDF_LOW_QUALITY', label: '扫描模糊 / 不可辨认', description: '分辨率过低、阴影遮挡、污渍或重影难以阅读', require_note: false },
  { code: 'EXAM_PDF_PAGE_ORDER', label: '页面顺序错乱或倒置', description: '页码颠倒、页面旋转方向错误或混入多余页', require_note: false },
  { code: 'EXAM_PDF_MISMATCH', label: '文件与目标试卷不匹配', description: '年份、月份、级别或套号与当前试卷不一致', require_note: false },
  { code: 'EXAM_PDF_CORRUPTED', label: '文件损坏 / 无法打开', description: 'PDF 无法渲染、白屏或解析报错', require_note: false },
  { code: 'EXAM_PDF_OTHER', label: '其他原卷 PDF 问题', description: '以上未涵盖的原卷 PDF 问题', require_note: true },
]

export function useContentFeedback(getExamId: () => string | null, getActivePart: () => Part) {
  const taxonomy = ref<FeedbackTaxonomy | null>(null)
  const taxonomyLoaded = ref(false)
  const similar = ref<SimilarFeedback[]>([])
  const loadingSimilar = ref(false)

  const partKey = ref<Part>('writing')
  const subtypeCode = ref('CONTENT_TYPO_OCR')
  const questionNo = ref('')
  const originalText = ref('')
  const suggestedText = ref('')
  const description = ref('')
  const selectionAnchor = ref('')
  const capturePulse = ref(false)

  const includePdfIssue = ref(false)
  const pdfSubtypeCode = ref('EXAM_PDF_MISSING_PAGE')
  const pdfPageNumber = ref<number | null>(null)
  const pdfDescription = ref('')

  const touched = ref({ content: false, pdf: false })
  const busy = ref(false)
  const error = ref('')
  const notice = ref('')
  const submittedTickets = ref<MyFeedbackItem[]>([])
  const partialContentTicket = ref<MyFeedbackItem | null>(null)

  let pulseTimer: ReturnType<typeof setTimeout> | undefined
  let similarSeq = 0

  watch(error, msg => {
    if (!msg) return
    showError('报错提交提示', msg)
    error.value = ''
  })

  watch(notice, msg => {
    if (!msg) return
    if (!submittedTickets.value.length) showSuccess('操作提示', msg)
    notice.value = ''
  })

  const subtypes = computed<FeedbackSubtypeDef[]>(() => {
    const remote = taxonomy.value?.categories?.content?.subtypes
    return remote?.length ? remote : FALLBACK_CONTENT_SUBTYPES
  })

  const activeSubtype = computed<FeedbackSubtypeDef | undefined>(() =>
    subtypes.value.find(s => s.code === subtypeCode.value) || subtypes.value[0],
  )

  const pdfSubtypes = computed<FeedbackSubtypeDef[]>(() => {
    const remote = taxonomy.value?.categories?.exam_pdf?.subtypes
    return remote?.length ? remote : FALLBACK_PDF_SUBTYPES
  })

  const activePdfSubtype = computed<FeedbackSubtypeDef | undefined>(() =>
    pdfSubtypes.value.find(s => s.code === pdfSubtypeCode.value) || pdfSubtypes.value[0],
  )

  const partOptions = computed(() =>
    partOrder.map(key => ({
      key,
      label: taxonomy.value?.part_labels?.[key] || partNames[key],
    })),
  )

  const requiresDescription = computed(() => Boolean(activeSubtype.value?.require_note))
  const requiresPdfDescription = computed(() => Boolean(activePdfSubtype.value?.require_note))

  const contentValidationError = computed(() => {
    if (partialContentTicket.value) return ''
    if (!partKey.value) return '请选择具体文章模块'
    if (!subtypeCode.value) return '请选择正文问题类型'
    if (requiresDescription.value && !description.value.trim()) {
      return `选择「${activeSubtype.value?.label || '其他正文问题'}」时必须填写补充说明`
    }
    if (!suggestedText.value.trim() && !description.value.trim()) {
      return '请填写「建议改为」或「补充说明」（至少填写一项）'
    }
    return ''
  })

  const pdfValidationError = computed(() => {
    if (!includePdfIssue.value) return ''
    if (!pdfSubtypeCode.value) return '请选择原卷 PDF 问题分类'
    if (pdfPageNumber.value !== null && (!Number.isInteger(pdfPageNumber.value) || pdfPageNumber.value < 1)) {
      return '出错页码须为大于等于 1 的整数'
    }
    if (requiresPdfDescription.value && !pdfDescription.value.trim()) {
      return `选择「${activePdfSubtype.value?.label || '其他原卷 PDF 问题'}」时必须填写 PDF 补充说明`
    }
    return ''
  })

  const validationError = computed(() => contentValidationError.value || pdfValidationError.value)

  const canSubmit = computed(() => !busy.value && Boolean(getExamId()) && !validationError.value)

  async function ensureTaxonomy() {
    if (taxonomyLoaded.value) return
    try {
      taxonomy.value = await communityApi.feedbackTaxonomy()
      taxonomyLoaded.value = true
      const subs = taxonomy.value?.categories?.content?.subtypes
      if (subs?.length && !subs.some(s => s.code === subtypeCode.value)) {
        subtypeCode.value = subs[0].code
      }
      const pSubs = taxonomy.value?.categories?.exam_pdf?.subtypes
      if (pSubs?.length && !pSubs.some(s => s.code === pdfSubtypeCode.value)) {
        pdfSubtypeCode.value = pSubs[0].code
      }
    } catch {
      /* Fallback taxonomy stays active */
    }
  }

  async function loadSimilar() {
    const examId = getExamId()
    if (!examId) {
      similar.value = []
      return
    }
    const seq = ++similarSeq
    loadingSimilar.value = true
    try {
      const res = await communityApi.similarFeedback(examId, 'content', partKey.value)
      if (seq === similarSeq) similar.value = res.items
    } catch {
      if (seq === similarSeq) similar.value = []
    } finally {
      if (seq === similarSeq) loadingSimilar.value = false
    }
  }

  function triggerCapturePulse() {
    if (pulseTimer) clearTimeout(pulseTimer)
    capturePulse.value = true
    pulseTimer = setTimeout(() => {
      capturePulse.value = false
    }, 900)
  }

  function initForCurrentPart(initialSelection?: EditorTextSelection | null) {
    partKey.value = getActivePart()
    error.value = ''
    notice.value = ''
    submittedTickets.value = []
    partialContentTicket.value = null
    touched.value = { content: false, pdf: false }
    if (initialSelection) {
      applySelection(initialSelection)
    }
    void ensureTaxonomy()
    void loadSimilar()
  }

  function applySelection(selection: EditorTextSelection) {
    partKey.value = selection.part
    originalText.value = selection.text.slice(0, 600)
    if (selection.questionNo) {
      questionNo.value = selection.questionNo
    }
    const lineSpan =
      selection.lineStart === selection.lineEnd
        ? `第 ${selection.lineStart} 行`
        : `第 ${selection.lineStart}–${selection.lineEnd} 行`
    selectionAnchor.value = [
      partNames[selection.part],
      lineSpan,
      selection.paragraphLabel || '',
    ]
      .filter(Boolean)
      .join(' · ')
    submittedTickets.value = []
    error.value = ''
    notice.value = `已定位报错片段（${selectionAnchor.value}）`
    triggerCapturePulse()
  }

  function clearSelection() {
    originalText.value = ''
    selectionAnchor.value = ''
    notice.value = ''
  }

  function resetForm(keepPart = true) {
    if (!keepPart) partKey.value = getActivePart()
    subtypeCode.value = subtypes.value[0]?.code || 'CONTENT_TYPO_OCR'
    questionNo.value = ''
    originalText.value = ''
    suggestedText.value = ''
    description.value = ''
    selectionAnchor.value = ''
    includePdfIssue.value = false
    pdfSubtypeCode.value = pdfSubtypes.value[0]?.code || 'EXAM_PDF_MISSING_PAGE'
    pdfPageNumber.value = null
    pdfDescription.value = ''
    touched.value = { content: false, pdf: false }
    error.value = ''
    notice.value = ''
    submittedTickets.value = []
    partialContentTicket.value = null
  }

  async function upvote(ticketId: string) {
    error.value = ''
    notice.value = ''
    try {
      const res = await communityApi.upvoteFeedback(ticketId)
      notice.value = res.message
      await loadSimilar()
    } catch (e) {
      error.value = (e as Error).message
    }
  }

  async function submit(): Promise<boolean> {
    touched.value = { content: true, pdf: includePdfIssue.value }
    const examId = getExamId()
    if (!examId) return false
    if (validationError.value) {
      error.value = validationError.value
      return false
    }
    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      let contentTicket = partialContentTicket.value
      if (!contentTicket) {
        const details: Record<string, unknown> = {
          part_key: partKey.value,
          description: description.value.trim(),
        }
        if (questionNo.value.trim()) details.question_no = questionNo.value.trim()
        if (originalText.value.trim()) details.original_text = originalText.value.trim()
        if (suggestedText.value.trim()) details.suggested_text = suggestedText.value.trim()

        contentTicket = await communityApi.submitFeedback({
          exam_id: examId,
          category: 'content',
          subtype_code: subtypeCode.value,
          details,
        })
        partialContentTicket.value = contentTicket
      }

      const tickets: MyFeedbackItem[] = [contentTicket]

      if (includePdfIssue.value) {
        const rawPdfDesc = pdfDescription.value.trim()
        const linkNote = `关联正文报错：${contentTicket.id}（${partNames[partKey.value]}）`
        const pdfDetails: Record<string, unknown> = {
          description: rawPdfDesc ? `${rawPdfDesc}\n${linkNote}` : `由正文报错同步上报（${linkNote}）`,
        }
        if (pdfPageNumber.value && pdfPageNumber.value >= 1) {
          pdfDetails.page_number = pdfPageNumber.value
        }
        try {
          const pdfTicket = await communityApi.submitFeedback({
            exam_id: examId,
            category: 'exam_pdf',
            subtype_code: pdfSubtypeCode.value,
            details: pdfDetails,
          })
          tickets.push(pdfTicket)
        } catch (pdfErr) {
          error.value = `正文报错已提交（${contentTicket.id}），但原卷 PDF 报错提交失败：${(pdfErr as Error).message}。请检查后点击「补发原卷 PDF 报错」（不会重复提交正文工单）。`
          return false
        }
      }

      submittedTickets.value = tickets
      partialContentTicket.value = null
      notice.value =
        tickets.length === 2
          ? `已同时提交 2 条报错工单（${tickets[0].id}、${tickets[1].id}）`
          : `已提交正文报错工单（${tickets[0].id}）`
      originalText.value = ''
      suggestedText.value = ''
      description.value = ''
      questionNo.value = ''
      selectionAnchor.value = ''
      includePdfIssue.value = false
      pdfPageNumber.value = null
      pdfDescription.value = ''
      touched.value = { content: false, pdf: false }
      void loadSimilar()
      return true
    } catch (e) {
      error.value = (e as Error).message
      return false
    } finally {
      busy.value = false
    }
  }

  watch(partKey, () => {
    void loadSimilar()
  })

  watch(getExamId, () => {
    resetForm(false)
    similar.value = []
  })

  return {
    partKey,
    partOptions,
    subtypeCode,
    subtypes,
    activeSubtype,
    questionNo,
    originalText,
    suggestedText,
    description,
    selectionAnchor,
    capturePulse,
    includePdfIssue,
    pdfSubtypeCode,
    pdfSubtypes,
    activePdfSubtype,
    pdfPageNumber,
    pdfDescription,
    similar,
    loadingSimilar,
    requiresDescription,
    requiresPdfDescription,
    touched,
    contentValidationError,
    pdfValidationError,
    validationError,
    canSubmit,
    busy,
    error,
    notice,
    submittedTickets,
    partialContentTicket,
    initForCurrentPart,
    applySelection,
    clearSelection,
    resetForm,
    upvote,
    submit,
  }
}
