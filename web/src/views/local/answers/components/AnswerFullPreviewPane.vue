<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AnswerContent, AnswerDocument, AnswerMaterial } from '../../../../api/answer-types'
import Icon from '../../../../components/Icon.vue'

const props = withDefaults(defineProps<{
  examTitle?: string
  units?: AnswerMaterial[]
  documents?: Record<string, AnswerDocument | null>
  mode?: 'quick' | 'detailed'
  showBar?: boolean
}>(), {
  showBar: true,
})

const emit = defineEmits<{ back: []; 'update:mode': ['quick' | 'detailed'] }>()

const localMode = ref<'quick' | 'detailed'>('quick')
const answerMode = computed({
  get: () => props.mode ?? localMode.value,
  set: (value: 'quick' | 'detailed') => {
    localMode.value = value
    emit('update:mode', value)
  },
})
const isQuick = computed(() => answerMode.value === 'quick')

function unwrapContent(raw: AnswerContent | null | undefined): AnswerContent | null {
  if (!raw || typeof raw !== 'object') return null
  const c = raw as AnswerContent & { passages?: AnswerContent[] }
  if (c.passages?.length && !c.answers?.length) return c.passages[0]
  return c
}

const previewUnits = computed(() => {
  const list = props.units || []
  const docs = props.documents || {}
  return list.map((unit) => ({
    unit,
    content: unwrapContent(docs[unit.id]?.result),
  }))
})

const hasAnyContent = computed(() => previewUnits.value.some((item) => Boolean(item.content)))

function bilingualRows(unit: AnswerMaterial, content: AnswerContent | null) {
  if (!content) return []
  if (unit.part === 'translation') {
    const refs = content.reference_translation || []
    return unit.paragraphs.map((p, idx) => {
      const match =
        refs.find((r) => r.paragraph_index === p.index) ||
        refs.find((r) => r.paragraph_index === idx) ||
        refs[idx]
      return {
        label: p.label || `第 ${idx + 1} 段`,
        left: p.text,
        right: match?.text_en?.trim() || '',
      }
    })
  }
  if (unit.part === 'writing') {
    const promptEn = unit.paragraphs.map((p) => (p.label ? `[${p.label}] ${p.text}` : p.text)).join('\n\n')
    const promptZh = content.task_analysis?.prompt_translation_zh?.trim() || ''
    if (!promptEn && !promptZh) return []
    return [{ label: '写作题目', left: promptEn, right: promptZh }]
  }
  const analyses = content.paragraph_analysis || []
  return unit.paragraphs.map((p, idx) => {
    const match =
      analyses.find((a) => a.paragraph_index === p.index) ||
      (p.label ? analyses.find((a) => a.label === p.label) : undefined) ||
      analyses[idx]
    return {
      label: p.label || `第 ${idx + 1} 段`,
      left: p.text,
      right: match?.translation_zh?.trim() || '',
    }
  })
}

function findQuestion(unit: AnswerMaterial, number: number) {
  return unit.questions?.find((q) => q.number === number) || null
}

const PART_EN_LABELS: Record<string, string> = {
  writing: 'WRITING',
  listening: 'LISTENING',
  reading_a: 'BANKED CLOZE',
  reading_b: 'MATCHING',
  reading_c: 'READING',
  translation: 'TRANSLATION',
}

const QUESTION_TYPE_LABELS: Record<string, string> = {
  detail: '细节理解',
  inference: '推理判断',
  main_idea: '主旨大意',
  attitude: '观点态度',
  vocabulary: '词义猜测',
  purpose: '写作目的',
}

const ERROR_TYPE_LABELS: Record<string, string> = {
  not_supported: '无中生有',
  contradicted: '与原文相悖',
  overgeneralization: '过度概括',
  wrong_viewpoint: '观点归属错误',
  scope_mismatch: '范围不符',
  causal_reversal: '因果倒置',
  paraphrase_distortion: '曲解原意',
}
</script>

