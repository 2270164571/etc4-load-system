<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import type { AnswerContent, AnswerMaterial, AnswerResult, AnswerWorkspace } from '../../../../api/answer-types'
import type { Part } from '../../../../api/types'
import { answersApi } from '../../../../api/modules/answers'
import ReadingAStructuredView from '../../community/override/components/ReadingAStructuredView.vue'
import '../../community/override/styles/override-modules.css'

const props = defineProps<{
  examId: string
  parts: Part[]
  answerMode?: 'quick' | 'detailed'
}>()
const isQuick = computed(() => props.answerMode === 'quick')

const loading = ref(false)
const error = ref('')
const workspace = ref<AnswerWorkspace | null>(null)
const activeUnitId = ref<string>('all')

function resolveAnswerObj(rawInput: AnswerResult | null | undefined): AnswerContent | null {
  if (!rawInput || typeof rawInput !== 'object') return null
  return rawInput.passages?.length && !rawInput.answers?.length ? rawInput.passages[0] : rawInput
}

function bilingualRows(unit: AnswerMaterial, content: AnswerContent | null) {
  if (!content) return []
  if (unit.part === 'translation') {
    const refs = content.reference_translation || []
    return unit.paragraphs.map((p, idx) => {
      const match =
        refs.find((r) => r.paragraph_index === p.index) ||
        refs.find((r) => r.paragraph_index === idx) ||
        refs[idx]
      return { label: p.label || `第 ${idx + 1} 段`, left: p.text, right: match?.text_en?.trim() || '' }
    })
  }
  if (unit.part === 'writing') {
    const left = unit.paragraphs.map((p) => (p.label ? `[${p.label}] ${p.text}` : p.text)).join('\n\n')
    const right = content.task_analysis?.prompt_translation_zh?.trim() || ''
    return left || right ? [{ label: '写作题目', left, right }] : []
  }
  const analyses = content.paragraph_analysis || []
  return unit.paragraphs.map((p, idx) => {
    const match =
      analyses.find((a) => a.paragraph_index === p.index) ||
      (p.label ? analyses.find((a) => a.label === p.label) : undefined) ||
      analyses[idx]
    return { label: p.label || `第 ${idx + 1} 段`, left: p.text, right: match?.translation_zh?.trim() || '' }
  })
}

function findQuestion(unit: AnswerMaterial, number: number) {
  return unit.questions?.find((q) => q.number === number) || null
}

const filteredUnits = computed(() => {
  if (!workspace.value) return []
  return workspace.value.units.filter((u) => props.parts.includes(u.part as Part))
})

const unitItems = computed(() => {
  const docs = workspace.value?.documents || {}
  return filteredUnits.value.map((unit: AnswerMaterial) => {
    const doc = docs[unit.id]
    const content = resolveAnswerObj(doc?.result)
    return {
      unit,
      doc,
      content,
      hasContent: Boolean(content),
    }
  })
})

const visibleItems = computed(() => {
  if (activeUnitId.value === 'all') return unitItems.value
  return unitItems.value.filter((item) => item.unit.id === activeUnitId.value)
})

const hasAnyAnswer = computed(() => unitItems.value.some((item) => item.hasContent))

async function loadWorkspace(id: string) {
  if (!id) {
    workspace.value = null
    return
  }
  loading.value = true
  error.value = ''
  activeUnitId.value = 'all'
  try {
    workspace.value = await answersApi.workspace(id)
  } catch (err) {
    error.value = (err as Error).message
    workspace.value = null
  } finally {
    loading.value = false
  }
}

watch(
  () => props.examId,
  (id) => {
    void loadWorkspace(id)
  },
  { immediate: true },
)

watch(filteredUnits, (list) => {
  if (activeUnitId.value !== 'all' && !list.some((u) => u.id === activeUnitId.value)) {
    activeUnitId.value = 'all'
  }
})
</script>

