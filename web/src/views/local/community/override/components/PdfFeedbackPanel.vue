<script setup lang="ts">
import { computed, useId } from 'vue'
import { RouterLink } from 'vue-router'
import type { CropRegion } from '../../../../../api/types'
import type { FeedbackSubtypeDef, MyFeedbackItem, SimilarFeedback } from '../../../../../api/community-types'
import Icon from '../../../../../components/Icon.vue'
import '../styles/content-feedback.css'

const props = defineProps<{
  pdfKind?: 'exam_pdf' | 'answer_pdf'
  examTitle: string
  examVersion: string
  hasExamPdf: boolean
  subtypeCode: string
  subtypes: FeedbackSubtypeDef[]
  activeSubtype?: FeedbackSubtypeDef
  pageNumber: number | null
  description: string
  captureRegions: CropRegion[]
  screenshotUrl: string | null
  capturing: boolean
  capturePulse: boolean
  similar: SimilarFeedback[]
  requiresDescription: boolean
  touched: boolean
  validationError: string
  canSubmit: boolean
  busy: boolean
  error: string
  notice: string
  submittedTicket: MyFeedbackItem | null
}>()

const emit = defineEmits<{
  'update:subtypeCode': [value: string]
  'update:pageNumber': [value: number | null]
  'update:description': [value: string]
  blur: []
  clearCapture: []
  openPdfPane: []
  upvote: [ticketId: string]
  submit: []
  reset: []
  cancel: []
  close: []
}>()

const uid = useId()
const pageId = `${uid}-page`
const descId = `${uid}-desc`

const pdfLabel = computed(() => (props.pdfKind === 'answer_pdf' ? '答案 PDF' : '原卷 PDF'))

const captureSummary = computed(() => {
  const region = props.captureRegions[0]
  if (!region) return ''
  const [x0, y0, x1, y1] = region.bbox
  const w = Math.max(0, Math.round(x1 - x0))
  const h = Math.max(0, Math.round(y1 - y0))
  return `第 ${region.page} 页 · ${w}×${h} pt`
})

function handlePageInput(event: Event) {
  const raw = (event.target as HTMLInputElement).value.trim()
  emit('update:pageNumber', raw ? Number(raw) : null)
}
</script>

