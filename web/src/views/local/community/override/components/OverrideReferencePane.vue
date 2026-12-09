<script setup lang="ts">
import { computed } from 'vue'
import type { AnswerContent, AnswerMaterial, WordNote } from '../../../../../api/answer-types'
import type { JsonValue } from '../types'
import { object, array, string } from '../composables/markdown-model'

const props = defineProps<{
  mode: 'answer_material' | 'listening'
  unit?: AnswerMaterial | null
  answerContent?: AnswerContent | null
  listeningData?: JsonValue | null
}>()

const effectiveContent = computed<AnswerContent | null>(() => {
  const c = props.answerContent as (AnswerContent & { passages?: AnswerContent[] }) | null | undefined
  if (!c) return null
  if (c.passages?.length && !c.answers?.length) return c.passages[0]
  return c
})

const isReadingA = computed(() => props.unit?.part === 'reading_a')
const isReadingB = computed(() => props.unit?.part === 'reading_b')
const isReadingC = computed(() => props.unit?.part === 'reading_c')
const isTranslation = computed(() => props.unit?.part === 'translation')
const isWriting = computed(() => props.unit?.part === 'writing')
const usesBilingualPassage = computed(
  () => isReadingA.value || isReadingB.value || isReadingC.value || isTranslation.value || isWriting.value,
)

const passageHeaders = computed(() => {
  if (isTranslation.value) return { left: '中文原文', right: '参考译文' }
  if (isWriting.value) return { left: '英文题目', right: '中文译文' }
  return { left: '英文原文', right: '中文译文' }
})

const bilingualParagraphs = computed(() => {
  if (!props.unit) return []
  const content = effectiveContent.value

  if (isTranslation.value) {
    const refs = content?.reference_translation || []
    return props.unit.paragraphs.map((p, idx) => {
      const match =
        refs.find(r => r.paragraph_index === p.index) ||
        refs.find(r => r.paragraph_index === idx) ||
        refs[idx]
      return {
        index: p.index,
        label: p.label,
        leftText: p.text,
        rightText: match?.text_en?.trim() || '',
        emptyRight: '暂无参考译文',
      }
    })
  }

  if (isWriting.value) {
    const promptZh = content?.task_analysis?.prompt_translation_zh?.trim() || ''
    const leftCombined = props.unit.paragraphs.map(p => (p.label ? `[${p.label}] ${p.text}` : p.text)).join('\n\n')
    if (!leftCombined && !promptZh) return []
    return [
      {
        index: 0,
        label: '',
        leftText: leftCombined,
        rightText: promptZh,
        emptyRight: '暂无中文译文',
      },
    ]
  }

  const analyses = content?.paragraph_analysis || []
  return props.unit.paragraphs.map((p, idx) => {
    const match =
      analyses.find(a => a.paragraph_index === p.index) ||
      (p.label ? analyses.find(a => a.label === p.label) : undefined) ||
      analyses.find(a => a.paragraph_index === idx)
    return {
      index: p.index,
      label: p.label,
      leftText: p.text,
      rightText: match?.translation_zh?.trim() || '',
      emptyRight: '暂无中文译文',
    }
  })
})

const readingBQuestions = computed(() => {
  if (!props.unit) return []
  const answers = effectiveContent.value?.answers || []
  return props.unit.questions.map(q => {
    const match = answers.find(a => a.number === q.number)
    return {
      id: q.id,
      number: q.number,
      text: q.text,
      translationZh: match?.statement_translation_zh?.trim() || '',
    }
  })
})

const readingCQuestions = computed(() => {
  if (!props.unit) return []
  const answers = effectiveContent.value?.answers || []
  return props.unit.questions.map(q => {
    const match = answers.find(a => a.number === q.number)
    const optMap = new Map<string, string>()
    for (const oa of match?.options_analysis || []) {
      if (oa.label) optMap.set(oa.label.trim().toUpperCase(), oa.translation_zh?.trim() || '')
    }
    return {
      id: q.id,
      number: q.number,
      text: q.text,
      translationZh: match?.question_translation_zh?.trim() || '',
      options: q.options.map(o => ({
        label: o.label,
        content: o.content,
        translationZh: optMap.get(o.label.trim().toUpperCase()) || '',
      })),
    }
  })
})

