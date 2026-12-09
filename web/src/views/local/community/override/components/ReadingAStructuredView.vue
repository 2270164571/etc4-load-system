<script setup lang="ts">
import { computed } from 'vue'
import type { AnswerContent, AnswerMaterial, QuestionAnswer, WordNote } from '../../../../../api/answer-types'
import { posLabel } from '../../../answers/composables/answerLabels'

const props = defineProps<{
  unit: AnswerMaterial
  content: AnswerContent
}>()

const summaryText = computed(() => (props.content.passage_summary_zh || props.content.summary_zh || '').trim())

const wordBankByLabel = computed(() => {
  const map = new Map<string, string>()
  for (const opt of props.unit.source?.word_bank || []) {
    if (opt.label) map.set(opt.label.trim().toUpperCase(), opt.content || '')
  }
  for (const note of props.content.word_bank_analysis || []) {
    if (note.label && (note.word || note.term_en)) {
      const key = note.label.trim().toUpperCase()
      if (!map.has(key)) map.set(key, note.word || note.term_en || '')
    }
  }
  return map
})

interface MergedQuestionRow {
  number: number
  answer: QuestionAnswer | null
  optionLabel: string
  word: string
  answered: boolean
}

const orderedQuestions = computed<MergedQuestionRow[]>(() => {
  const ansMap = new Map<number, QuestionAnswer>()
  for (const a of props.content.answers || []) {
    ansMap.set(Number(a.number), a)
  }

  const nums = props.unit.questions?.length
    ? props.unit.questions.map(q => q.number)
    : Array.from(ansMap.keys()).sort((a, b) => a - b)

  return nums.map(num => {
    const ans = ansMap.get(num) || null
    const optionLabel = (ans?.option_label || '').trim().toUpperCase()
    const word = (ans?.word || (optionLabel ? wordBankByLabel.value.get(optionLabel) : '') || '').trim()
    const answered = Boolean(
      optionLabel ||
        word ||
        ans?.meaning_in_context_zh?.trim() ||
        ans?.context_reason_zh?.trim() ||
        ans?.explanation_zh?.trim() ||
        ans?.grammar?.reason_zh?.trim(),
    )
    return { number: num, answer: ans, optionLabel, word, answered }
  })
})

const answeredCount = computed(() => orderedQuestions.value.filter(q => q.answered).length)

interface WordBankItem {
  label: string
  word: string
  pos: string
  form: string
  meaning: string
  usage: string
  usedBy: number[]
}

const wordBankItems = computed<WordBankItem[]>(() => {
  const notes = props.content.word_bank_analysis || []
  const noteMap = new Map<string, WordNote>()
  for (const n of notes) {
    if (n.label) noteMap.set(n.label.trim().toUpperCase(), n)
  }

  const usageMap = new Map<string, number[]>()
  for (const q of orderedQuestions.value) {
    if (!q.optionLabel) continue
    const list = usageMap.get(q.optionLabel) || []
    list.push(q.number)
    usageMap.set(q.optionLabel, list)
  }

  const bank = props.unit.source?.word_bank || []
  if (bank.length) {
    return bank.map(opt => {
      const label = opt.label.trim().toUpperCase()
      const note = noteMap.get(label)
      return {
        label,
        word: (opt.content || note?.word || note?.term_en || '').trim(),
        pos: note?.part_of_speech ? posLabel(note.part_of_speech) : '',
        form: note?.form ? posLabel(note.form) : '',
        meaning: (note?.meaning_in_context_zh || note?.meanings_zh?.join('；') || '').trim(),
        usage: (note?.usage_zh || '').trim(),
        usedBy: usageMap.get(label) || [],
      }
    })
  }

  return notes.map((note, idx) => {
    const label = (note.label || String.fromCharCode(65 + idx)).trim().toUpperCase()
    return {
      label,
      word: (note.word || note.term_en || '').trim(),
      pos: note.part_of_speech ? posLabel(note.part_of_speech) : '',
      form: note.form ? posLabel(note.form) : '',
      meaning: (note.meaning_in_context_zh || note.meanings_zh?.join('；') || '').trim(),
      usage: (note.usage_zh || '').trim(),
      usedBy: usageMap.get(label) || [],
    }
  })
})