<template>
  <section class="answer-carousel-panel full-ans-preview" aria-label="整卷答案阅览">
    <header v-if="showBar" class="full-ans-preview-bar">
      <div class="full-ans-mode-switch" role="group" aria-label="答案阅览模式">
        <button
          type="button"
          :class="{ active: answerMode === 'quick' }"
          :aria-pressed="answerMode === 'quick'"
          @click="answerMode = 'quick'"
        >
          速查版
        </button>
        <button
          type="button"
          :class="{ active: answerMode === 'detailed' }"
          :aria-pressed="answerMode === 'detailed'"
          @click="answerMode = 'detailed'"
        >
          精讲版
        </button>
      </div>
      <div class="full-ans-bar-right">
        <span class="full-ans-preview-hint">
          {{ isQuick ? '整卷速查：紧凑答案网格 + 范文/译文' : '整卷精讲：原题中英文对照 + 逐题解析与依据' }}
        </span>
        <button type="button" class="text-button answer-focus-button" :aria-pressed="true" @click="emit('back')">
          <Icon name="eye" />切换视图
        </button>
      </div>
    </header>

    <div v-if="!previewUnits.length || !hasAnyContent" class="full-ans-empty">
      <h3>暂无结构化答案数据</h3>
      <p>生成或保存答案后，即可在此浏览整套试卷的速查版与精讲版效果。</p>
    </div>

    <div v-else class="full-ans-preview-body" tabindex="0">
      <article class="full-ans-paper">
      <header v-if="examTitle" class="full-ans-doc-header">
        <p class="full-ans-doc-kicker">{{ isQuick ? 'ANSWER KEY · QUICK CHECK' : 'ANSWER KEY · DETAILED GUIDE' }}</p>
        <h2>{{ examTitle }} · {{ isQuick ? '参考答案速查' : '参考答案与精讲' }}</h2>
      </header>

      <section
        v-for="item in previewUnits"
        :key="item.unit.id"
        class="full-ans-unit-block"
        :class="`part-${item.unit.part}`"
      >
        <header class="full-ans-unit-head">
          <span class="full-ans-unit-kicker">{{ PART_EN_LABELS[item.unit.part] || item.unit.part.toUpperCase() }}</span>
          <div class="full-ans-unit-title-row">
            <span class="full-ans-rule" aria-hidden="true"></span>
            <h3>{{ item.unit.title }}</h3>
            <span class="full-ans-rule" aria-hidden="true"></span>
          </div>
          <span class="full-ans-mode-pill" :class="{ empty: !item.content }">
            {{ !item.content ? '暂无答案' : isQuick ? '速查' : '精讲' }}
          </span>
        </header>

        <p v-if="!item.content" class="full-ans-empty-unit">该板块暂未生成结构化答案数据。</p>

        <!-- 写作 -->
        <template v-else-if="item.unit.part === 'writing'">
          <section v-if="!isQuick && bilingualRows(item.unit, item.content).length" class="full-ans-card">
            <h4>原题中英文对照</h4>
            <div v-for="(row, rIdx) in bilingualRows(item.unit, item.content)" :key="rIdx" class="full-ans-bilingual-row">
              <div class="full-ans-bilingual-col">
                <span class="full-ans-col-label">英文题目</span>
                <p class="full-ans-en">{{ row.left || '暂无题目原文' }}</p>
              </div>
              <div class="full-ans-bilingual-col">
                <span class="full-ans-col-label">中文译文</span>
                <p class="full-ans-zh">{{ row.right || '暂无题意译文' }}</p>
              </div>
            </div>
          </section>

          <section
            v-if="item.content.task_analysis && (item.content.task_analysis.genre || item.content.task_analysis.prompt_translation_zh || item.content.task_analysis.required_points_zh?.length || item.content.task_analysis.required_title_en || item.content.task_analysis.required_opening_en)"
            class="full-ans-card"
          >
            <h4>审题要点</h4>
            <p v-if="item.content.task_analysis.genre">
              <strong>体裁：</strong>{{ item.content.task_analysis.genre }}
            </p>
            <p v-if="item.content.task_analysis.prompt_translation_zh">
              <strong>题意译文：</strong>{{ item.content.task_analysis.prompt_translation_zh }}
            </p>
            <ul v-if="item.content.task_analysis.required_points_zh?.length">
              <li v-for="(pt, idx) in item.content.task_analysis.required_points_zh" :key="idx">{{ pt }}</li>
            </ul>
            <p v-if="item.content.task_analysis.required_title_en">
              <strong>指定标题：</strong><span class="full-ans-en">{{ item.content.task_analysis.required_title_en }}</span>
            </p>
            <p v-if="item.content.task_analysis.required_opening_en">
              <strong>指定开头：</strong><span class="full-ans-en">{{ item.content.task_analysis.required_opening_en }}</span>
            </p>
          </section>

          <section
            v-if="!isQuick && item.content.writing_plan && (item.content.writing_plan.central_view_zh || item.content.writing_plan.paragraph_outline?.length)"
            class="full-ans-card"
          >
            <h4>行文构思</h4>
            <p v-if="item.content.writing_plan.central_view_zh">
              <strong>中心立意：</strong>{{ item.content.writing_plan.central_view_zh }}
            </p>
            <ol v-if="item.content.writing_plan.paragraph_outline?.length">
              <li v-for="(planItem, idx) in item.content.writing_plan.paragraph_outline" :key="idx">
                {{ planItem.purpose_zh }}
                <span v-if="planItem.key_points_zh?.length" class="full-ans-muted">
                  （{{ planItem.key_points_zh.join('；') }}）
                </span>
              </li>
            </ol>
          </section>

          <section v-if="item.content.sample_essay?.paragraphs?.length" class="full-ans-card">
            <h4>
              参考范文
              <span v-if="item.content.sample_essay.word_count" class="full-ans-tag">
                {{ item.content.sample_essay.word_count }} 词
              </span>
            </h4>
            <p v-if="item.content.sample_essay.title_en" class="full-ans-en-title">
              {{ item.content.sample_essay.title_en }}
            </p>
            <div v-for="p in item.content.sample_essay.paragraphs" :key="p.paragraph_id" class="full-ans-para">
              <p class="full-ans-en">{{ p.text_en }}</p>
              <p v-if="!isQuick && p.translation_zh" class="full-ans-zh">{{ p.translation_zh }}</p>
            </div>
          </section>

          <section v-if="!isQuick && item.content.sentence_analysis?.length" class="full-ans-card">
            <h4>逐句精讲（{{ item.content.sentence_analysis.length }} 句）</h4>
            <div v-for="(s, idx) in item.content.sentence_analysis" :key="s.sentence_id || idx" class="full-ans-sent">
              <p class="full-ans-en"><strong>{{ idx + 1 }}.</strong> {{ s.sentence_en || s.translation_en }}</p>
              <p v-if="s.translation_zh" class="full-ans-zh">{{ s.translation_zh }}</p>
              <p v-for="(g, gi) in s.grammar_notes || []" :key="gi" class="full-ans-note">
                <strong>语法：</strong>{{ g.point_zh }}{{ g.explanation_zh ? `：${g.explanation_zh}` : '' }}
              </p>
            </div>
          </section>
        </template>

        <!-- 翻译 -->
        <template v-else-if="item.unit.part === 'translation'">
          <section v-if="!isQuick && bilingualRows(item.unit, item.content).length" class="full-ans-card">
            <h4>原题与参考译文对照</h4>
            <div v-for="(row, rIdx) in bilingualRows(item.unit, item.content)" :key="rIdx" class="full-ans-bilingual-row">
              <div class="full-ans-bilingual-col">
                <span class="full-ans-col-label">中文原文</span>
                <p>{{ row.left || '暂无原文' }}</p>
              </div>
              <div class="full-ans-bilingual-col">
                <span class="full-ans-col-label">参考译文</span>
                <p class="full-ans-en">{{ row.right || '暂无参考译文' }}</p>
              </div>
            </div>
          </section>

          <section v-else-if="item.content.reference_translation?.length" class="full-ans-card full-ans-callout">
            <h4>参考译文</h4>
            <p v-for="(r, idx) in item.content.reference_translation" :key="idx" class="full-ans-en">
              {{ r.text_en }}
            </p>
          </section>

          <section v-if="!isQuick && item.content.sentence_analysis?.length" class="full-ans-card">
            <h4>逐句精讲（{{ item.content.sentence_analysis.length }} 句）</h4>
            <div v-for="(s, idx) in item.content.sentence_analysis" :key="s.sentence_id || idx" class="full-ans-sent">
              <p v-if="s.translation_zh"><strong>{{ idx + 1 }}. 原句：</strong>{{ s.translation_zh }}</p>
              <p class="full-ans-en"><strong>译文：</strong>{{ s.translation_en || s.sentence_en }}</p>
              <p v-for="(n, ni) in s.translation_notes || []" :key="ni" class="full-ans-note">
                <strong>翻译要点：</strong>{{ n.source_expression_zh }} → {{ n.translation_en }}
                <span v-if="n.explanation_zh">（{{ n.explanation_zh }}）</span>
              </p>
            </div>
          </section>
        </template>

        <!-- 客观题 -->
        <template v-else>
          <div
            v-if="item.content.answers?.length"
            class="full-ans-grid"
            :class="{ 'is-word-grid': item.unit.part === 'reading_a' }"
          >
            <div v-for="ans in item.content.answers" :key="ans.number" class="full-ans-grid-cell">
              <span class="full-ans-grid-main">
                <span class="full-ans-grid-num">{{ ans.number }}.</span>
                <strong class="full-ans-grid-val">{{ ans.option_label || ans.paragraph_label || '—' }}</strong>
              </span>
              <span v-if="ans.word" class="full-ans-grid-word">{{ ans.word }}</span>
            </div>
          </div>

          <template v-if="!isQuick">
            <div v-if="item.content.passage_summary_zh || item.content.summary_zh" class="full-ans-card full-ans-callout">
              <h4>篇目大意</h4>
              <p>{{ item.content.passage_summary_zh || item.content.summary_zh }}</p>
            </div>

            <section v-if="bilingualRows(item.unit, item.content).length" class="full-ans-card">
              <h4>原文中英文对照</h4>
              <div v-for="(row, rIdx) in bilingualRows(item.unit, item.content)" :key="rIdx" class="full-ans-bilingual-row">
                <div class="full-ans-bilingual-col">
                  <span class="full-ans-col-label">{{ row.label }} · 英文原文</span>
                  <p class="full-ans-en">{{ row.left }}</p>
                </div>
                <div class="full-ans-bilingual-col">
                  <span class="full-ans-col-label">{{ row.label }} · 中文译文</span>
                  <p class="full-ans-zh">{{ row.right || '暂无段落译文' }}</p>
                </div>
              </div>
            </section>

            <div v-if="item.unit.part === 'reading_a' && item.content.word_bank_analysis?.length" class="full-ans-card">
              <h4>词库释义总览（{{ item.content.word_bank_analysis.length }} 词）</h4>
              <div class="full-ans-wb-grid">
                <div v-for="wb in item.content.word_bank_analysis" :key="wb.label" class="full-ans-wb-cell">
                  <strong>{{ wb.label }}. {{ wb.word }}</strong>
                  <span v-if="wb.part_of_speech" class="full-ans-muted"> ({{ wb.part_of_speech }})</span>
                  <p>{{ wb.meaning_in_context_zh }}</p>
                </div>
              </div>
            </div>

            <section v-for="ans in item.content.answers || []" :key="ans.number" class="full-ans-card">
              <div class="full-ans-q-head">
                <strong>第 {{ ans.number }} 题 · 答案：{{ ans.option_label || ans.paragraph_label || '—' }}{{ ans.word ? ` · ${ans.word}` : '' }}</strong>
                <span v-if="ans.question_type" class="full-ans-tag">
                  {{ QUESTION_TYPE_LABELS[ans.question_type] || ans.question_type }}
                </span>
              </div>

              <div
                v-if="findQuestion(item.unit, ans.number)?.text || ans.question_translation_zh || ans.statement_translation_zh"
                class="full-ans-stem-box"
              >
                <p v-if="findQuestion(item.unit, ans.number)?.text" class="full-ans-en">
                  <strong>原题：</strong>{{ findQuestion(item.unit, ans.number)?.text }}
                </p>
                <p v-if="ans.question_translation_zh || ans.statement_translation_zh" class="full-ans-zh">
                  <strong>译文：</strong>{{ ans.question_translation_zh || ans.statement_translation_zh }}
                </p>
              </div>

              <p v-if="ans.word && ans.meaning_in_context_zh"><strong>语境词义：</strong>{{ ans.meaning_in_context_zh }}</p>
              <p v-if="ans.grammar?.reason_zh">
                <strong>语法线索：</strong>{{ ans.grammar.reason_zh }}
              </p>
              <p v-if="ans.explanation_zh || ans.context_reason_zh">
                <strong>解析：</strong>{{ ans.explanation_zh || ans.context_reason_zh }}
              </p>
              <p v-for="(m, mi) in ans.paraphrase_matches || []" :key="mi" class="full-ans-note">
                <strong>同义替换：</strong>{{ m.statement_phrase }} ↔ {{ m.paragraph_phrase }}（{{ m.meaning_zh }}）
              </p>
              <blockquote v-for="(ev, ei) in ans.evidence || []" :key="ei" class="full-ans-quote">
                <span class="full-ans-col-label">原文依据</span>
                <p class="full-ans-en">{{ ev.quote }}</p>
                <p v-if="ev.translation_zh" class="full-ans-zh">{{ ev.translation_zh }}</p>
              </blockquote>

              <ul v-if="ans.options_analysis?.length" class="full-ans-opts">
                <li v-for="opt in ans.options_analysis" :key="opt.label">
                  <strong>{{ opt.label }} ({{ opt.error_type === null ? '✓ 正确' : `✗ ${ERROR_TYPE_LABELS[opt.error_type || ''] || '干扰'}` }})：</strong>
                  <span v-if="findQuestion(item.unit, ans.number)?.options?.find((o) => o.label === opt.label)?.content" class="full-ans-en">
                    {{ findQuestion(item.unit, ans.number)?.options?.find((o) => o.label === opt.label)?.content }}
                  </span>
                  <span class="full-ans-zh">
                    {{ [opt.translation_zh, opt.reason_zh].filter(Boolean).join(' — ') }}
                  </span>
                </li>
              </ul>
              <ul v-else-if="ans.distractors?.length" class="full-ans-opts">
                <li v-for="(d, di) in ans.distractors" :key="di">
                  <strong>易混项 {{ [d.option_label || d.paragraph_label, d.word].filter(Boolean).join(' ') }}：</strong>
                  <span>{{ d.reason_zh }}</span>
                </li>
              </ul>
            </section>
          </template>
        </template>
      </section>
      </article>
    </div>
  </section>
