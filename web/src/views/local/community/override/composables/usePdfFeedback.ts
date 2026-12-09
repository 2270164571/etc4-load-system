import { ref, computed, watch } from 'vue'
import { requestBlob, requestJson } from '../../../../../api/client'
import type { CropRegion } from '../../../../../api/types'
import type { FeedbackSubtypeDef, FeedbackTaxonomy, MyFeedbackItem, SimilarFeedback } from '../../../../../api/community-types'
import { communityApi } from '../../../../../api/modules/community'
import { showError, showSuccess } from '../../../../../composables/useFeedbackPopup'

export type PdfFeedbackKind = 'exam_pdf' | 'answer_pdf'

const FALLBACK_EXAM_PDF_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'EXAM_PDF_MISSING_PAGE', label: '缺页或内容残缺', description: '缺少部分页面或边缘裁切导致文字不全', require_note: false },
  { code: 'EXAM_PDF_LOW_QUALITY', label: '扫描模糊 / 不可辨认', description: '分辨率过低、阴影遮挡、污渍或重影难以阅读', require_note: false },
  { code: 'EXAM_PDF_PAGE_ORDER', label: '页面顺序错乱或倒置', description: '页码颠倒、页面旋转方向错误或混入多余页', require_note: false },
  { code: 'EXAM_PDF_MISMATCH', label: '文件与目标试卷不匹配', description: '年份、月份、级别或套号与当前试卷不一致', require_note: false },
  { code: 'EXAM_PDF_CORRUPTED', label: '文件损坏 / 无法打开', description: 'PDF 无法渲染、白屏或解析报错', require_note: false },
  { code: 'EXAM_PDF_OTHER', label: '其他原卷 PDF 问题', description: '以上未涵盖的原卷 PDF 问题', require_note: true },
]

const FALLBACK_ANSWER_PDF_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'ANSWER_PDF_MISSING_PAGE', label: '缺页或内容残缺', description: '缺少部分答案页或解析内容被裁切', require_note: false },
  { code: 'ANSWER_PDF_LOW_QUALITY', label: '扫描模糊 / 不可辨认', description: '分辨率过低、遮挡或重影难以阅读', require_note: false },
  { code: 'ANSWER_PDF_PAGE_ORDER', label: '页面顺序错乱或倒置', description: '页码错乱、方向倒置或混入无关页', require_note: false },
  { code: 'ANSWER_PDF_MISMATCH', label: '文件与目标试卷不匹配', description: '答案 PDF 对应年份/级别/套号与当前试卷不一致', require_note: false },
  { code: 'ANSWER_PDF_CORRUPTED', label: '文件损坏 / 无法打开', description: 'PDF 无法渲染或解析报错', require_note: false },
  { code: 'ANSWER_PDF_OTHER', label: '其他答案 PDF 问题', description: '以上未涵盖的答案 PDF 问题', require_note: true },
]

interface PdfPageMeta {
  number: number
  width: number
  height: number
}

