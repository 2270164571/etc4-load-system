<script setup lang="ts">
import { ref, computed, watch, onMounted, useId } from 'vue'
import { RouterLink } from 'vue-router'
import type { Part } from '../../../../../api/types'
import type { FeedbackSubtypeDef, MyFeedbackItem, SimilarFeedback } from '../../../../../api/community-types'
import { communityApi } from '../../../../../api/modules/community'
import { showError, showSuccess } from '../../../../../composables/useFeedbackPopup'
import type { AnswerTextSelection } from '../composables/answer-markdown'
import { partNames, partOrder } from '../composables/editor-data'
import Icon from '../../../../../components/Icon.vue'
import '../styles/content-feedback.css'

const FALLBACK_ANSWER_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'ANSWER_INCORRECT', label: '参考答案错误', description: '客观题选项错误、范文或参考译文明显有误', require_note: false },
  { code: 'ANSWER_EXPLANATION_DEFECT', label: '解析缺失或有误', description: '缺少解析、解析逻辑错误或与题目不符', require_note: false },
  { code: 'ANSWER_MAPPING_ERROR', label: '题号与答案错位', description: '答案整体串行、题号与对应答案不匹配', require_note: false },
  { code: 'ANSWER_FORMAT', label: '答案排版格式异常', description: '结构化显示错乱、换行/分段异常或乱码', require_note: false },
  { code: 'ANSWER_OTHER', label: '其他答案问题', description: '以上未涵盖的结构化答案问题', require_note: true },
]

const FALLBACK_APDF_SUBTYPES: FeedbackSubtypeDef[] = [
  { code: 'ANSWER_PDF_MISSING_PAGE', label: '缺页或内容残缺', description: '缺少部分答案页或解析内容被裁切', require_note: false },
  { code: 'ANSWER_PDF_LOW_QUALITY', label: '扫描模糊 / 不可辨认', description: '分辨率过低、遮挡或重影难以阅读', require_note: false },
  { code: 'ANSWER_PDF_PAGE_ORDER', label: '页面顺序错乱或倒置', description: '页码错乱、方向倒置或混入无关页', require_note: false },
  { code: 'ANSWER_PDF_MISMATCH', label: '文件与目标试卷不匹配', description: '答案 PDF 对应年份/级别/套号与当前试卷不一致', require_note: false },
  { code: 'ANSWER_PDF_CORRUPTED', label: '文件损坏 / 无法打开', description: 'PDF 无法渲染或解析报错', require_note: false },
  { code: 'ANSWER_PDF_OTHER', label: '其他答案 PDF 问题', description: '以上未涵盖的答案 PDF 问题', require_note: true },
]

const props = defineProps<{
  examId: string
  examTitle: string
  examVersion: string
  hasAnswerPdf: boolean
  activePart: Part
  selection: AnswerTextSelection | null
}>()

const emit = defineEmits<{ cancel: []; close: [] }>()

const uid = useId()
const partId = `${uid}-part`
const qId = `${uid}-q`
const origId = `${uid}-orig`
const suggestId = `${uid}-suggest`
const descId = `${uid}-desc`
const apdfToggleId = `${uid}-apdf-toggle`
const apdfPageId = `${uid}-apdf-page`
const apdfDescId = `${uid}-apdf-desc`

const subtypes = ref<FeedbackSubtypeDef[]>(FALLBACK_ANSWER_SUBTYPES)
const apdfSubtypes = ref<FeedbackSubtypeDef[]>(FALLBACK_APDF_SUBTYPES)
const similar = ref<SimilarFeedback[]>([])

const partKey = ref<Part>(props.activePart)
const subtypeCode = ref('ANSWER_INCORRECT')
const questionNo = ref('')
const originalText = ref('')
const suggestedText = ref('')
const description = ref('')
const selectionAnchor = ref('')
const capturePulse = ref(false)

const includeAnswerPdf = ref(false)
const apdfSubtypeCode = ref('ANSWER_PDF_MISSING_PAGE')
const apdfPageNumber = ref<number | null>(null)
const apdfDescription = ref('')

