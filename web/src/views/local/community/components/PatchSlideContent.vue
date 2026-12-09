<script setup lang="ts">
import { computed } from 'vue'
import type { AnswerContent, AnswerResult } from '../../../../api/answer-types'
import type { PatchContentSlide } from '../../../../api/community-types'
import PreviewPaper from '../../workbench/components/PreviewPaper.vue'
import ReadingAStructuredView from '../override/components/ReadingAStructuredView.vue'

const props = withDefaults(defineProps<{
  slide: PatchContentSlide
  variant?: 'after' | 'before'
  highlightDiff?: boolean
}>(), {
  variant: 'after',
  highlightDiff: false,
})

const previewData = computed(() =>
  props.variant === 'before' ? props.slide.base_preview : props.slide.preview,
)

function resolveAnswerObj(rawInput: unknown): AnswerContent | null {
  const raw = rawInput as AnswerResult | null | undefined
  if (!raw || typeof raw !== 'object') return null
  return raw.passages?.length && !raw.answers?.length ? raw.passages[0] : raw
}

const resolvedAnswer = computed<AnswerContent | null>(() =>
  resolveAnswerObj(props.variant === 'before' ? props.slide.before : props.slide.answer_result),
)

const otherAnswer = computed<AnswerContent | null>(() =>
  props.highlightDiff
    ? resolveAnswerObj(props.variant === 'before' ? props.slide.answer_result : props.slide.before)
    : null,
)

function norm(val: unknown): string {
  if (val === null || val === undefined) return ''
  if (typeof val === 'string') return val.trim()
  return JSON.stringify(val)
}

function diffClass(curVal: unknown, otherVal: unknown): string {
  if (!props.highlightDiff || !otherAnswer.value) return ''
  const c = norm(curVal)
  const o = norm(otherVal)
  if (!c && !o) return ''
  if (c && !o) return props.variant === 'before' ? 'diff-card-removed' : 'diff-card-added'
  if (!c && o) return ''
  return c === o ? '' : 'diff-card-modified'
}

function findOtherQuestion(num: unknown) {
  return (otherAnswer.value?.answers || []).find(a => String(a.number) === String(num)) || null
}
</script>

<template>
  <div v-if="slide.slide_kind === 'exam_part'" class="patch-paper-viewport">
    <PreviewPaper
      v-if="previewData && previewData.layout_blocks.length"
      :preview="previewData"
    />
    <p v-else class="muted small">
      {{ variant === 'before' ? '官方基准中暂无该板块正文。' : '该板块暂无可渲染的正文结构。' }}
    </p>
  </div>

  <div v-else class="mod-answer-view">
    <template v-if="resolvedAnswer">
      <div v-if="slide.part === 'writing'" class="mod-answer-cards">
        <div v-if="resolvedAnswer.task_analysis" class="mod-card" :class="diffClass(resolvedAnswer.task_analysis, otherAnswer?.task_analysis)">
          <h3>审题要点</h3>
          <p v-if="resolvedAnswer.task_analysis.genre">
            <strong>体裁：</strong>{{ resolvedAnswer.task_analysis.genre }}
          </p>
          <p v-if="resolvedAnswer.task_analysis.prompt_translation_zh">
            <strong>题意译文：</strong>{{ resolvedAnswer.task_analysis.prompt_translation_zh }}
          </p>
          <ul v-if="resolvedAnswer.task_analysis.required_points_zh?.length">
            <li v-for="(pt, idx) in resolvedAnswer.task_analysis.required_points_zh" :key="idx">{{ pt }}</li>
          </ul>
        </div>
        <div v-if="resolvedAnswer.sample_essay?.paragraphs?.length" class="mod-card" :class="diffClass(resolvedAnswer.sample_essay, otherAnswer?.sample_essay)">
          <h3>
            参考范文
            <span v-if="resolvedAnswer.sample_essay.word_count" class="mod-badge">
              {{ resolvedAnswer.sample_essay.word_count }} 词
            </span>
          </h3>
          <h4 v-if="resolvedAnswer.sample_essay.title_en" class="mod-essay-title">
            {{ resolvedAnswer.sample_essay.title_en }}
          </h4>
          <div v-for="p in resolvedAnswer.sample_essay.paragraphs" :key="p.paragraph_id" class="mod-essay-para">
            <p class="mod-en">{{ p.text_en }}</p>
            <p v-if="p.translation_zh" class="mod-zh">{{ p.translation_zh }}</p>
          </div>
        </div>
      </div>

      <div v-else-if="slide.part === 'translation'" class="mod-answer-cards">
        <div v-if="resolvedAnswer.reference_translation?.length" class="mod-card" :class="diffClass(resolvedAnswer.reference_translation, otherAnswer?.reference_translation)">
          <h3>参考译文</h3>
          <p v-for="r in resolvedAnswer.reference_translation" :key="r.paragraph_index" class="mod-en">
            {{ r.text_en }}
          </p>
        </div>
        <div v-if="resolvedAnswer.sentence_analysis?.length" class="mod-card" :class="diffClass(resolvedAnswer.sentence_analysis, otherAnswer?.sentence_analysis)">
          <h3>逐句解析（{{ resolvedAnswer.sentence_analysis.length }} 句）</h3>
          <div v-for="s in resolvedAnswer.sentence_analysis" :key="s.sentence_id" class="mod-sent-row">
            <p v-if="s.translation_zh" class="mod-zh">{{ s.translation_zh }}</p>
            <p class="mod-en">{{ s.translation_en || s.sentence_en }}</p>
          </div>
        </div>
      </div>

      <ReadingAStructuredView
        v-else-if="slide.part === 'reading_a' && slide.unit"
        :unit="slide.unit"
        :content="resolvedAnswer"
      />

      <div v-else class="mod-answer-cards">
        <div
          v-if="resolvedAnswer.passage_summary_zh || resolvedAnswer.summary_zh"
          class="mod-card"
          :class="diffClass(resolvedAnswer.passage_summary_zh || resolvedAnswer.summary_zh, otherAnswer?.passage_summary_zh || otherAnswer?.summary_zh)"
        >
          <h3>篇目大意</h3>
          <p>{{ resolvedAnswer.passage_summary_zh || resolvedAnswer.summary_zh }}</p>
        </div>
        <div
          v-for="ans in resolvedAnswer.answers || []"
          :key="ans.number"
          class="mod-card"
          :class="diffClass(ans, findOtherQuestion(ans.number))"
        >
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
    <p v-else class="muted small">
      {{ variant === 'before' ? '官方基准中暂无该单元答案。' : '该单元暂无可展示的结构化答案。' }}
    </p>
  </div>
</template>

<style scoped>
.patch-paper-viewport :deep(.preview-paper) {
  box-shadow: none;
  margin: 0;
  max-width: 100%;
  font-size: 15px;
  line-height: 1.75;
}
.mod-answer-view {
  font-size: 14.5px;
  line-height: 1.7;
}
.mod-answer-view :deep(.mod-card h3) {
  font-size: 15.5px;
}
.mod-answer-view :deep(.mod-card p),
.mod-answer-view :deep(.mod-card li) {
  font-size: 14.5px;
  line-height: 1.7;
}
.mod-answer-view :deep(.mod-card.diff-card-added) {
  background: #eff6ff;
  border-color: #93c5fd;
}
.mod-answer-view :deep(.mod-card.diff-card-removed) {
  background: #fef2f2;
  border-color: #fca5a5;
}
.mod-answer-view :deep(.mod-card.diff-card-modified) {
  background: #fefce8;
  border-color: #fcd34d;
}
</style>