const usedWordCount = computed(() => wordBankItems.value.filter(item => item.usedBy.length > 0).length)
const paragraphAnalyses = computed(() => props.content.paragraph_analysis || [])

function paragraphTag(paragraphIndex?: number): string {
  if (typeof paragraphIndex !== 'number' || Number.isNaN(paragraphIndex) || paragraphIndex < 0) return ''
  return props.unit.paragraphs[paragraphIndex]?.label || `第 ${paragraphIndex + 1} 段`
}

function scrollToQuestion(num: number) {
  const el = document.getElementById(`ra-question-${num}`)
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}
</script>

<template>
  <div class="mod-answer-cards mod-ra-structured">
    <!-- 1. 答案速览 -->
    <section v-if="orderedQuestions.length" class="mod-card mod-ra-overview-card" aria-label="选词填空答案速览">
      <div class="mod-ra-section-head">
        <h3>答案速览</h3>
        <span class="mod-badge">已解析 {{ answeredCount }} / {{ orderedQuestions.length }} 题</span>
      </div>
      <div class="mod-ra-quick-grid">
        <button
          v-for="row in orderedQuestions"
          :key="row.number"
          type="button"
          class="mod-ra-quick-cell"
          :class="{ 'is-empty': !row.optionLabel }"
          :title="`跳转到第 ${row.number} 题`"
          @click="scrollToQuestion(row.number)"
        >
          <span class="mod-ra-quick-num">{{ row.number }}</span>
          <span class="mod-ra-quick-val">
            <template v-if="row.optionLabel || row.word">
              <strong>{{ row.optionLabel || '?' }}</strong>
              <span v-if="row.word" class="mod-ra-quick-word">{{ row.word }}</span>
            </template>
            <template v-else>待录入</template>
          </span>
        </button>
      </div>
    </section>

    <!-- 2. 篇目大意 -->
    <section v-if="summaryText" class="mod-card">
      <h3>篇目大意</h3>
      <p>{{ summaryText }}</p>
    </section>

    <!-- 3. 逐题解析 -->
    <section
      v-for="row in orderedQuestions"
      :id="`ra-question-${row.number}`"
      :key="row.number"
      class="mod-card mod-ra-q-card"
    >
      <div class="mod-q-head">
        <div class="mod-ra-q-title">
          <strong>第 {{ row.number }} 题</strong>
          <span v-if="row.answer?.meaning_in_context_zh" class="mod-ra-meaning-chip">
            语境词义：{{ row.answer.meaning_in_context_zh }}
          </span>
        </div>
        <span class="mod-ans-pill" :class="{ 'is-missing': !row.optionLabel }">
          {{ row.optionLabel || '待录入' }}{{ row.word ? ` · ${row.word}` : '' }}
        </span>
      </div>

      <template v-if="row.answer && row.answered">
        <div v-if="row.answer.grammar && (row.answer.grammar.required_part_of_speech || row.answer.grammar.required_form || row.answer.grammar.reason_zh)" class="mod-ra-subblock mod-ra-grammar">
          <div class="mod-ra-subhead">
            <span class="mod-ra-sublabel">语法线索</span>
            <div class="mod-ra-tags">
              <span v-if="row.answer.grammar.required_part_of_speech" class="mod-ra-tag">
                {{ posLabel(row.answer.grammar.required_part_of_speech) }}
              </span>
              <span v-if="row.answer.grammar.required_form" class="mod-ra-tag">
                {{ posLabel(row.answer.grammar.required_form) }}
              </span>
            </div>
          </div>
          <p v-if="row.answer.grammar.reason_zh" class="mod-explain">{{ row.answer.grammar.reason_zh }}</p>
        </div>

        <div v-if="row.answer.context_reason_zh || row.answer.explanation_zh" class="mod-ra-subblock">
          <span class="mod-ra-sublabel">语境依据</span>
          <p class="mod-explain">{{ row.answer.context_reason_zh || row.answer.explanation_zh }}</p>
        </div>

        <div v-if="row.answer.evidence?.length" class="mod-evidences">
          <p v-for="(ev, idx) in row.answer.evidence" :key="idx">
            <strong>依据<template v-if="paragraphTag(ev.paragraph_index)">（{{ paragraphTag(ev.paragraph_index) }}）</template>：</strong>
            <span class="mod-en">{{ ev.quote }}</span>
            <span v-if="ev.translation_zh" class="mod-zh">（{{ ev.translation_zh }}）</span>
          </p>
        </div>

        <div v-if="row.answer.distractors?.length" class="mod-ra-distractors">
          <span class="mod-ra-sublabel">易混项辨析</span>
          <ul>
            <li v-for="(d, idx) in row.answer.distractors" :key="idx">
              <strong v-if="d.option_label || d.paragraph_label || d.word">
                {{ [d.option_label || d.paragraph_label, d.word].filter(Boolean).join(' ') }}：
              </strong>
              <span>{{ d.reason_zh }}</span>
            </li>
          </ul>
        </div>
      </template>

      <p v-else class="mod-zh mod-ra-empty-note">本题尚未录入解析，可切换至「Markdown 修订」补充或使用「生成答案」。</p>
    </section>

    <!-- 4. 词库全词解析 -->
    <details v-if="wordBankItems.length" class="mod-card mod-ra-details" open>
      <summary class="mod-ra-details-summary">
        <span class="mod-ra-details-title">词库语境词义（A–O）</span>
        <span class="mod-badge">{{ wordBankItems.length }} 词 · 已选 {{ usedWordCount }}</span>
      </summary>
      <div class="mod-ra-wordbank-grid">
        <article
          v-for="item in wordBankItems"
          :key="item.label"
          class="mod-ra-wordbank-card"
          :class="{ 'is-used': item.usedBy.length > 0 }"
        >
          <header class="mod-ra-wb-head">
            <span class="mod-ra-wb-letter">{{ item.label }}</span>
            <strong class="mod-ra-wb-word">{{ item.word || '—' }}</strong>
            <span class="mod-ra-wb-use" :class="{ 'is-used': item.usedBy.length > 0 }">
              {{ item.usedBy.length ? item.usedBy.map(n => `第${n}题`).join('、') : '未使用' }}
            </span>
          </header>
          <p class="mod-ra-wb-meaning">
            <span v-if="item.pos" class="mod-ra-pos">{{ item.pos }}</span>
            <span>{{ item.meaning || '暂无语境释义' }}</span>
          </p>
          <p v-if="item.form || item.usage" class="mod-ra-wb-meta">
            <span v-if="item.form">词形：{{ item.form }}</span>
            <span v-if="item.usage">{{ item.usage }}</span>
          </p>
        </article>
      </div>
    </details>

    <!-- 5. 段落大意与译文 -->
    <details v-if="paragraphAnalyses.length" class="mod-card mod-ra-details">
      <summary class="mod-ra-details-summary">
        <span class="mod-ra-details-title">段落大意与译文</span>
        <span class="mod-badge">共 {{ paragraphAnalyses.length }} 段</span>
      </summary>
      <div class="mod-ra-para-list">
        <div v-for="p in paragraphAnalyses" :key="p.paragraph_index" class="mod-ra-para-item">
          <div class="mod-ra-para-head">
            <strong>{{ p.label || `第 ${p.paragraph_index + 1} 段` }}</strong>
            <span v-if="p.summary_zh" class="mod-zh">{{ p.summary_zh }}</span>
          </div>
          <p v-if="p.translation_zh">{{ p.translation_zh }}</p>
        </div>
      </div>
    </details>
  </div>
</template>