<template>
  <div class="answer-preview-pane" role="tabpanel" aria-labelledby="answer-preview-tab">
    <div v-if="!examId" class="preview-empty">
      <p>请先选择一套试卷，即可阅览所选模块的结构化答案与解析。</p>
    </div>
    <div v-else-if="!parts.length" class="preview-empty">
      <p>请在左侧勾选至少一个需要导出的模块。</p>
    </div>
    <div v-else-if="loading" class="preview-empty">
      <span class="spinner"></span>
      <p>正在加载结构化答案数据…</p>
    </div>
    <div v-else-if="error" class="preview-empty">
      <p>{{ error }}</p>
      <button type="button" class="secondary-button" @click="loadWorkspace(examId)">重试</button>
    </div>
    <template v-else>
      <div class="ans-prev-bar">
        <div class="ans-prev-tabs" role="tablist" aria-label="按所选模块切换答案">
          <button
            type="button"
            role="tab"
            :aria-selected="activeUnitId === 'all'"
            class="ans-prev-tab"
            :class="{ active: activeUnitId === 'all' }"
            @click="activeUnitId = 'all'"
          >
            全部已选模块 ({{ unitItems.length }})
          </button>
          <button
            v-for="item in unitItems"
            :key="item.unit.id"
            type="button"
            role="tab"
            :aria-selected="activeUnitId === item.unit.id"
            class="ans-prev-tab"
            :class="{ active: activeUnitId === item.unit.id, missing: !item.hasContent }"
            @click="activeUnitId = item.unit.id"
          >
            {{ item.unit.title }}
          </button>
        </div>
        <RouterLink :to="`/answers/${encodeURIComponent(examId)}`" class="text-button ans-prev-link">前往答案工作区 ↗</RouterLink>
      </div>

      <div v-if="!unitItems.length" class="preview-empty">
        <p>当前勾选的模块暂无对应的答案单元。</p>
      </div>
      <div v-else class="ans-prev-scroll mod-answer-view" tabindex="0" aria-label="答案阅览滚动区域">
        <p v-if="!hasAnyAnswer" class="ans-prev-empty-banner">
          当前所选模块尚未生成或同步结构化答案数据；可在「答案与解析」页面生成，或等待官方发布答案更新。
        </p>

        <section v-for="item in visibleItems" :key="item.unit.id" class="ans-prev-unit">
          <header class="ans-prev-unit-head">
            <h3>{{ item.unit.title }}</h3>
            <span class="ans-prev-badge" :class="{ empty: !item.hasContent }">
              {{ item.hasContent ? '已就绪' : '暂无答案数据' }}
            </span>
          </header>

          <template v-if="item.content">
            <div v-if="item.unit.part === 'writing'" class="mod-answer-cards">
              <div v-if="!isQuick && bilingualRows(item.unit, item.content).length" class="mod-card">
                <h3>原题中英文对照</h3>
                <div v-for="(row, rIdx) in bilingualRows(item.unit, item.content)" :key="rIdx" class="ans-bilingual-row">
                  <div class="ans-bilingual-col">
                    <span class="ans-col-label">英文题目</span>
                    <p class="mod-en">{{ row.left || '暂无题目原文' }}</p>
                  </div>
                  <div class="ans-bilingual-col">
                    <span class="ans-col-label">中文译文</span>
                    <p class="mod-zh">{{ row.right || '暂无题意译文' }}</p>
                  </div>
                </div>
              </div>
              <div
                v-if="item.content.task_analysis && (item.content.task_analysis.genre || item.content.task_analysis.prompt_translation_zh || item.content.task_analysis.required_points_zh?.length || item.content.task_analysis.required_title_en || item.content.task_analysis.required_opening_en)"
                class="mod-card"
              >
                <h3>审题要点</h3>
                <p v-if="item.content.task_analysis.genre"><strong>体裁：</strong>{{ item.content.task_analysis.genre }}</p>
                <p v-if="item.content.task_analysis.prompt_translation_zh">
                  <strong>题意译文：</strong>{{ item.content.task_analysis.prompt_translation_zh }}
                </p>
                <ul v-if="item.content.task_analysis.required_points_zh?.length">
                  <li v-for="(pt, idx) in item.content.task_analysis.required_points_zh" :key="idx">{{ pt }}</li>
                </ul>
                <p v-if="item.content.task_analysis.required_title_en">
                  <strong>指定标题：</strong><span class="mod-en">{{ item.content.task_analysis.required_title_en }}</span>
                </p>
                <p v-if="item.content.task_analysis.required_opening_en">
                  <strong>指定开头：</strong><span class="mod-en">{{ item.content.task_analysis.required_opening_en }}</span>
                </p>
              </div>
              <div v-if="item.content.sample_essay?.paragraphs?.length" class="mod-card">
                <h3>
                  参考范文
                  <span v-if="item.content.sample_essay.word_count" class="mod-badge">
                    {{ item.content.sample_essay.word_count }} 词
                  </span>
                </h3>
                <h4 v-if="item.content.sample_essay.title_en" class="mod-essay-title">
                  {{ item.content.sample_essay.title_en }}
                </h4>
                <div v-for="p in item.content.sample_essay.paragraphs" :key="p.paragraph_id" class="mod-essay-para">
                  <p class="mod-en">{{ p.text_en }}</p>
                  <p v-if="!isQuick && p.translation_zh" class="mod-zh">{{ p.translation_zh }}</p>
                </div>
              </div>
            </div>

            <div v-else-if="item.unit.part === 'translation'" class="mod-answer-cards">
              <div v-if="!isQuick && bilingualRows(item.unit, item.content).length" class="mod-card">
                <h3>原题与参考译文对照</h3>
                <div v-for="(row, rIdx) in bilingualRows(item.unit, item.content)" :key="rIdx" class="ans-bilingual-row">
                  <div class="ans-bilingual-col">
                    <span class="ans-col-label">中文原文</span>
                    <p>{{ row.left || '暂无原文' }}</p>
                  </div>
                  <div class="ans-bilingual-col">
                    <span class="ans-col-label">参考译文</span>
                    <p class="mod-en">{{ row.right || '暂无参考译文' }}</p>
                  </div>
                </div>
              </div>
              <div v-else-if="item.content.reference_translation?.length" class="mod-card">
                <h3>参考译文</h3>
                <p v-for="r in item.content.reference_translation" :key="r.paragraph_index" class="mod-en">
                  {{ r.text_en }}
                </p>
              </div>
              <div v-if="!isQuick && item.content.sentence_analysis?.length" class="mod-card">
                <h3>逐句解析（{{ item.content.sentence_analysis.length }} 句）</h3>
                <div v-for="s in item.content.sentence_analysis" :key="s.sentence_id" class="mod-sent-row">
                  <p v-if="s.translation_zh" class="mod-zh">{{ s.translation_zh }}</p>
                  <p class="mod-en">{{ s.translation_en || s.sentence_en }}</p>
                </div>
              </div>
            </div>

            <div v-else-if="isQuick" class="ans-quick-grid" :class="{ 'is-word-grid': item.unit.part === 'reading_a' }">
              <div v-for="ans in item.content.answers || []" :key="ans.number" class="ans-quick-cell">
                <span class="ans-quick-main">
                  <span class="ans-quick-num">{{ ans.number }}.</span>
                  <strong class="ans-quick-val">{{ ans.option_label || ans.paragraph_label || '—' }}</strong>
                </span>
                <span v-if="ans.word" class="ans-quick-word">{{ ans.word }}</span>
              </div>
            </div>

            <ReadingAStructuredView
              v-else-if="item.unit.part === 'reading_a'"
              :unit="item.unit"
              :content="item.content"
            />

            <div v-else class="mod-answer-cards">
              <div v-if="item.content.passage_summary_zh || item.content.summary_zh" class="mod-card">
                <h3>篇目大意</h3>
                <p>{{ item.content.passage_summary_zh || item.content.summary_zh }}</p>
              </div>
              <div v-if="bilingualRows(item.unit, item.content).length" class="mod-card">
                <h3>原文中英文对照</h3>
                <div v-for="(row, rIdx) in bilingualRows(item.unit, item.content)" :key="rIdx" class="ans-bilingual-row">
                  <div class="ans-bilingual-col">
                    <span class="ans-col-label">{{ row.label }} · 英文原文</span>
                    <p class="mod-en">{{ row.left }}</p>
                  </div>
                  <div class="ans-bilingual-col">
                    <span class="ans-col-label">{{ row.label }} · 中文译文</span>
                    <p class="mod-zh">{{ row.right || '暂无段落译文' }}</p>
                  </div>
                </div>
              </div>
              <div v-for="ans in item.content.answers || []" :key="ans.number" class="mod-card">
                <div class="mod-q-head">
                  <strong>第 {{ ans.number }} 题</strong>
                  <span class="mod-ans-pill">
                    {{ ans.option_label || ans.paragraph_label || '—' }}{{ ans.word ? ` · ${ans.word}` : '' }}
                  </span>
                </div>
                <div v-if="findQuestion(item.unit, ans.number)?.text || ans.question_translation_zh || ans.statement_translation_zh" class="ans-stem-box">
                  <p v-if="findQuestion(item.unit, ans.number)?.text" class="mod-en">
                    <strong>原题：</strong>{{ findQuestion(item.unit, ans.number)?.text }}
                  </p>
                  <p v-if="ans.question_translation_zh || ans.statement_translation_zh" class="mod-zh">
                    <strong>译文：</strong>{{ ans.question_translation_zh || ans.statement_translation_zh }}
                  </p>
                </div>
                <p v-if="ans.explanation_zh || ans.context_reason_zh" class="mod-explain">
                  {{ ans.explanation_zh || ans.context_reason_zh }}
                </p>
                <ul v-if="ans.options_analysis?.length" class="ans-opts-list">
                  <li v-for="opt in ans.options_analysis" :key="opt.label">
                    <strong>{{ opt.label }}：</strong>
                    <span v-if="findQuestion(item.unit, ans.number)?.options?.find((o) => o.label === opt.label)?.content" class="mod-en">
                      {{ findQuestion(item.unit, ans.number)?.options?.find((o) => o.label === opt.label)?.content }}
                    </span>
                    <span class="mod-zh"> — {{ [opt.translation_zh, opt.reason_zh].filter(Boolean).join('；') }}</span>
                  </li>
                </ul>
                <div v-if="ans.evidence?.length" class="mod-evidences">
                  <p v-for="(ev, idx) in ans.evidence" :key="idx">
                    <strong>原文依据：</strong>{{ ev.quote }}
                    <span v-if="ev.translation_zh" class="mod-zh">（{{ ev.translation_zh }}）</span>
                  </p>
                </div>
              </div>
            </div>
          </template>

          <p v-else class="small muted" style="margin: 6px 0 0">该模块暂无结构化答案数据，导出时将自动跳过。</p>
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.ans-prev-pane-tail {}
.ans-quick-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;
}
.ans-quick-grid.is-word-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.ans-quick-cell {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 10px;
  border: 1px solid #d7dfd0;
  border-radius: 6px;
  background: #f8faf5;
}
.ans-quick-grid.is-word-grid .ans-quick-cell {
  justify-content: space-between;
}
.ans-quick-main {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  flex-shrink: 0;
}
.ans-quick-num {
  font-size: 12px;
  color: #637754;
}
.ans-quick-val {
  font-size: 13.5px;
  color: var(--green);
}
.ans-quick-word {
  font-size: 12px;
  color: #364730;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ans-bilingual-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px dashed #e2e7dc;
}
.ans-bilingual-row:first-of-type {
  border-top: 0;
  padding-top: 2px;
}
.ans-bilingual-col {
  min-width: 0;
}
.ans-col-label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  color: #637754;
  margin-bottom: 2px;
}
.ans-stem-box {
  margin: 6px 0;
  padding: 7px 10px;
  border-radius: 6px;
  background: #f8faf6;
  border: 1px solid #e5ebe0;
}
.ans-opts-list {
  margin: 6px 0 0;
  padding-left: 18px;
  font-size: 12.5px;
}
.ans-opts-list li + li {
  margin-top: 4px;
}
:deep(.mod-card) {
  line-height: 1.85;
}
:deep(.mod-card p) {
  margin-block: 6px;
}
.answer-preview-pane {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #fcfcfa;
}
.ans-prev-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--line);
  background: #f5f7f1;
  flex-wrap: wrap;
  flex-shrink: 0;
}
.ans-prev-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.ans-prev-tab {
  border: 1px solid #d5dcd0;
  background: #fff;
  color: var(--muted);
  border-radius: 999px;
  padding: 4px 11px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.ans-prev-tab.active {
  background: var(--green);
  border-color: var(--green);
  color: #fff;
}
.ans-prev-tab.missing:not(.active) {
  opacity: 0.72;
}
.ans-prev-link {
  font-size: 12px;
  text-decoration: none;
}
.ans-prev-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.ans-prev-empty-banner {
  margin: 0;
  padding: 10px 14px;
  border-radius: 8px;
  background: #fdf3e2;
  border: 1px solid #efd5a6;
  color: #8c5310;
  font-size: 13px;
}
.ans-prev-unit {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.ans-prev-unit-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--line);
}
.ans-prev-unit-head h3 {
  margin: 0;
  font-size: 15px;
  color: var(--ink);
}
.ans-prev-badge {
  font-size: 11.5px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  background: #e8f3ec;
  color: #1f5c43;
}
.ans-prev-badge.empty {
  background: #eff2eb;
  color: var(--muted);
}
</style>
