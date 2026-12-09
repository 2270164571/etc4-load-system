<script setup lang="ts">
import { useId } from 'vue'
import { RouterLink } from 'vue-router'
import type { Part } from '../../../../../api/types'
import type { FeedbackSubtypeDef, MyFeedbackItem, SimilarFeedback } from '../../../../../api/community-types'
import Icon from '../../../../../components/Icon.vue'
import '../styles/content-feedback.css'

const props = defineProps<{
  examTitle: string
  examVersion: string
  hasExamPdf: boolean
  activePart: Part
  partKey: Part
  partOptions: { key: Part; label: string }[]
  subtypeCode: string
  subtypes: FeedbackSubtypeDef[]
  activeSubtype?: FeedbackSubtypeDef
  questionNo: string
  originalText: string
  suggestedText: string
  description: string
  selectionAnchor: string
  capturePulse: boolean
  includePdfIssue: boolean
  pdfSubtypeCode: string
  pdfSubtypes: FeedbackSubtypeDef[]
  activePdfSubtype?: FeedbackSubtypeDef
  pdfPageNumber: number | null
  pdfDescription: string
  similar: SimilarFeedback[]
  requiresDescription: boolean
  requiresPdfDescription: boolean
  touchedContent: boolean
  touchedPdf: boolean
  contentValidationError: string
  pdfValidationError: string
  canSubmit: boolean
  busy: boolean
  error: string
  notice: string
  submittedTickets: MyFeedbackItem[]
  partialContentTicket: MyFeedbackItem | null
}>()

const emit = defineEmits<{
  'update:partKey': [value: Part]
  'update:subtypeCode': [value: string]
  'update:questionNo': [value: string]
  'update:originalText': [value: string]
  'update:suggestedText': [value: string]
  'update:description': [value: string]
  'update:includePdfIssue': [value: boolean]
  'update:pdfSubtypeCode': [value: string]
  'update:pdfPageNumber': [value: number | null]
  'update:pdfDescription': [value: string]
  blurContent: []
  blurPdf: []
  clearSelection: []
  upvote: [ticketId: string]
  submit: []
  reset: []
  cancel: []
  close: []
}>()

const uid = useId()
const partId = `${uid}-part`
const questionId = `${uid}-question`
const origId = `${uid}-orig`
const suggestId = `${uid}-suggest`
const descId = `${uid}-desc`
const pdfToggleId = `${uid}-pdf-toggle`
const pdfPageId = `${uid}-pdf-page`
const pdfDescId = `${uid}-pdf-desc`

function handlePdfPageInput(event: Event) {
  const raw = (event.target as HTMLInputElement).value.trim()
  emit('update:pdfPageNumber', raw ? Number(raw) : null)
}
</script>

