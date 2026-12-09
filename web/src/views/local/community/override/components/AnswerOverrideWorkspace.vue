<script setup lang="ts">
import { ref, computed } from 'vue'
import { RouterLink } from 'vue-router'
import type { AnswerDocument, AnswerGenerationSelection, AnswerMaterial, AnswerResult, AnswerRun, AnswerWorkspace } from '../../../../../api/answer-types'
import { extractAnswerSelection, type AnswerTextSelection } from '../composables/answer-markdown'
import AnswerGenerationDialog from '../../../answers/components/AnswerGenerationDialog.vue'
import AnswerProgressDialog from '../../../answers/components/AnswerProgressDialog.vue'
import ReadingAStructuredView from './ReadingAStructuredView.vue'
import '../../../answers/styles/answer-generation.css'
import '../../../answers/styles/answer-progress.css'
import Icon from '../../../../../components/Icon.vue'

const props = defineProps<{
  examId: string
  workspace: AnswerWorkspace | null
  units: AnswerMaterial[]
  activeUnitId: string
  activeUnit: AnswerMaterial | null
  activeDocument: AnswerDocument | null
  markdown: string
  parsedResult: AnswerResult | null
  parseErrors: string[]
  unitStatuses: Record<string, { short: string; label: string; tone: string }>
  activeDirty: boolean
  loading: boolean
  saving: boolean
  generating?: boolean
  activeRun: AnswerRun | null
  trackedRun: AnswerRun | null
  lastFailedRun?: AnswerRun | null
  progressOpen: boolean
  canGenerateSelection: boolean
  error: string
  notice: string
  feedbackActive: boolean
}>()

const emit = defineEmits<{
  'update:activeUnitId': [value: string]
  'update:markdown': [value: string]
  selectText: [selection: AnswerTextSelection]
  toggleFeedback: []
  save: []
  discard: []
  revert: []
  reload: []
  generateBatch: [selections: AnswerGenerationSelection[]]
  retryRun: [unitIds?: string[]]
  openProgress: []
  closeProgress: []
  cancelRun: []
}>()

const mode = ref<'view' | 'markdown'>('view')
const textareaEl = ref<HTMLTextAreaElement | null>(null)

const resolvedContent = computed(() => {
  const res = props.parsedResult || props.activeDocument?.result || null
  if (!res) return null
  return res.passages?.length && !res.answers?.length ? res.passages[0] : res
})

const lineCount = computed(() => (props.markdown ? props.markdown.split('\n').length : 0))

function shortUnitName(title: string): string {
  return title.replace(' · 第 ', ' ').replace(' 篇', '')
}

function handleTextSelect() {
  if (!props.activeUnit || !textareaEl.value) return
  const sel = extractAnswerSelection(textareaEl.value, props.activeUnit)
  if (sel) emit('selectText', sel)
}

function handleViewSelect() {
  if (!props.activeUnit) return
  const text = window.getSelection()?.toString().trim()
  if (!text) return
  const qMatch = text.match(/第\s*(\d{1,2})\s*题/) || text.match(/\b([1-9]|[1-4]\d|5[0-5])\b/)
  emit('selectText', {
    unitId: props.activeUnit.id,
    part: props.activeUnit.part,
    unitTitle: props.activeUnit.title,
    text: text.slice(0, 600),
    lineStart: 1,
    lineEnd: 1,
    questionNo: qMatch ? qMatch[1] : '',
  })
}
</script>