function formatWordMeaning(note?: WordNote): string {
  return note?.meaning_in_context_zh?.trim() || ''
}

const readingAWordBank = computed(() => {
  if (!props.unit) return []
  const notes = effectiveContent.value?.word_bank_analysis || []
  const noteByLabel = new Map<string, WordNote>()
  for (const note of notes) {
    if (note.label) noteByLabel.set(note.label.trim().toUpperCase(), note)
  }

  const bank = props.unit.source.word_bank || []
  if (bank.length) {
    return bank.map(opt => {
      const note = noteByLabel.get(opt.label.trim().toUpperCase())
      return {
        label: opt.label,
        word: opt.content || note?.word || note?.term_en || '',
        meaningZh: formatWordMeaning(note),
      }
    })
  }

  return notes.map((note, idx) => ({
    label: note.label || String.fromCharCode(65 + idx),
    word: note.word || note.term_en || '',
    meaningZh: formatWordMeaning(note),
  }))
})

const listeningSections = computed(() => {
  const data = object(props.listeningData ?? null)
  const out: { title: string; directions: string; groups: { intro: string; items: { number: string; text: string; options: { label: string; content: string }[] }[] }[] }[] = []
  for (const suffix of ['a', 'b', 'c']) {
    if (!data[`section_${suffix}`]) continue
    const sec = object(data[`section_${suffix}`])
    const groups = array(sec.questions).map(g => {
      const gr = object(g)
      const items = array(gr.items).map(it => {
        const row = object(it)
        const opts = array(row.options).map(o => {
          const orow = object(o)
          return { label: string(orow.label), content: string(orow.content) }
        })
        return { number: string(row.number), text: string(row.text), options: opts }
      })
      return { intro: string(gr.intro), items }
    })
    out.push({ title: `Section ${suffix.toUpperCase()}`, directions: string(sec.directions), groups })
  }
  return out
})

const listeningDirections = computed(() => string(object(props.listeningData ?? null).directions))
const listeningOmitted = computed(() => string(object(props.listeningData ?? null).omitted_note))
</script>