<template>
  <section class="cfp-shell cfp-shell--left" :aria-label="`${pdfLabel} 报错表单`">
    <div class="cfp-left-bar">
      <div class="cfp-left-bar-title">
        <span class="cfp-category-pill cfp-category-pill--pdf"><Icon name="file" />{{ pdfLabel }} 报错</span>
        <span class="cfp-version-pill">{{ examVersion }}</span>
      </div>
      <button type="button" class="text-button" :disabled="busy" @click="emit('cancel')">取消报错</button>
    </div>

    <div class="cfp-body">
      <div class="cfp-context">
        <p class="cfp-context-title">{{ examTitle }}</p>
        <p class="cfp-context-sub">
          {{
            hasExamPdf
              ? `右侧${pdfLabel}已开启截图框选模式，直接拖拽即可标注出错位置并自动回填页码与截图。`
              : `当前试卷尚未挂载${pdfLabel}，仍可填写说明提交${pdfLabel}问题工单。`
          }}
        </p>
      </div>

      <div v-if="submittedTicket" class="cfp-success-card" role="status">
        <div class="cfp-success-head">
          <span class="cfp-success-icon"><Icon name="check" /></span>
          <div>
            <strong>{{ pdfLabel }}报错工单已提交</strong>
            <div class="cfp-ticket-list">
              <p>
                <span class="cfp-ticket-cat">{{ submittedTicket.category_label }}</span>
                <code>{{ submittedTicket.id }}</code>
                <span>
                  {{ submittedTicket.details?.page_number ? `第 ${submittedTicket.details.page_number} 页 · ` : '' }}
                  {{ submittedTicket.subtype }}
                </span>
              </p>
            </div>
          </div>
        </div>
        <div class="cfp-success-actions">
          <button type="button" class="primary-button" @click="emit('reset')">继续上报另一处</button>
          <RouterLink class="secondary-button" to="/feedback">前往「我的报错」</RouterLink>
          <button type="button" class="text-button" @click="emit('close')">返回本地修订</button>
        </div>
      </div>

      <div v-if="similar.length" class="cfp-similar">
        <div class="cfp-similar-head">
          <Icon name="alert" />
          <strong>该试卷已有 {{ similar.length }} 条待处理的{{ pdfLabel }}报错，如为同一问题可直接附议</strong>
        </div>
        <div class="cfp-similar-list">
          <div v-for="item in similar" :key="item.id" class="cfp-similar-row">
            <div class="cfp-similar-copy">
              <span class="cfp-similar-sub">{{ item.subtype }}</span>
              <p>{{ item.summary || item.id }}</p>
            </div>
            <button
              type="button"
              class="secondary-button cfp-upvote-btn"
              :disabled="item.upvoted_by_me || busy"
              @click="emit('upvote', item.id)"
            >
              {{ item.upvoted_by_me ? `已附议 (${item.upvotes})` : `+1 附议 (${item.upvotes})` }}
            </button>
          </div>
        </div>
      </div>

      <form class="cfp-form" @submit.prevent="emit('submit')">
        <fieldset class="cfp-section">
          <legend class="cfp-section-title">1. {{ pdfLabel }}问题分类<span class="cfp-req">必选</span></legend>
          <div class="cfp-subtype-grid" role="radiogroup" :aria-label="`${pdfLabel}问题分类`">
            <button
              v-for="sub in subtypes"
              :key="sub.code"
              type="button"
              role="radio"
              class="cfp-subtype-chip"
              :class="{ active: subtypeCode === sub.code }"
              :aria-checked="subtypeCode === sub.code"
              :disabled="busy"
              @click="emit('update:subtypeCode', sub.code)"
            >
              <span class="cfp-radio-dot" aria-hidden="true"></span>
              <span class="cfp-subtype-label">{{ sub.label }}</span>
            </button>
          </div>
          <p v-if="activeSubtype" class="cfp-subtype-desc">{{ activeSubtype.description }}</p>
        </fieldset>

        <fieldset class="cfp-section">
          <legend class="cfp-section-title">2. 报错位置截图与页码</legend>
          <div
            class="cfp-capture-card cfp-shot-card"
            :class="{ 'is-filled': Boolean(screenshotUrl), 'is-pulsing': capturePulse }"
          >
            <div class="cfp-capture-head">
              <span class="cfp-capture-title">
                <Icon name="file" />
                <span>{{ pdfLabel }}位置截图</span>
              </span>
              <div class="cfp-capture-meta">
                <span v-if="captureSummary" class="cfp-anchor-pill">{{ captureSummary }}</span>
                <span v-else-if="hasExamPdf" class="cfp-capture-hint">在右侧 {{ pdfLabel }} 拖拽框选出错区域</span>
                <button
                  v-if="hasExamPdf"
                  type="button"
                  class="secondary-button cfp-mobile-pick-btn"
                  @click="emit('openPdfPane')"
                >
                  前往 PDF 框选
                </button>
                <button
                  v-if="captureRegions.length || screenshotUrl"
                  type="button"
                  class="text-button"
                  :disabled="busy"
                  @click="emit('clearCapture')"
                >
                  清除截图
                </button>
              </div>
            </div>

            <div v-if="capturing" class="cfp-shot-loading" role="status">
              <span class="spinner"></span>
              <span>正在裁切并上传框选区域截图…</span>
            </div>
            <div v-else-if="screenshotUrl" class="cfp-shot-preview-wrap">
              <a :href="screenshotUrl" target="_blank" rel="noopener" class="cfp-shot-link" title="点击在新窗口查看清晰原图">
                <img :src="screenshotUrl" :alt="`第 ${pageNumber || ''} 页报错位置截图`" class="cfp-shot-img" />
              </a>
              <p class="cfp-shot-tip">如需重新定位，可直接在右侧 {{ pdfLabel }} 上再次拖拽框选覆盖当前截图。</p>
            </div>
            <div v-else class="cfp-shot-empty">
              <p>
                {{
                  hasExamPdf
                    ? `尚未框选截图：请直接把鼠标移到右侧 ${pdfLabel} 页面上，按住左键拖拽框选异常区域。`
                    : `当前试卷未挂载 ${pdfLabel}，无法执行页面截图框选，可直接提交文字说明。`
                }}
              </p>
            </div>
          </div>

          <div class="cfp-field">
            <label :for="pageId">
              出错页码
              <span class="cfp-opt">{{ captureRegions.length ? '已按框选自动识别，可微调' : '选填 · 框选截图时自动填入' }}</span>
            </label>
            <input
              :id="pageId"
              type="number"
              min="1"
              :value="pageNumber ?? ''"
              :disabled="busy"
              placeholder="如：3（填写出错的物理页码）"
              @input="handlePageInput"
              @blur="emit('blur')"
            />
          </div>
        </fieldset>

        <fieldset class="cfp-section">
          <legend class="cfp-section-title">3. 补充说明</legend>
          <div class="cfp-field">
            <label :for="descId">
              问题描述
              <span v-if="requiresDescription" class="cfp-req">必填</span>
              <span v-else class="cfp-opt">选填</span>
            </label>
            <textarea
              :id="descId"
              :value="description"
              :disabled="busy"
              rows="3"
              :placeholder="
                requiresDescription
                  ? '选择「其他原卷 PDF 问题」时请详细说明具体异常'
                  : '补充描述缺页位置、模糊区域、倒置页码或其他排查信息'
              "
              @input="emit('update:description', ($event.target as HTMLTextAreaElement).value)"
              @blur="emit('blur')"
            ></textarea>
          </div>

          <p v-if="touched && validationError" class="cfp-inline-validation" role="alert">
            <Icon name="alert" />
            <span>{{ validationError }}</span>
          </p>
        </fieldset>
      </form>
    </div>

    <footer class="cfp-footer">
      <span class="cfp-footer-hint">
        {{
          capturing
            ? '正在上传截图…'
            : screenshotUrl
              ? `已附带第 ${pageNumber} 页位置截图`
              : '提交后仅写入报错工单，不影响当前未保存修订'
        }}
      </span>
      <div class="cfp-footer-actions">
        <button type="button" class="secondary-button cfp-cancel-btn" :disabled="busy" @click="emit('cancel')">
          <Icon name="close" />取消报错
        </button>
        <button type="button" class="primary-button cfp-submit-btn" :disabled="!canSubmit" @click="emit('submit')">
          <span v-if="busy" class="spinner cfp-spinner"></span>
          <Icon v-else name="flag" />
          {{ busy ? '正在提交…' : '提交 PDF 报错' }}
        </button>
      </div>
    </footer>
  </section>
</template>