</template>

<style scoped>
.full-ans-preview {
  display: flex;
  flex-direction: column;
  flex: 1;
  height: 100%;
  min-height: 0;
  background: #fcfcfa;
}
.full-ans-preview-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 14px;
  border-bottom: 1px solid #e2e7dc;
  background: #f5f7f2;
  flex-shrink: 0;
}
.full-ans-bar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}
.full-ans-mode-switch {
  display: inline-flex;
  padding: 3px;
  gap: 3px;
  border: 1px solid #cbd5c2;
  border-radius: 8px;
  background: #e8ede3;
}
.full-ans-mode-switch button {
  border: 0;
  border-radius: 6px;
  background: transparent;
  padding: 5px 14px;
  font-size: 12.5px;
  font-weight: 500;
  color: #4f6346;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;
}
.full-ans-mode-switch button:hover:not(.active) {
  color: #1f4d38;
  background: rgba(255, 255, 255, 0.55);
}
.full-ans-mode-switch button:focus-visible {
  outline: 2px solid #1f4d38;
  outline-offset: 1px;
}
.full-ans-mode-switch button.active {
  background: #1f4d38;
  color: #ffffff;
  font-weight: 600;
  box-shadow: 0 1px 3px rgba(24, 60, 52, 0.25);
}
.full-ans-preview-hint {
  font-size: 12px;
  color: #637754;
}
.full-ans-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 24px;
  color: #637754;
  text-align: center;
}
.full-ans-empty h3 {
  margin: 0;
  font-size: 16px;
  color: #1f4d38;
}
.full-ans-preview-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-gutter: stable;
  padding: 24px;
  background: #eff2ea;
}
.full-ans-paper {
  width: 100%;
  max-width: 210mm;
  min-height: 297mm;
  margin: 0 auto;
  background: #fff;
  padding: 40px 44px;
  box-shadow: 0 3px 14px #273b2020;
  border-radius: 2px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 18px;
  overflow-wrap: anywhere;
}
.full-ans-doc-header {
  text-align: center;
  padding: 10px 12px 14px;
  border-bottom: 1px solid #dce2d6;
}
.full-ans-doc-kicker {
  margin: 0 0 4px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.14em;
  color: #6b7d60;
}
.full-ans-doc-header h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: #1b3829;
}
.full-ans-unit-block {
  --mod-accent: #1f4d38;
  --mod-bg: #eef4ef;
  --mod-border: #c9d8cd;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 4px;
}
.full-ans-unit-block.part-writing {
  --mod-accent: #9a5b13;
  --mod-bg: #fdf5e9;
  --mod-border: #ebd2ad;
}
.full-ans-unit-block.part-listening {
  --mod-accent: #14646c;
  --mod-bg: #ecf6f7;
  --mod-border: #bfe0e3;
}
.full-ans-unit-block.part-reading_a {
  --mod-accent: #1f5d38;
  --mod-bg: #edf5ef;
  --mod-border: #c4decb;
}
.full-ans-unit-block.part-reading_b {
  --mod-accent: #35528c;
  --mod-bg: #eff3fb;
  --mod-border: #c6d4ee;
}
.full-ans-unit-block.part-reading_c {
  --mod-accent: #2b5e50;
  --mod-bg: #edf5f3;
  --mod-border: #c2ddd6;
}
.full-ans-unit-block.part-translation {
  --mod-accent: #6c3e75;
  --mod-bg: #f6eff8;
  --mod-border: #dcc6e1;
}
.full-ans-empty-unit {
  margin: 4px 0 0;
  text-align: center;
  font-size: 12.5px;
  color: #6b7d60;
}
.full-ans-unit-head {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
  padding-bottom: 10px;
  margin-bottom: 2px;
  border-bottom: 1px dashed var(--mod-border);
  text-align: center;
}
.full-ans-unit-kicker {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--mod-bg);
  border: 1px solid var(--mod-border);
  color: var(--mod-accent);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.1em;
}
.full-ans-unit-title-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  width: 100%;
}
.full-ans-rule {
  flex: 1;
  max-width: 72px;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--mod-border), transparent);
}
.full-ans-unit-head h3 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: var(--mod-accent);
}
.full-ans-mode-pill {
  position: absolute;
  top: 0;
  right: 0;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--mod-bg);
  color: var(--mod-accent);
  border: 1px solid var(--mod-border);
  font-weight: 600;
}
.full-ans-mode-pill.empty {
  background: #f1f2ef;
  border-color: #dcded8;
  color: #6b7d60;
}
.full-ans-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;
}
.full-ans-grid.is-word-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.full-ans-grid-cell {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 10px;
  border: 1px solid var(--mod-border);
  border-radius: 6px;
  background: var(--mod-bg);
}
.full-ans-grid.is-word-grid .full-ans-grid-cell {
  justify-content: space-between;
}
.full-ans-grid-main {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  flex-shrink: 0;
}
.full-ans-grid-num {
  font-size: 12px;
  color: #5b6955;
}
.full-ans-grid-val {
  font-size: 13.5px;
  color: var(--mod-accent);
}
.full-ans-grid-word {
  font-size: 12px;
  color: #364730;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.full-ans-card {
  background: #fff;
  border: 1px solid #e2e7dc;
  border-radius: 8px;
  padding: 13px 15px;
  font-size: 13px;
  line-height: 1.85;
}
.full-ans-card h4 {
  margin: 0 0 8px;
  font-size: 13.5px;
  color: var(--mod-accent);
  display: flex;
  align-items: center;
  gap: 6px;
}
.full-ans-card p {
  margin: 6px 0;
}
.full-ans-card ul,
.full-ans-card ol {
  margin: 4px 0;
  padding-left: 18px;
}
.full-ans-callout {
  border-left: 3px solid var(--mod-accent);
  background: var(--mod-bg);
}
.full-ans-bilingual-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px dashed #e2e7dc;
}
.full-ans-bilingual-row:first-of-type {
  border-top: 0;
  padding-top: 2px;
}
.full-ans-bilingual-col {
  min-width: 0;
}
.full-ans-col-label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  color: #637754;
  margin-bottom: 2px;
}
.full-ans-stem-box {
  margin: 6px 0;
  padding: 7px 10px;
  border-radius: 6px;
  background: #f8faf6;
  border: 1px solid #e5ebe0;
}
.full-ans-q-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
  color: var(--mod-accent);
}
.full-ans-tag {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 4px;
  background: #eef2ea;
  color: #466045;
}
.full-ans-en-title {
  font-weight: 600;
  color: #1f2b1d;
}
.full-ans-para + .full-ans-para,
.full-ans-sent + .full-ans-sent {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed #e2e7dc;
}
.full-ans-zh,
.full-ans-muted {
  color: #526747;
  font-size: 12.5px;
}
.full-ans-note {
  font-size: 12.5px;
  color: #384a33;
}
.full-ans-quote {
  margin: 8px 0;
  padding: 8px 12px;
  border-left: 3px solid var(--mod-accent);
  background: var(--mod-bg);
  border-radius: 0 6px 6px 0;
  line-height: 1.85;
}
.full-ans-quote p {
  margin: 4px 0;
}
.full-ans-opts {
  margin-top: 6px;
  font-size: 12.5px;
}
.full-ans-opts li + li {
  margin-top: 4px;
}
.full-ans-wb-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}
.full-ans-wb-cell {
  border: 1px solid #e2e7dc;
  border-radius: 6px;
  padding: 6px 8px;
  background: #fafbf8;
  font-size: 12px;
}
.full-ans-wb-cell p {
  margin: 2px 0 0;
  color: #4c5e44;
}
@media (max-width: 960px) {
  .full-ans-preview-hint {
    display: none;
  }
}
@media (max-width: 700px) {
  .full-ans-preview-body {
    padding: 12px;
  }
  .full-ans-paper {
    padding: 22px 18px;
    min-height: auto;
  }
}
</style>