<template>
  <div class="mod-ref-pane">
    <template v-if="mode === 'answer_material'">
      <template v-if="unit">
        <div class="mod-ref-header">
          <h3>{{ unit.title }} · 题目原文对照</h3>
        </div>
        <p v-if="unit.source.directions" class="mod-zh">{{ unit.source.directions }}</p>
        <h4 v-if="unit.source.passage_title || unit.source.title" class="mod-essay-title">
          {{ unit.source.passage_title || unit.source.title }}
        </h4>

        <!-- 阅读 / 翻译 / 作文：上方段落与题目采用左右结构中英文对照 -->
        <template v-if="usesBilingualPassage">
          <div v-if="bilingualParagraphs.length" class="mod-card mod-ra-passage-card">
            <div class="mod-ra-bilingual-head">
              <span>{{ passageHeaders.left }}</span>
              <span>{{ passageHeaders.right }}</span>
            </div>
            <div v-for="p in bilingualParagraphs" :key="p.index" class="mod-ra-bilingual-row">
              <p class="mod-ra-col-en" :class="isTranslation ? 'mod-zh mod-bilingual-zh-src' : 'mod-en'">
                <strong v-if="p.label">[{{ p.label }}] </strong>{{ p.leftText }}
              </p>
              <p class="mod-ra-col-zh" :class="[isTranslation ? 'mod-en' : 'mod-zh', { 'is-empty': !p.rightText }]">
                {{ p.rightText || p.emptyRight }}
              </p>
            </div>
          </div>

          <!-- 选词填空词库选项：三列上下结构中英文对照 -->
          <div v-if="isReadingA && readingAWordBank.length" class="mod-ra-bank-section">
            <div class="mod-ra-bank-title">词库选项（中英文对照）</div>
            <div class="mod-ra-bank-grid">
              <div v-for="item in readingAWordBank" :key="item.label" class="mod-ra-bank-item">
                <div class="mod-ra-bank-en">
                  <strong>{{ item.label }})</strong> {{ item.word }}
                </div>
                <div class="mod-ra-bank-zh" :class="{ 'is-empty': !item.meaningZh }">
                  {{ item.meaningZh || '无释义' }}
                </div>
              </div>
            </div>
          </div>

          <!-- 段落匹配具体题目：上下结构中英文对照 -->
          <div v-if="isReadingB && readingBQuestions.length" class="mod-rb-questions">
            <div v-for="q in readingBQuestions" :key="q.id" class="mod-ref-q mod-rb-q-card">
              <strong class="mod-en">{{ q.number }}. {{ q.text }}</strong>
              <p class="mod-zh mod-rb-q-zh" :class="{ 'is-empty': !q.translationZh }">
                {{ q.translationZh || '暂无中文译文' }}
              </p>
            </div>
          </div>

          <!-- 仔细阅读具体题目与选项：均采用上下结构中英文对照 -->
          <div v-if="isReadingC && readingCQuestions.length" class="mod-rb-questions">
            <div v-for="q in readingCQuestions" :key="q.id" class="mod-ref-q mod-rb-q-card">
              <strong class="mod-en">{{ q.number }}. {{ q.text }}</strong>
              <p class="mod-zh mod-rb-q-zh" :class="{ 'is-empty': !q.translationZh }">
                {{ q.translationZh || '暂无中文译文' }}
              </p>
              <div v-if="q.options.length" class="mod-rc-opts-grid">
                <div v-for="o in q.options" :key="o.label" class="mod-rc-opt-card">
                  <div class="mod-en mod-rc-opt-en">
                    <strong>{{ o.label }})</strong> {{ o.content }}
                  </div>
                  <div class="mod-zh mod-rc-opt-zh" :class="{ 'is-empty': !o.translationZh }">
                    {{ o.translationZh || '暂无中文译文' }}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </template>

        <!-- 其他未归类题型保持原有布局 -->
        <template v-else>
          <div v-if="unit.source.word_bank?.length" class="mod-ref-wordbank">
            <span v-for="w in unit.source.word_bank" :key="w.label"><strong>{{ w.label }})</strong> {{ w.content }}</span>
          </div>
          <div v-if="unit.paragraphs.length" class="mod-card">
            <p v-for="p in unit.paragraphs" :key="p.index" class="mod-en">
              <strong v-if="p.label">[{{ p.label }}] </strong>{{ p.text }}
            </p>
          </div>
          <div v-for="q in unit.questions" :key="q.id" class="mod-ref-q">
            <strong>{{ q.number }}. {{ q.text }}</strong>
            <div v-if="q.options.length" class="mod-ref-opts">
              <span v-for="o in q.options" :key="o.label"><strong>{{ o.label }})</strong> {{ o.content }}</span>
            </div>
          </div>
        </template>
      </template>
      <div v-else class="override-empty">
        <h2>暂无题目原文</h2>
        <p>请先在左侧选择一个答案单元。</p>
      </div>
    </template>

    <template v-else>
      <div class="mod-ref-header">
        <h3>听力试题对照</h3>
      </div>
      <p v-if="listeningOmitted" class="cfp-pdf-note">{{ listeningOmitted }}</p>
      <p v-if="listeningDirections" class="mod-zh">{{ listeningDirections }}</p>
      <template v-if="listeningSections.length">
        <div v-for="sec in listeningSections" :key="sec.title" class="mod-card">
          <h3>{{ sec.title }}</h3>
          <p v-if="sec.directions" class="mod-zh">{{ sec.directions }}</p>
          <template v-for="(grp, gIdx) in sec.groups" :key="gIdx">
            <p v-if="grp.intro" class="mod-zh" style="font-weight:600;color:var(--ink)">{{ grp.intro }}</p>
            <div v-for="q in grp.items" :key="q.number" class="mod-ref-q">
              <strong>{{ q.number }}. {{ q.text }}</strong>
              <div v-if="q.options.length" class="mod-ref-opts">
                <span v-for="o in q.options" :key="o.label"><strong>{{ o.label }})</strong> {{ o.content }}</span>
              </div>
            </div>
          </template>
        </div>
      </template>
      <div v-else class="override-empty">
        <h2>暂无结构化听力题目</h2>
        <p>当前试卷听力板块为空或原卷省略，可切换右侧「原始 PDF」核对原卷。</p>
      </div>
    </template>
  </div>
</template>