const touched = ref({ answer: false, pdf: false })
const busy = ref(false)
const error = ref('')
const notice = ref('')
const submittedTickets = ref<MyFeedbackItem[]>([])
const partialAnswerTicket = ref<MyFeedbackItem | null>(null)

watch(error, msg => {
  if (!msg) return
  showError('答案报错提示', msg)
  error.value = ''
})

watch(notice, msg => {
  if (!msg) return
  if (!submittedTickets.value.length) showSuccess('操作提示', msg)
  notice.value = ''
})

const activeSubtype = computed(() => subtypes.value.find(s => s.code === subtypeCode.value) || subtypes.value[0])
const activeApdfSubtype = computed(() => apdfSubtypes.value.find(s => s.code === apdfSubtypeCode.value) || apdfSubtypes.value[0])
const requiresDescription = computed(() => Boolean(activeSubtype.value?.require_note))
const requiresPdfDescription = computed(() => Boolean(activeApdfSubtype.value?.require_note))

const answerValidationError = computed(() => {
  if (partialAnswerTicket.value) return ''
  if (!subtypeCode.value) return '请选择答案问题分类'
  if (requiresDescription.value && !description.value.trim()) {
    return `选择「${activeSubtype.value?.label || '其他答案问题'}」时必须填写补充说明`
  }
  if (!suggestedText.value.trim() && !description.value.trim()) {
    return '请填写「建议改为」或「补充说明」（至少填写一项）'
  }
  return ''
})

const pdfValidationError = computed(() => {
  if (!includeAnswerPdf.value) return ''
  if (!apdfSubtypeCode.value) return '请选择答案 PDF 问题分类'
  if (apdfPageNumber.value !== null && (!Number.isInteger(apdfPageNumber.value) || apdfPageNumber.value < 1)) {
    return '出错页码须为大于等于 1 的整数'
  }
  if (requiresPdfDescription.value && !apdfDescription.value.trim()) {
    return `选择「${activeApdfSubtype.value?.label || '其他答案 PDF 问题'}」时必须填写补充说明`
  }
  return ''
})

const canSubmit = computed(() => !busy.value && !answerValidationError.value && !pdfValidationError.value)

async function loadMeta() {
  try {
    const tax = await communityApi.feedbackTaxonomy()
    if (tax.categories?.answer?.subtypes?.length) subtypes.value = tax.categories.answer.subtypes
    if (tax.categories?.answer_pdf?.subtypes?.length) apdfSubtypes.value = tax.categories.answer_pdf.subtypes
  } catch { /* fallback */ }
}

async function loadSimilar() {
  if (!props.examId) return
  try {
    const res = await communityApi.similarFeedback(props.examId, 'answer', partKey.value)
    similar.value = res.items
  } catch {
    similar.value = []
  }
}

async function upvote(ticketId: string) {
  error.value = ''; notice.value = ''
  try {
    const res = await communityApi.upvoteFeedback(ticketId)
    notice.value = res.message
    await loadSimilar()
  } catch (e) {
    error.value = (e as Error).message
  }
}

function resetForm(keepPart = true) {
  if (!keepPart) partKey.value = props.activePart
  subtypeCode.value = subtypes.value[0]?.code || 'ANSWER_INCORRECT'
  questionNo.value = ''
  originalText.value = ''
  suggestedText.value = ''
  description.value = ''
  selectionAnchor.value = ''
  includeAnswerPdf.value = false
  apdfSubtypeCode.value = apdfSubtypes.value[0]?.code || 'ANSWER_PDF_MISSING_PAGE'
  apdfPageNumber.value = null
  apdfDescription.value = ''
  touched.value = { answer: false, pdf: false }
  error.value = ''
  notice.value = ''
  submittedTickets.value = []
  partialAnswerTicket.value = null
}

function handleCancel() {
  resetForm(false)
  emit('cancel')
}