<template>
  <section class="cfp-shell" aria-label="文章内容报错表单">
    <div class="cfp-body">
      <div class="cfp-context">
        <div class="cfp-context-main">
          <div class="cfp-context-pills">
            <span class="cfp-category-pill"><Icon name="flag" />试题正文报错</span>
            <span v-if="includePdfIssue" class="cfp-category-pill cfp-category-pill--pdf"><Icon name="file" />+ 原卷 PDF 报错</span>
          </div>
          <span class="cfp-version-pill">{{ examVersion }}</span>
        </div>
        <p class="cfp-context-title">{{ examTitle }}</p>
      </div>

      <div v-if="submittedTickets.length" class="cfp-success-card" role="status">
        <div class="cfp-success-head">
          <span class="cfp-success-icon"><Icon name="check" /></span>
          <div>
            <strong>{{ submittedTickets.length === 2 ? '已同步提交 2 条报错工单' : '报错工单已提交' }}</strong>
            <div class="cfp-ticket-list">
              <p v-for="t in submittedTickets" :key="t.id">
                <span class="cfp-ticket-cat">{{ t.category_label }}</span>
                <code>{{ t.id }}</code>
                <span>{{ t.details?.part_label ? `${t.details.part_label} · ` : '' }}{{ t.subtype }}</span>
              </p>
            </div>
          </div>
        </div>
        <div class="cfp-success-actions">
          <button type="button" class="primary-button" @click="emit('reset')">继续上报另一处</button>
          <RouterLink class="secondary-button" to="/feedback">前往「我的报错」</RouterLink>
          <button type="button" class="text-button" @click="emit('close')">返回原卷对照</button>
        </div>
      </div>

      <div v-if="similar.length" class="cfp-similar">
        <div class="cfp-similar-head">
          <Icon name="alert" />
          <strong>该模块已有 {{ similar.length }} 条待处理报错，如为同一问题可直接附议</strong>
        </div>
        <div class="cfp-similar-list">
          <div v-for="item in similar" :key="item.id" class="cfp-similar-row">
            <div class="cfp-similar-copy">
              <span class="cfp-similar-sub">{{ item.subtype }}<template v-if="item.question_no"> · 第 {{ item.question_no }} 题</template></span>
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
        <fieldset class="cfp-section" :disabled="Boolean(partialContentTicket)">
          <legend class="cfp-section-title">
            1. 报错位置
            <span v-if="partialContentTicket" class="cfp-tag">正文工单已提交 {{ partialContentTicket.id }}</span>
          </legend>
          <div class="cfp-grid-2">
            <div class="cfp-field">
              <label :for="partId">
                所属模块
                <span v-if="partKey === activePart" class="cfp-tag">当前编辑</span>
              </label>
              <select
                :id="partId"
                :value="partKey"
                :disabled="busy || Boolean(partialContentTicket)"
                @change="emit('update:partKey', ($event.target as HTMLSelectElement).value as Part)"
              >
                <option v-for="opt in partOptions" :key="opt.key" :value="opt.key">{{ opt.label }}</option>
              </select>
            </div>
            <div class="cfp-field">
              <label :for="questionId">题号<span class="cfp-opt">选填</span></label>
              <input
                :id="questionId"
                :value="questionNo"
                :disabled="busy || Boolean(partialContentTicket)"
                placeholder="如：47（划词可自动识别）"
                maxlength="20"
                @input="emit('update:questionNo', ($event.target as HTMLInputElement).value)"
              />
            </div>
          </div>

          <div class="cfp-capture-card" :class="{ 'is-filled': Boolean(originalText.trim()), 'is-pulsing': capturePulse }">
            <div class="cfp-capture-head">
              <label :for="origId">
                <Icon name="edit" />
                <span>出错原文位置</span>
              </label>
              <div class="cfp-capture-meta">
                <span v-if="selectionAnchor" class="cfp-anchor-pill">{{ selectionAnchor }}</span>
                <span v-else class="cfp-capture-hint">在左侧正文拖选文字自动填入</span>
                <button v-if="originalText && !partialContentTicket" type="button" class="text-button" @click="emit('clearSelection')">清空</button>
              </div>
            </div>
            <textarea
              :id="origId"
              :value="originalText"
              :disabled="busy || Boolean(partialContentTicket)"
              rows="3"
              maxlength="600"
              placeholder="请用鼠标在左侧 Markdown 正文中划选出错文字，或在此手动粘贴/微调出错片段…"
              @input="emit('update:originalText', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
            <div class="cfp-capture-foot">
              <span>支持随时在左侧重新拖选覆盖当前片段</span>
              <span class="cfp-counter">{{ originalText.length }} / 600</span>
            </div>
          </div>
        </fieldset>

        <fieldset class="cfp-section" :disabled="Boolean(partialContentTicket)">
          <legend class="cfp-section-title">2. 正文问题分类<span class="cfp-req">必选</span></legend>
          <div class="cfp-subtype-grid" role="radiogroup" aria-label="试题正文问题分类">
            <button
              v-for="sub in subtypes"
              :key="sub.code"
              type="button"
              role="radio"
              class="cfp-subtype-chip"
              :class="{ active: subtypeCode === sub.code }"
              :aria-checked="subtypeCode === sub.code"
              :disabled="busy || Boolean(partialContentTicket)"
              @click="emit('update:subtypeCode', sub.code)"
            >
              <span class="cfp-radio-dot" aria-hidden="true"></span>
              <span class="cfp-subtype-label">{{ sub.label }}</span>
            </button>
          </div>
          <p v-if="activeSubtype" class="cfp-subtype-desc">{{ activeSubtype.description }}</p>
        </fieldset>

        <fieldset class="cfp-section" :disabled="Boolean(partialContentTicket)">
          <legend class="cfp-section-title">3. 修改建议与说明</legend>
          <div class="cfp-field">
            <label :for="suggestId">
              建议改为
              <span class="cfp-opt">{{ requiresDescription ? '选填' : '与补充说明至少填一项' }}</span>
            </label>
            <textarea
              :id="suggestId"
              :value="suggestedText"
              :disabled="busy || Boolean(partialContentTicket)"
              rows="2"
              placeholder="填写正确的文字、标点、段落或选项内容"
              @input="emit('update:suggestedText', ($event.target as HTMLTextAreaElement).value)"
              @blur="emit('blurContent')"
            ></textarea>
          </div>

          <div class="cfp-field">
            <label :for="descId">
              补充说明
              <span v-if="requiresDescription" class="cfp-req">必填</span>
              <span v-else class="cfp-opt">与建议改为至少填一项</span>
            </label>
            <textarea
              :id="descId"
              :value="description"
              :disabled="busy || Boolean(partialContentTicket)"
              rows="3"
              :placeholder="requiresDescription ? '选择「其他正文问题」时请详细说明具体问题' : '补充说明错漏原因、所在上下文或校对依据'"
              @input="emit('update:description', ($event.target as HTMLTextAreaElement).value)"
              @blur="emit('blurContent')"
            ></textarea>
          </div>

          <p v-if="touchedContent && contentValidationError" class="cfp-inline-validation" role="alert">
            <Icon name="alert" />
            <span>{{ contentValidationError }}</span>
          </p>
        </fieldset>

        <fieldset class="cfp-section cfp-pdf-section" :class="{ 'is-open': includePdfIssue }">
          <label :for="pdfToggleId" class="cfp-pdf-toggle">
            <input
              :id="pdfToggleId"
              type="checkbox"
              :checked="includePdfIssue"
              :disabled="busy || Boolean(partialContentTicket)"
              @change="emit('update:includePdfIssue', ($event.target as HTMLInputElement).checked)"
            />
            <span class="cfp-pdf-toggle-copy">
              <strong>原卷 PDF 是否同时出错？</strong>
              <small>若正文错漏源于原卷 PDF 缺页、扫描模糊或顺序错乱，勾选后提交时将同步发出 1 条「原卷 PDF 文件」报错</small>
            </span>
          </label>

          <div v-if="includePdfIssue" class="cfp-pdf-panel">
            <p v-if="!hasExamPdf" class="cfp-pdf-note">当前试卷尚未挂载本地原卷 PDF，仍可照常提交原卷 PDF 问题工单。</p>

            <div class="cfp-field">
              <span class="cfp-sub-label">原卷 PDF 问题分类<span class="cfp-req">必选</span></span>
              <div class="cfp-subtype-grid" role="radiogroup" aria-label="原卷 PDF 问题分类">
                <button
                  v-for="sub in pdfSubtypes"
                  :key="sub.code"
                  type="button"
                  role="radio"
                  class="cfp-subtype-chip"
                  :class="{ active: pdfSubtypeCode === sub.code }"
                  :aria-checked="pdfSubtypeCode === sub.code"
                  :disabled="busy"
                  @click="emit('update:pdfSubtypeCode', sub.code)"
                >
                  <span class="cfp-radio-dot" aria-hidden="true"></span>
                  <span class="cfp-subtype-label">{{ sub.label }}</span>
                </button>
              </div>
              <p v-if="activePdfSubtype" class="cfp-subtype-desc">{{ activePdfSubtype.description }}</p>
            </div>

            <div class="cfp-field">
              <label :for="pdfPageId">出错页码<span class="cfp-opt">选填</span></label>
              <input
                :id="pdfPageId"
                type="number"
                min="1"
                :value="pdfPageNumber ?? ''"
                :disabled="busy"
                placeholder="如：3（可填写出错的物理页码）"
                @input="handlePdfPageInput"
                @blur="emit('blurPdf')"
              />
            </div>

            <div class="cfp-field">
              <label :for="pdfDescId">
                原卷 PDF 补充说明
                <span v-if="requiresPdfDescription" class="cfp-req">必填</span>
                <span v-else class="cfp-opt">选填 · 留空将自动关联正文工单</span>
              </label>
              <textarea
                :id="pdfDescId"
                :value="pdfDescription"
                :disabled="busy"
                rows="2"
                :placeholder="requiresPdfDescription ? '选择「其他原卷 PDF 问题」时请填写具体说明' : '例如：第 4 页底部扫描模糊，导致 47–48 题无法辨认'"
                @input="emit('update:pdfDescription', ($event.target as HTMLTextAreaElement).value)"
                @blur="emit('blurPdf')"
              ></textarea>
            </div>

            <p v-if="touchedPdf && pdfValidationError" class="cfp-inline-validation" role="alert">
              <Icon name="alert" />
              <span>{{ pdfValidationError }}</span>
            </p>
          </div>
        </fieldset>
      </form>
    </div>

    <footer class="cfp-footer">
      <button type="button" class="text-button" :disabled="busy" @click="emit('reset')">清空表单</button>
      <div class="cfp-footer-actions">
        <button type="button" class="secondary-button cfp-cancel-btn" :disabled="busy" @click="emit('cancel')">
          <Icon name="close" />
          <span>取消报错</span>
        </button>
        <button type="button" class="primary-button cfp-submit-btn" :disabled="!canSubmit" @click="emit('submit')">
          <span v-if="busy" class="spinner cfp-spinner"></span>
          <Icon v-else name="flag" />
          <span>
            {{
              busy
                ? '正在提交…'
                : partialContentTicket
                  ? '补发原卷 PDF 报错'
                  : includePdfIssue
                    ? '提交报错（2 条）'
                    : '提交正文报错'
            }}
          </span>
        </button>
      </div>
    </footer>
  </section>
</template>