export function usePdfFeedback(getExamId: () => string | null) {
  const taxonomy = ref<FeedbackTaxonomy | null>(null)
  const taxonomyLoaded = ref(false)
  const similar = ref<SimilarFeedback[]>([])
  const loadingSimilar = ref(false)

  const pdfKind = ref<PdfFeedbackKind>('exam_pdf')
  const subtypeCode = ref('EXAM_PDF_MISSING_PAGE')
  const pageNumber = ref<number | null>(null)
  const description = ref('')

  const captureRegions = ref<CropRegion[]>([])
  const screenshotId = ref<string | null>(null)
  const screenshotUrl = ref<string | null>(null)
  const capturing = ref(false)
  const capturePulse = ref(false)

  const touched = ref(false)
  const busy = ref(false)
  const error = ref('')
  const notice = ref('')
  const submittedTicket = ref<MyFeedbackItem | null>(null)

  let pulseTimer: ReturnType<typeof setTimeout> | undefined
  let similarSeq = 0
  let captureSeq = 0
  let cachedPagesKey = ''
  let cachedPages: PdfPageMeta[] = []

  watch(error, msg => {
    if (!msg) return
    showError('PDF 报错提示', msg)
    error.value = ''
  })

  watch(notice, msg => {
    if (!msg) return
    if (!submittedTicket.value) showSuccess('操作提示', msg)
    notice.value = ''
  })

  const kindLabel = computed(() => (pdfKind.value === 'answer_pdf' ? '答案 PDF' : '原卷 PDF'))

  const subtypes = computed<FeedbackSubtypeDef[]>(() => {
    const remote = taxonomy.value?.categories?.[pdfKind.value]?.subtypes
    if (remote?.length) return remote
    return pdfKind.value === 'answer_pdf' ? FALLBACK_ANSWER_PDF_SUBTYPES : FALLBACK_EXAM_PDF_SUBTYPES
  })

  const activeSubtype = computed<FeedbackSubtypeDef | undefined>(() =>
    subtypes.value.find(s => s.code === subtypeCode.value) || subtypes.value[0],
  )

  const requiresDescription = computed(() => Boolean(activeSubtype.value?.require_note))

  const validationError = computed(() => {
    if (!subtypeCode.value) return `请选择${kindLabel.value}问题分类`
    if (pageNumber.value !== null && (!Number.isInteger(pageNumber.value) || pageNumber.value < 1)) {
      return '出错页码须为大于等于 1 的整数'
    }
    if (requiresDescription.value && !description.value.trim()) {
      return `选择「${activeSubtype.value?.label || `其他${kindLabel.value}问题`}」时必须填写补充说明`
    }
    return ''
  })

  const canSubmit = computed(() => !busy.value && !capturing.value && Boolean(getExamId()) && !validationError.value)

  async function ensureTaxonomy() {
    if (taxonomyLoaded.value) return
    try {
      taxonomy.value = await communityApi.feedbackTaxonomy()
      taxonomyLoaded.value = true
      const remote = taxonomy.value?.categories?.[pdfKind.value]?.subtypes
      if (remote?.length && !remote.some(s => s.code === subtypeCode.value)) {
        subtypeCode.value = remote[0].code
      }
    } catch {
      /* Fallback taxonomy remains active */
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
      const res = await communityApi.similarFeedback(examId, pdfKind.value)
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

  function initForCurrentExam(kind: PdfFeedbackKind = 'exam_pdf') {
    if (pdfKind.value !== kind) {
      pdfKind.value = kind
      resetForm()
    } else {
      error.value = ''
      notice.value = ''
      submittedTicket.value = null
      touched.value = false
      if (!subtypes.value.some(s => s.code === subtypeCode.value)) {
        subtypeCode.value = subtypes.value[0]?.code || (kind === 'answer_pdf' ? 'ANSWER_PDF_MISSING_PAGE' : 'EXAM_PDF_MISSING_PAGE')
      }
    }
    void ensureTaxonomy()
    void loadSimilar()
  }

  function invalidatePageCache() {
    cachedPagesKey = ''
    cachedPages = []
  }

  async function getPdfPagesMeta(examId: string, kind: PdfFeedbackKind): Promise<PdfPageMeta[]> {
    const cacheKey = `${examId}:${kind}`
    if (cachedPagesKey === cacheKey && cachedPages.length) return cachedPages
    const base = kind === 'answer_pdf'
      ? `/api/exams/${encodeURIComponent(examId)}/answer-pdf`
      : `/api/exams/${encodeURIComponent(examId)}/source`
    const resp = await requestJson<{ pages?: PdfPageMeta[] }>(`${base}/info`, {
      fallbackError: `无法读取${kind === 'answer_pdf' ? '答案' : '原卷'} PDF 页码信息`,
    })
    cachedPagesKey = cacheKey
    cachedPages = resp.pages || []
    return cachedPages
  }

  async function captureRegion(region: CropRegion) {
    const examId = getExamId()
    if (!examId) return

    const kind = pdfKind.value
    captureRegions.value = [region]
    pageNumber.value = region.page
    submittedTicket.value = null
    error.value = ''
    notice.value = ''

    const seq = ++captureSeq
    capturing.value = true
    try {
      const base = kind === 'answer_pdf'
        ? `/api/exams/${encodeURIComponent(examId)}/answer-pdf`
        : `/api/exams/${encodeURIComponent(examId)}/source`
      const [pages, blob] = await Promise.all([
        getPdfPagesMeta(examId, kind),
        requestBlob(`${base}/pages/${region.page}`, { fallbackError: `读取第 ${region.page} 页图像失败` }),
      ])
      const bmp = await createImageBitmap(blob)
      let cropped: Blob | null = null
      try {
        const pageMeta = pages.find(p => p.number === region.page)
        const canvas = document.createElement('canvas')
        if (pageMeta && pageMeta.width > 0 && pageMeta.height > 0) {
          const sx = Math.max(0, Math.floor((region.bbox[0] / pageMeta.width) * bmp.width))
          const sy = Math.max(0, Math.floor((region.bbox[1] / pageMeta.height) * bmp.height))
          const sw = Math.max(20, Math.min(bmp.width - sx, Math.floor(((region.bbox[2] - region.bbox[0]) / pageMeta.width) * bmp.width)))
          const sh = Math.max(20, Math.min(bmp.height - sy, Math.floor(((region.bbox[3] - region.bbox[1]) / pageMeta.height) * bmp.height)))
          canvas.width = sw
          canvas.height = sh
          canvas.getContext('2d')?.drawImage(bmp, sx, sy, sw, sh, 0, 0, sw, sh)
        } else {
          canvas.width = bmp.width
          canvas.height = bmp.height
          canvas.getContext('2d')?.drawImage(bmp, 0, 0)
        }
        cropped = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'))
      } finally {
        bmp.close()
      }

      if (seq !== captureSeq) return
      if (!cropped) throw new Error('浏览器生成截图失败，请重试')

      const prefix = kind === 'answer_pdf' ? 'ans' : 'src'
      const uploaded = await communityApi.uploadScreenshot(cropped, `${examId}-${prefix}-p${region.page}.png`)
      if (seq !== captureSeq) return
      screenshotId.value = uploaded.attachment_id
      screenshotUrl.value = uploaded.url
      notice.value = `已框选第 ${region.page} 页问题位置并附带截图`
      triggerCapturePulse()
    } catch (e) {
      if (seq === captureSeq) {
        screenshotId.value = null
        screenshotUrl.value = null
        error.value = `位置截图生成失败：${(e as Error).message}`
      }
    } finally {
      if (seq === captureSeq) capturing.value = false
    }
  }

  function clearCapture() {
    captureSeq++
    capturing.value = false
    captureRegions.value = []
    screenshotId.value = null
    screenshotUrl.value = null
    notice.value = ''
  }

  function resetForm() {
    captureSeq++
    capturing.value = false
    subtypeCode.value = subtypes.value[0]?.code || (pdfKind.value === 'answer_pdf' ? 'ANSWER_PDF_MISSING_PAGE' : 'EXAM_PDF_MISSING_PAGE')
    pageNumber.value = null
    description.value = ''
    captureRegions.value = []
    screenshotId.value = null
    screenshotUrl.value = null
    touched.value = false
    error.value = ''
    notice.value = ''
    submittedTicket.value = null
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
    touched.value = true
    const examId = getExamId()
    if (!examId) return false
    if (capturing.value) {
      error.value = '正在生成截图，请稍候完成后再提交'
      return false
    }
    if (validationError.value) {
      error.value = validationError.value
      return false
    }

    busy.value = true
    error.value = ''
    notice.value = ''
    try {
      const details: Record<string, unknown> = {
        description: description.value.trim(),
      }
      if (pageNumber.value && pageNumber.value >= 1) {
        details.page_number = pageNumber.value
      }
      if (captureRegions.value[0]) {
        details.bbox = captureRegions.value[0].bbox
      }
      const created = await communityApi.submitFeedback({
        exam_id: examId,
        category: pdfKind.value,
        subtype_code: subtypeCode.value,
        details,
        screenshot_attachment_id: screenshotId.value,
      })
      submittedTicket.value = created
      notice.value = `已提交${kindLabel.value}报错工单（${created.id}）`
      pageNumber.value = null
      description.value = ''
      captureRegions.value = []
      screenshotId.value = null
      screenshotUrl.value = null
      touched.value = false
      void loadSimilar()
      return true
    } catch (e) {
      error.value = (e as Error).message
      return false
    } finally {
      busy.value = false
    }
  }

  watch(getExamId, () => {
    invalidatePageCache()
    resetForm()
    similar.value = []
  })

  return {
    pdfKind,
    kindLabel,
    subtypeCode,
    subtypes,
    activeSubtype,
    pageNumber,
    description,
    captureRegions,
    screenshotId,
    screenshotUrl,
    capturing,
    capturePulse,
    similar,
    loadingSimilar,
    requiresDescription,
    touched,
    validationError,
    canSubmit,
    busy,
    error,
    notice,
    submittedTicket,
    initForCurrentExam,
    invalidatePageCache,
    captureRegion,
    clearCapture,
    resetForm,
    upvote,
    submit,
  }
}