async function submit() {
  touched.value = { answer: true, pdf: includeAnswerPdf.value }
  const vErr = answerValidationError.value || pdfValidationError.value
  if (vErr) { error.value = vErr; return }
  busy.value = true; error.value = ''; notice.value = ''
  try {
    let ansTicket = partialAnswerTicket.value
    if (!ansTicket) {
      const details: Record<string, unknown> = {
        part_key: partKey.value,
        description: description.value.trim(),
      }
      if (questionNo.value.trim()) details.question_no = questionNo.value.trim()
      if (originalText.value.trim()) details.original_text = originalText.value.trim()
      if (suggestedText.value.trim()) details.suggested_text = suggestedText.value.trim()
      ansTicket = await communityApi.submitFeedback({
        exam_id: props.examId,
        category: 'answer',
        subtype_code: subtypeCode.value,
        details,
      })
      partialAnswerTicket.value = ansTicket
    }
    const tickets: MyFeedbackItem[] = [ansTicket]
    if (includeAnswerPdf.value) {
      const linkNote = `关联答案报错：${ansTicket.id}（${partNames[partKey.value]}）`
      const rawPdfDesc = apdfDescription.value.trim()
      const pdfDetails: Record<string, unknown> = {
        description: rawPdfDesc ? `${rawPdfDesc}\n${linkNote}` : `由答案报错同步上报（${linkNote}）`,
      }
      if (apdfPageNumber.value && apdfPageNumber.value >= 1) pdfDetails.page_number = apdfPageNumber.value
      try {
        const pdfTicket = await communityApi.submitFeedback({
          exam_id: props.examId,
          category: 'answer_pdf',
          subtype_code: apdfSubtypeCode.value,
          details: pdfDetails,
        })
        tickets.push(pdfTicket)
      } catch (pdfErr) {
        error.value = `答案报错已提交（${ansTicket.id}），但答案 PDF 报错失败：${(pdfErr as Error).message}。点击「补发答案 PDF 报错」重试。`
        return
      }
    }
    submittedTickets.value = tickets
    partialAnswerTicket.value = null
    notice.value = tickets.length === 2 ? `已同时提交 2 条工单（${tickets[0].id}、${tickets[1].id}）` : `已提交答案报错工单（${tickets[0].id}）`
    originalText.value = ''; suggestedText.value = ''; description.value = ''; questionNo.value = ''; selectionAnchor.value = ''
    includeAnswerPdf.value = false; apdfPageNumber.value = null; apdfDescription.value = ''
    touched.value = { answer: false, pdf: false }
    void loadSimilar()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

watch(() => props.activePart, nextPart => {
  if (!originalText.value.trim()) partKey.value = nextPart
})

watch(() => props.selection, sel => {
  if (!sel) return
  partKey.value = sel.part
  originalText.value = sel.text
  if (sel.questionNo) questionNo.value = sel.questionNo
  selectionAnchor.value = `${sel.unitTitle} · 第 ${sel.lineStart}${sel.lineEnd !== sel.lineStart ? `–${sel.lineEnd}` : ''} 行`
  submittedTickets.value = []
  error.value = ''
  notice.value = `已定位答案报错片段（${selectionAnchor.value}）`
  capturePulse.value = true
  setTimeout(() => { capturePulse.value = false }, 900)
})

watch([() => props.examId, partKey], () => { void loadSimilar() })
onMounted(() => { void loadMeta(); void loadSimilar() })
</script>

<template>
  <section class="cfp-shell" aria-label="答案与解析报错表单">
    <div class="cfp-body">
      <div class="cfp-context">
        <div class="cfp-context-main">
          <div class="cfp-context-pills">
            <span class="cfp-category-pill"><Icon name="flag" />结构化答案报错</span>
            <span v-if="includeAnswerPdf" class="cfp-category-pill cfp-category-pill--pdf"><Icon name="file" />+ 答案 PDF 报错</span>
          </div>
          <span class="cfp-version-pill">{{ examVersion }}</span>
        </div>
        <p class="cfp-context-title">{{ examTitle }}</p>
      </div>

      <div v-if="submittedTickets.length" class="cfp-success-card" role="status">
        <div class="cfp-success-head">
          <span class="cfp-success-icon"><Icon name="check" /></span>
          <div>
            <strong>{{ submittedTickets.length === 2 ? '已同步提交 2 条报错工单' : '答案报错工单已提交' }}</strong>
            <div class="cfp-ticket-list">
              <p v-for="t in submittedTickets" :key="t.id">
                <span class="cfp-ticket-cat">{{ t.category_label }}</span>
                <code>{{ t.id }}</code>
                <span>{{ t.subtype }}</span>
              </p>
            </div>
          </div>
        </div>
        <div class="cfp-success-actions">
          <button type="button" class="primary-button" @click="resetForm(true)">继续上报另一处</button>
          <RouterLink class="secondary-button" to="/feedback">前往「我的报错」</RouterLink>
          <button type="button" class="text-button" @click="emit('close')">返回答案对照</button>
        </div>
      </div>

      <div v-if="similar.length" class="cfp-similar">
        <div class="cfp-similar-head"><Icon name="alert" /><strong>该模块已有 {{ similar.length }} 条待处理答案报错，可直接附议</strong></div>
        <div class="cfp-similar-list">
          <div v-for="item in similar" :key="item.id" class="cfp-similar-row">
            <div class="cfp-similar-copy">
              <span class="cfp-similar-sub">{{ item.subtype }}<template v-if="item.question_no"> · 第 {{ item.question_no }} 题</template></span>
              <p>{{ item.summary || item.id }}</p>
            </div>
            <button type="button" class="secondary-button cfp-upvote-btn" :disabled="item.upvoted_by_me || busy" @click="upvote(item.id)">
              {{ item.upvoted_by_me ? `已附议 (${item.upvotes})` : `+1 附议 (${item.upvotes})` }}
            </button>
          </div>
        </div>
      </div>

      <form class="cfp-form" @submit.prevent="submit">
        <fieldset class="cfp-section" :disabled="Boolean(partialAnswerTicket)">
          <legend class="cfp-section-title">1. 报错位置</legend>
          <div class="cfp-grid-2">
            <div class="cfp-field">
              <label :for="partId">所属模块</label>
              <select :id="partId" v-model="partKey">
                <option v-for="p in partOrder" :key="p" :value="p">{{ partNames[p] }}</option>
              </select>
            </div>
            <div class="cfp-field">
              <label :for="qId">题号<span class="cfp-opt">选填</span></label>
              <input :id="qId" v-model="questionNo" placeholder="如：47（划词可自动识别）" maxlength="20" />
            </div>
          </div>

          <div class="cfp-capture-card" :class="{ 'is-filled': Boolean(originalText.trim()), 'is-pulsing': capturePulse }">
            <div class="cfp-capture-head">
              <label :for="origId"><Icon name="edit" /><span>出错答案/解析片段</span></label>
              <div class="cfp-capture-meta">
                <span v-if="selectionAnchor" class="cfp-anchor-pill">{{ selectionAnchor }}</span>
                <span v-else class="cfp-capture-hint">在左侧答案 Markdown 拖选文字自动填入</span>
                <button v-if="originalText" type="button" class="text-button" @click="originalText = ''; selectionAnchor = ''">清空</button>
              </div>
            </div>
            <textarea :id="origId" v-model="originalText" rows="3" maxlength="600" placeholder="可在左侧答案 Markdown 编辑器中用鼠标拖选错误片段，或在此手动粘贴…" />
          </div>
        </fieldset>

        <fieldset class="cfp-section" :disabled="Boolean(partialAnswerTicket)">
          <legend class="cfp-section-title">2. 答案问题分类<span class="cfp-req">必选</span></legend>
          <div class="cfp-subtype-grid" role="radiogroup" aria-label="答案问题分类">
            <button
              v-for="sub in subtypes"
              :key="sub.code"
              type="button"
              role="radio"
              class="cfp-subtype-chip"
              :class="{ active: subtypeCode === sub.code }"
              :aria-checked="subtypeCode === sub.code"
              @click="subtypeCode = sub.code"
            >
              <span class="cfp-radio-dot" aria-hidden="true"></span>
              <span class="cfp-subtype-label">{{ sub.label }}</span>
            </button>
          </div>
          <p v-if="activeSubtype" class="cfp-subtype-desc">{{ activeSubtype.description }}</p>
        </fieldset>

        <fieldset class="cfp-section" :disabled="Boolean(partialAnswerTicket)">
          <legend class="cfp-section-title">3. 修改建议与说明</legend>
          <div class="cfp-field">
            <label :for="suggestId">建议改为<span class="cfp-opt">{{ requiresDescription ? '选填' : '与补充说明至少填一项' }}</span></label>
            <textarea :id="suggestId" v-model="suggestedText" rows="2" placeholder="填写正确的选项、范文、译文或解析内容" @blur="touched.answer = true" />
          </div>
          <div class="cfp-field">
            <label :for="descId">补充说明<span v-if="requiresDescription" class="cfp-req">必填</span><span v-else class="cfp-opt">与建议改为至少填一项</span></label>
            <textarea :id="descId" v-model="description" rows="3" placeholder="说明错误原因或参考依据" @blur="touched.answer = true" />
          </div>
          <p v-if="touched.answer && answerValidationError" class="cfp-inline-validation" role="alert"><Icon name="alert" /><span>{{ answerValidationError }}</span></p>
        </fieldset>

        <fieldset class="cfp-section cfp-pdf-section" :class="{ 'is-open': includeAnswerPdf }">
          <label :for="apdfToggleId" class="cfp-pdf-toggle">
            <input :id="apdfToggleId" v-model="includeAnswerPdf" type="checkbox" :disabled="busy || Boolean(partialAnswerTicket)" />
            <span class="cfp-pdf-toggle-copy">
              <strong>答案 PDF 是否同时出错？</strong>
              <small>勾选后将在提交时同步发出 1 条「答案 PDF 文件」报错工单</small>
            </span>
          </label>
          <div v-if="includeAnswerPdf" class="cfp-pdf-panel">
            <p v-if="!hasAnswerPdf" class="cfp-pdf-note">当前试卷尚未挂载答案 PDF，仍可提交答案 PDF 报错。</p>
            <div class="cfp-subtype-grid" role="radiogroup" aria-label="答案 PDF 问题分类">
              <button
                v-for="sub in apdfSubtypes"
                :key="sub.code"
                type="button"
                role="radio"
                class="cfp-subtype-chip"
                :class="{ active: apdfSubtypeCode === sub.code }"
                :aria-checked="apdfSubtypeCode === sub.code"
                @click="apdfSubtypeCode = sub.code"
              >
                <span class="cfp-radio-dot" aria-hidden="true"></span>
                <span class="cfp-subtype-label">{{ sub.label }}</span>
              </button>
            </div>
            <div class="cfp-field">
              <label :for="apdfPageId">出错页码<span class="cfp-opt">选填</span></label>
              <input :id="apdfPageId" v-model.number="apdfPageNumber" type="number" min="1" placeholder="如：2" @blur="touched.pdf = true" />
            </div>
            <div class="cfp-field">
              <label :for="apdfDescId">答案 PDF 补充说明<span v-if="requiresPdfDescription" class="cfp-req">必填</span><span v-else class="cfp-opt">选填</span></label>
              <textarea :id="apdfDescId" v-model="apdfDescription" rows="2" placeholder="描述答案 PDF 的缺页、模糊或错位情况" @blur="touched.pdf = true" />
            </div>
            <p v-if="touched.pdf && pdfValidationError" class="cfp-inline-validation" role="alert"><Icon name="alert" /><span>{{ pdfValidationError }}</span></p>
          </div>
        </fieldset>
      </form>
    </div>

    <footer class="cfp-footer">
      <div class="cfp-footer-actions">
        <button type="button" class="secondary-button cfp-cancel-btn" :disabled="busy" @click="handleCancel"><Icon name="close" />取消报错</button>
        <button type="button" class="primary-button cfp-submit-btn" :disabled="!canSubmit" @click="submit">
          <span v-if="busy" class="spinner cfp-spinner"></span>
          <Icon v-else name="flag" />
          {{ busy ? '正在提交…' : partialAnswerTicket ? '补发答案 PDF 报错' : includeAnswerPdf ? '提交 2 条报错' : '提交答案报错' }}
        </button>
      </div>
    </footer>
  </section>
</template>
