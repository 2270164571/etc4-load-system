<script setup lang="ts">
import { computed } from 'vue'

type AnyRecord = Record<string, any>

const props = withDefaults(defineProps<{
  part: string
  data: unknown
  compareData?: unknown
  examId?: string
  variant?: 'before' | 'after'
}>(), {
  compareData: undefined,
  examId: '',
  variant: 'after',
})

const doc = computed<AnyRecord | null>(() =>
  props.data && typeof props.data === 'object' && !Array.isArray(props.data)
    ? (props.data as AnyRecord)
    : null,
)

const otherDoc = computed<AnyRecord | null>(() =>
  props.compareData && typeof props.compareData === 'object' && !Array.isArray(props.compareData)
    ? (props.compareData as AnyRecord)
    : null,
)

function norm(val: unknown): string {
  if (val === null || val === undefined) return ''
  if (typeof val === 'string') return val.trim()
  return JSON.stringify(val)
}

function diffClass(curVal: unknown, otherVal: unknown): string {
  if (!otherDoc.value) return ''
  const c = norm(curVal)
  const o = norm(otherVal)
  if (!c && !o) return ''
  if (c && !o) return props.variant === 'before' ? 'diff-card-removed' : 'diff-card-added'
  if (!c && o) return ''
  return c === o ? '' : 'diff-card-modified'
}

function findListeningSection(secKey: string): AnyRecord | null {
  const sec = otherDoc.value?.[secKey]
  return sec && typeof sec === 'object' ? (sec as AnyRecord) : null
}

function findListeningItem(secKey: string, num: unknown): AnyRecord | null {
  const sec = findListeningSection(secKey)
  if (!sec) return null
  for (const grp of sec.questions || []) {
    for (const item of grp?.items || []) {
      if (String(item?.number) === String(num)) return item as AnyRecord
    }
  }
  return null
}

function findStatement(num: unknown): AnyRecord | null {
  for (const st of otherDoc.value?.statements || []) {
    if (String(st?.number) === String(num)) return st as AnyRecord
  }
  return null
}

function findPassage(pIdx: number): AnyRecord | null {
  const list = otherDoc.value?.passages
  if (!Array.isArray(list)) return null
  const p = list[pIdx]
  return p && typeof p === 'object' ? (p as AnyRecord) : null
}

function findPassageQuestion(pIdx: number, num: unknown): AnyRecord | null {
  const p = findPassage(pIdx)
  if (!p) return null
  for (const q of p.questions || []) {
    if (String(q?.number) === String(num)) return q as AnyRecord
  }
  return null
}

const listeningSections = computed(() => {
  if (!doc.value || props.part !== 'listening') return []
  const list: { key: string; section: AnyRecord }[] = []
  for (const key of ['section_a', 'section_b', 'section_c']) {
    const sec = doc.value[key]
    if (sec && typeof sec === 'object') {
      list.push({ key, section: sec as AnyRecord })
    }
  }
  return list
})
</script>