<template>
  <div class="override-module-wrap">
    <div v-if="loading && !units.length" class="override-empty">
      <span class="spinner"></span>
      <h2>正在读取答案与解析…</h2>
    </div>

    <template v-else-if="activeUnit">
      <div class="override-editor-workspace">
        <aside class="override-part-nav" aria-label="答案单元导航">
          <button
            v-for="u in units"
            :key="u.id"
            :class="{ active: u.id === activeUnit.id }"
            :title="`${u.title} · ${unitStatuses[u.id]?.label || ''}`"
            @click="emit('update:activeUnitId', u.id)"
          >
            <span>{{ shortUnitName(u.title) }}</span>
            <span
              v-if="unitStatuses[u.id]?.short"
              class="part-nav-pill"
              :class="unitStatuses[u.id].tone"
            >
              {{ unitStatuses[u.id].short }}
            </span>
          </button>
          <div class="override-nav-foot">
            <span>共 {{ units.length }} 个单元</span>
            <RouterLink class="text-button" :to="`/answers/${examId}`" style="font-size:10px;text-align:left">打开完整学习页 ↗</RouterLink>
          </div>
        </aside>

        <div class="override-edit-column">
          <div class="override-content-toolbar override-part-toolbar">
            <div class="override-part-title">
              <h2>{{ activeUnit.title }}</h2>
              <span
                v-if="unitStatuses[activeUnit.id]"
                class="override-status part-title-status"
                :class="unitStatuses[activeUnit.id].tone"
              >
                {{ unitStatuses[activeUnit.id].label }}
              </span>
            </div>
            <div class="override-part-actions">
              <div class="mod-segmented" role="tablist" aria-label="答案视图切换">
                <button type="button" role="tab" :aria-selected="mode === 'view'" :class="{ active: mode === 'view' }" @click="mode = 'view'">
                  结构化查看
                </button>
                <button type="button" role="tab" :aria-selected="mode === 'markdown'" :class="{ active: mode === 'markdown' }" @click="mode = 'markdown'">
                  Markdown 修订
                </button>
              </div>
              <button
                type="button"
                class="secondary-button"
                :class="{ 'override-tool-active': feedbackActive }"
                :aria-pressed="feedbackActive"
                title="对当前答案与解析报错，点击后可在左侧划词定位"
                @click="emit('toggleFeedback')"
              >
                <Icon name="flag" />报错
              </button>
              <button
                v-if="activeDocument?.answer_layer === 'local'"
                type="button"
                class="secondary-button"
                :disabled="saving"
                @click="emit('revert')"
              >
                还原官方答案
              </button>
              <AnswerGenerationDialog
                :workspace="workspace"
                :disabled="!canGenerateSelection"
                :busy="!!activeRun"
                :error="error"
                :reset-key="`${examId}-${activeUnit.id}`"
                @generate="emit('generateBatch', $event)"
                @open-progress="emit('openProgress')"
              />
            </div>
          </div>

          <div v-if="activeRun" class="mod-gen-progress" role="status">
            <span class="spinner"></span>
            <div class="mod-gen-progress-text">
              <strong>{{ activeRun.stage }}</strong>
              <span>{{ activeRun.total ? `已完成 ${activeRun.completed} / ${activeRun.total} 步` : '正在准备材料' }} · {{ activeRun.model }}</span>
            </div>
            <progress v-if="activeRun.total" :value="activeRun.completed" :max="activeRun.total" aria-label="答案生成进度"></progress>
            <button type="button" class="text-button" @click="emit('openProgress')">查看进度</button>
            <button type="button" class="text-button" :disabled="activeRun.cancel_requested" @click="emit('cancelRun')">
              {{ activeRun.cancel_requested ? '正在停止…' : '停止生成' }}
            </button>
          </div>
          <div v-else-if="lastFailedRun" class="mod-gen-progress" role="status">
            <div class="mod-gen-progress-text">
              <strong>{{ lastFailedRun.stage }}</strong>
              <span v-if="lastFailedRun.error">{{ lastFailedRun.error }}</span>
            </div>
            <button type="button" class="text-button" @click="emit('openProgress')">查看详情 / 重试</button>
          </div>

          <div v-if="mode === 'markdown'" class="override-editor-scroll mod-answer-editor-pane">
            <div class="mod-editor-head">
              <div class="markdown-editor-heading-left">
                <span>Markdown 答案文本 · 共 {{ lineCount }} 行</span>
                <span v-if="feedbackActive" class="markdown-select-badge">拖选文字自动填入右侧答案报错</span>
              </div>
              <span v-if="parseErrors.length" class="mod-parse-warn">{{ parseErrors[0] }}</span>
              <span v-else class="mod-parse-ok">格式解析正常 · 保存仅覆写本单元核心字段，保留词表与长难句数据</span>
            </div>
            <textarea
              ref="textareaEl"
              class="markdown-input mod-answer-textarea"
              :class="{ 'mod-selecting': feedbackActive }"
              :value="markdown"
              :readonly="saving"
              spellcheck="false"
              aria-label="答案解析 Markdown 编辑区"
              @input="emit('update:markdown', ($event.target as HTMLTextAreaElement).value)"
              @mouseup="handleTextSelect"
              @keyup="handleTextSelect"
            />
          </div>

          <div v-else class="override-editor-scroll mod-answer-view" @mouseup="handleViewSelect">
            <p v-if="feedbackActive" class="mod-select-tip">提示：直接用鼠标划选下方任意答案或解析文字，将自动填入右侧报错表单。</p>
            <template v-if="resolvedContent">
              <div v-if="activeUnit.part === 'writing'" class="mod-answer-cards">
                <div v-if="resolvedContent.task_analysis" class="mod-card">
                  <h3>审题要点</h3>
                  <p v-if="resolvedContent.task_analysis.genre"><strong>体裁：</strong>{{ resolvedContent.task_analysis.genre }}</p>
                  <p v-if="resolvedContent.task_analysis.prompt_translation_zh"><strong>题意译文：</strong>{{ resolvedContent.task_analysis.prompt_translation_zh }}</p>
                  <ul v-if="resolvedContent.task_analysis.required_points_zh?.length">
                    <li v-for="(pt, idx) in resolvedContent.task_analysis.required_points_zh" :key="idx">{{ pt }}</li>
                  </ul>
                </div>
                <div v-if="resolvedContent.sample_essay?.paragraphs?.length" class="mod-card">
                  <h3>参考范文<span v-if="resolvedContent.sample_essay.word_count" class="mod-badge">{{ resolvedContent.sample_essay.word_count }} 词</span></h3>
                  <h4 v-if="resolvedContent.sample_essay.title_en" class="mod-essay-title">{{ resolvedContent.sample_essay.title_en }}</h4>
                  <div v-for="p in resolvedContent.sample_essay.paragraphs" :key="p.paragraph_id" class="mod-essay-para">
                    <p class="mod-en">{{ p.text_en }}</p>
                    <p v-if="p.translation_zh" class="mod-zh">{{ p.translation_zh }}</p>
                  </div>
                </div>
              </div>

              <div v-else-if="activeUnit.part === 'translation'" class="mod-answer-cards">
                <div v-if="resolvedContent.reference_translation?.length" class="mod-card">
                  <h3>参考译文</h3>
                  <p v-for="r in resolvedContent.reference_translation" :key="r.paragraph_index" class="mod-en">{{ r.text_en }}</p>
                </div>
                <div v-if="resolvedContent.sentence_analysis?.length" class="mod-card">
                  <h3>逐句解析（{{ resolvedContent.sentence_analysis.length }} 句）</h3>
                  <div v-for="s in resolvedContent.sentence_analysis" :key="s.sentence_id" class="mod-sent-row">
                    <p v-if="s.translation_zh" class="mod-zh">{{ s.translation_zh }}</p>
                    <p class="mod-en">{{ s.translation_en || s.sentence_en }}</p>
                  </div>
                </div>
              </div>

              <ReadingAStructuredView
                v-else-if="activeUnit.part === 'reading_a'"
                :unit="activeUnit"
                :content="resolvedContent"
              />

              <div v-else class="mod-answer-cards">
                <div v-if="resolvedContent.passage_summary_zh || resolvedContent.summary_zh" class="mod-card">
                  <h3>篇目大意</h3>
                  <p>{{ resolvedContent.passage_summary_zh || resolvedContent.summary_zh }}</p>
                </div>
                <div v-for="ans in resolvedContent.answers || []" :key="ans.number" class="mod-card">
                  <div class="mod-q-head">
                    <strong>第 {{ ans.number }} 题</strong>
                    <span class="mod-ans-pill">
                      {{ ans.option_label || ans.paragraph_label || '—' }}{{ ans.word ? ` · ${ans.word}` : '' }}
                    </span>
                  </div>
                  <p v-if="ans.question_translation_zh || ans.statement_translation_zh" class="mod-zh">
                    {{ ans.question_translation_zh || ans.statement_translation_zh }}
                  </p>
                  <p v-if="ans.explanation_zh || ans.context_reason_zh" class="mod-explain">
                    {{ ans.explanation_zh || ans.context_reason_zh }}
                  </p>
                  <div v-if="ans.evidence?.length" class="mod-evidences">
                    <p v-for="(ev, idx) in ans.evidence" :key="idx">
                      <strong>依据：</strong>{{ ev.quote }}
                      <span v-if="ev.translation_zh" class="mod-zh">（{{ ev.translation_zh }}）</span>
                    </p>
                  </div>
                </div>
              </div>
            </template>
            <div v-else class="override-proof-empty">
              <strong>当前单元尚未录入答案</strong>
              <p>切换回「Markdown 修订」即可直接按模板编写并保存本地答案。</p>
            </div>
          </div>
        </div>
      </div>

      <footer class="override-editor-footer">
        <span class="override-footer-issues" :class="{ ok: !parseErrors.length }">
          {{ parseErrors.length ? parseErrors[0] : activeDirty ? '当前单元有未保存的答案修订' : activeDocument ? `来源：${activeDocument.answer_layer === 'local' ? '本地修订覆盖' : '官方随包答案'}` : '暂无已保存答案，可直接编写保存' }}
        </span>
        <span class="override-footer-spacer"></span>
        <button v-if="activeDirty" class="secondary-button" :disabled="saving" @click="emit('discard')">放弃未保存修改</button>
        <button class="primary-button" :disabled="saving || parseErrors.length > 0 || (!activeDirty && Boolean(activeDocument))" @click="emit('save')">
          <Icon name="check" />{{ saving ? '正在保存…' : '保存答案修订' }}
        </button>
      </footer>
    </template>
    <AnswerProgressDialog :open="progressOpen" :run="trackedRun" :busy="generating" @close="emit('closeProgress')" @cancel="emit('cancelRun')" @retry="emit('retryRun', $event)" />
  </div>
</template>