<template>
  <div class="mod-answer-view">
    <template v-if="doc">
      <!-- Writing -->
      <div v-if="part === 'writing'" class="mod-answer-cards">
        <div v-if="doc.availability_notice?.text" class="mod-card" :class="diffClass(doc.availability_notice?.text, otherDoc?.availability_notice?.text)">
          <h3>状态说明</h3>
          <p>{{ doc.availability_notice.text }}</p>
        </div>
        <div v-if="doc.directions" class="mod-card" :class="diffClass(doc.directions, otherDoc?.directions)">
          <h3>题目要求</h3>
          <p class="mod-en">{{ doc.directions }}</p>
        </div>
        <div v-if="doc.figures?.length && examId" class="mod-card" :class="diffClass(doc.figures, otherDoc?.figures)">
          <h3>作文图表</h3>
          <div v-for="(fig, idx) in doc.figures" :key="idx" style="margin-top:6px">
            <img
              :src="`/api/exams/${examId}/figures/${idx}`"
              :alt="fig?.description || '作文图表'"
              style="max-width:100%;border-radius:8px;border:1px solid var(--line)"
            />
          </div>
        </div>
      </div>

      <!-- Translation -->
      <div v-else-if="part === 'translation'" class="mod-answer-cards">
        <div v-if="doc.availability_notice?.text" class="mod-card" :class="diffClass(doc.availability_notice?.text, otherDoc?.availability_notice?.text)">
          <h3>状态说明</h3>
          <p>{{ doc.availability_notice.text }}</p>
        </div>
        <div v-if="doc.directions" class="mod-card" :class="diffClass(doc.directions, otherDoc?.directions)">
          <h3>题目要求</h3>
          <p class="mod-en">{{ doc.directions }}</p>
        </div>
        <div v-for="(para, idx) in doc.content || []" :key="idx" class="mod-card" :class="diffClass(para, otherDoc?.content?.[idx])">
          <h3>第 {{ Number(idx) + 1 }} 段</h3>
          <p>{{ para }}</p>
        </div>
      </div>

      <!-- Listening -->
      <div v-else-if="part === 'listening'" class="mod-answer-cards">
        <div v-if="doc.availability_notice?.text || doc.omitted_note" class="mod-card" :class="diffClass(doc.availability_notice?.text || doc.omitted_note, otherDoc?.availability_notice?.text || otherDoc?.omitted_note)">
          <h3>听力说明</h3>
          <p>{{ doc.availability_notice?.text || doc.omitted_note }}</p>
        </div>
        <template v-for="entry in listeningSections" :key="entry.key">
          <div
            v-if="entry.section.title || entry.section.directions"
            class="mod-card"
            :class="diffClass({ t: entry.section.title, d: entry.section.directions }, findListeningSection(entry.key) ? { t: findListeningSection(entry.key)?.title, d: findListeningSection(entry.key)?.directions } : null)"
          >
            <h3>{{ entry.section.title || entry.key.toUpperCase() }}</h3>
            <p v-if="entry.section.directions" class="mod-en">{{ entry.section.directions }}</p>
          </div>
          <template v-for="(grp, gIdx) in entry.section.questions || []" :key="`${entry.key}-g-${gIdx}`">
            <div v-if="grp.intro" class="mod-card" :class="diffClass(grp.intro, findListeningSection(entry.key)?.questions?.[gIdx]?.intro)">
              <h3>{{ grp.intro }}</h3>
            </div>
            <div
              v-for="item in grp.items || []"
              :key="item.number"
              class="mod-card"
              :class="diffClass(item, findListeningItem(entry.key, item.number))"
            >
              <div class="mod-q-head">
                <strong>第 {{ item.number }} 题</strong>
              </div>
              <p v-if="item.text" class="mod-en">{{ item.text }}</p>
              <div v-if="item.options?.length" class="exam-card-options">
                <div v-for="opt in item.options" :key="opt.label" class="exam-card-opt">
                  <span class="exam-card-opt-label">{{ opt.label }}.</span>
                  <span>{{ opt.content }}</span>
                </div>
              </div>
            </div>
          </template>
        </template>
      </div>

      <!-- Reading A (Word Bank) -->
      <div v-else-if="part === 'reading_a'" class="mod-answer-cards">
        <div v-if="doc.availability_notice?.text" class="mod-card" :class="diffClass(doc.availability_notice?.text, otherDoc?.availability_notice?.text)">
          <h3>状态说明</h3>
          <p>{{ doc.availability_notice.text }}</p>
        </div>
        <div v-if="doc.directions" class="mod-card" :class="diffClass(doc.directions, otherDoc?.directions)">
          <h3>题目要求</h3>
          <p class="mod-en">{{ doc.directions }}</p>
        </div>
        <div v-for="(para, idx) in doc.paragraphs || []" :key="idx" class="mod-card" :class="diffClass(para, otherDoc?.paragraphs?.[idx])">
          <h3>第 {{ Number(idx) + 1 }} 段</h3>
          <p class="mod-en">{{ para }}</p>
        </div>
        <div v-if="doc.word_bank?.length" class="mod-card" :class="diffClass(doc.word_bank, otherDoc?.word_bank)">
          <h3>备选词库（{{ doc.word_bank.length }} 词）</h3>
          <div class="exam-card-word-bank">
            <span v-for="w in doc.word_bank" :key="w.label" class="exam-card-word-item">
              <strong>{{ w.label }}.</strong> {{ w.content }}
            </span>
          </div>
        </div>
      </div>

      <!-- Reading B (Paragraph Matching) -->
      <div v-else-if="part === 'reading_b'" class="mod-answer-cards">
        <div v-if="doc.availability_notice?.text" class="mod-card" :class="diffClass(doc.availability_notice?.text, otherDoc?.availability_notice?.text)">
          <h3>状态说明</h3>
          <p>{{ doc.availability_notice.text }}</p>
        </div>
        <div
          v-if="doc.passage_title || doc.directions"
          class="mod-card"
          :class="diffClass({ t: doc.passage_title, d: doc.directions }, otherDoc ? { t: otherDoc.passage_title, d: otherDoc.directions } : null)"
        >
          <h3>{{ doc.passage_title || '题目要求' }}</h3>
          <p v-if="doc.directions" class="mod-en">{{ doc.directions }}</p>
        </div>
        <div v-for="(para, idx) in doc.paragraphs || []" :key="`p-${idx}`" class="mod-card" :class="diffClass(para, otherDoc?.paragraphs?.[idx])">
          <div class="mod-q-head">
            <strong>段落 {{ typeof para === 'object' && para?.label ? para.label : Number(idx) + 1 }}</strong>
          </div>
          <p class="mod-en">{{ typeof para === 'object' && para ? para.content : para }}</p>
        </div>
        <div v-for="st in doc.statements || []" :key="`s-${st.number}`" class="mod-card" :class="diffClass(st, findStatement(st.number))">
          <div class="mod-q-head">
            <strong>第 {{ st.number }} 题</strong>
          </div>
          <p class="mod-en">{{ st.content }}</p>
        </div>
      </div>

      <!-- Reading C (Careful Reading) -->
      <div v-else-if="part === 'reading_c'" class="mod-answer-cards">
        <div v-if="doc.availability_notice?.text" class="mod-card" :class="diffClass(doc.availability_notice?.text, otherDoc?.availability_notice?.text)">
          <h3>状态说明</h3>
          <p>{{ doc.availability_notice.text }}</p>
        </div>
        <div v-if="doc.directions" class="mod-card" :class="diffClass(doc.directions, otherDoc?.directions)">
          <h3>题目要求</h3>
          <p class="mod-en">{{ doc.directions }}</p>
        </div>
        <template v-for="(passage, pIdx) in doc.passages || []" :key="`pass-${pIdx}`">
          <div
            v-if="passage.label || passage.title || passage.intro"
            class="mod-card"
            :class="diffClass({ l: passage.label, t: passage.title, i: passage.intro }, findPassage(Number(pIdx)) ? { l: findPassage(Number(pIdx))?.label, t: findPassage(Number(pIdx))?.title, i: findPassage(Number(pIdx))?.intro } : null)"
          >
            <h3>
              {{ passage.label || `Passage ${Number(pIdx) + 1}` }}
              <span v-if="passage.title" class="mod-badge">{{ passage.title }}</span>
            </h3>
            <p v-if="passage.intro" class="mod-en">{{ passage.intro }}</p>
          </div>
          <div
            v-for="(para, idx) in passage.paragraphs || []"
            :key="`pp-${pIdx}-${idx}`"
            class="mod-card"
            :class="diffClass(para, findPassage(Number(pIdx))?.paragraphs?.[idx])"
          >
            <h3>{{ passage.label ? `${passage.label} · ` : '' }}第 {{ Number(idx) + 1 }} 段</h3>
            <p class="mod-en">{{ para }}</p>
          </div>
          <div
            v-for="q in passage.questions || []"
            :key="`pq-${pIdx}-${q.number}`"
            class="mod-card"
            :class="diffClass(q, findPassageQuestion(Number(pIdx), q.number))"
          >
            <div class="mod-q-head">
              <strong>第 {{ q.number }} 题</strong>
            </div>
            <p v-if="q.text" class="mod-en">{{ q.text }}</p>
            <div v-if="q.options?.length" class="exam-card-options">
              <div v-for="opt in q.options" :key="opt.label" class="exam-card-opt">
                <span class="exam-card-opt-label">{{ opt.label }}.</span>
                <span>{{ opt.content }}</span>
              </div>
            </div>
          </div>
        </template>
      </div>

      <!-- Fallback -->
      <div v-else class="mod-answer-cards">
        <div class="mod-card">
          <pre style="margin:0;white-space:pre-wrap;font-size:12px">{{ JSON.stringify(doc, null, 2) }}</pre>
        </div>
      </div>
    </template>
    <p v-else class="muted small">
      {{ variant === 'before' ? '官方基准中暂无该板块内容。' : '该板块暂无可展示的结构化内容。' }}
    </p>
  </div>
</template>

<style scoped>
.exam-card-options {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 6px 10px;
  border-radius: 6px;
  background: #f5f8f0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--ink);
}
.exam-card-opt {
  display: flex;
  gap: 6px;
  align-items: baseline;
}
.exam-card-opt-label {
  font-weight: 700;
  color: var(--green);
  flex-shrink: 0;
}
.exam-card-word-bank {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px 10px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--ink);
}
.exam-card-word-item {
  word-break: break-word;
}
.mod-answer-view :deep(.mod-card h3) {
  font-size: 15px;
}
.mod-answer-view :deep(.mod-card p) {
  font-size: 14px;
  line-height: 1.75;
}
.mod-card.diff-card-added {
  background: #eff6ff;
  border-color: #93c5fd;
}
.mod-card.diff-card-removed {
  background: #fef2f2;
  border-color: #fca5a5;
}
.mod-card.diff-card-modified {
  background: #fefce8;
  border-color: #fcd34d;
}
</style>
