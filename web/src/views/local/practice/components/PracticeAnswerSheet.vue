<script setup lang="ts">
import type { Part } from '../../../../api/types'
import type { PracticeAttempt } from '../../../../api/practice-types'
import { PART_LABELS, formatDuration } from '../composables/usePracticePage'

const props = defineProps<{
  attempt: PracticeAttempt
  questionGroups: { part: Part; numbers: number[] }[]
  activePart: Part
}>()

defineEmits<{
  jump: [part: Part, number: number]
}>()

function btnClass(num: number) {
  const key = String(num)
  const classes: string[] = []
  if (props.attempt.status === 'submitted' && props.attempt.objective_result) {
    const item = props.attempt.objective_result.items[key]
    if (item?.status === 'correct') classes.push('correct')
    else if (item?.status === 'wrong' || item?.status === 'unanswered') classes.push('wrong')
    else if (item?.status === 'no_answer_key' && props.attempt.objective_answers[key]) classes.push('no-key')
  } else if (props.attempt.objective_answers[key]) {
    classes.push('answered')
  }
  if (props.attempt.flagged_questions.includes(key)) {
    classes.push('flagged')
  }
  return classes
}
</script>

<template>
  <aside class="practice-pane practice-sheet-pane" aria-label="答题卡与各板块耗时">
    <div class="practice-pane-head">
      <h2>答题卡</h2>
      <span style="font-size:12px;color:var(--muted)">已答 {{ Object.keys(attempt.objective_answers).length }} 题</span>
    </div>
    <div class="practice-pane-body" style="gap:14px">
      <div v-for="group in questionGroups" :key="group.part" style="display:flex;flex-direction:column;gap:6px">
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px">
          <strong :style="{ color: activePart === group.part ? 'var(--green)' : 'inherit' }">
            {{ PART_LABELS[group.part] }}
          </strong>
          <span style="color:var(--muted)">{{ formatDuration(attempt.part_durations[group.part] || 0) }}</span>
        </div>
        <div v-if="group.numbers.length" class="practice-sheet-grid">
          <button
            v-for="num in group.numbers"
            :key="num"
            type="button"
            class="practice-sheet-btn"
            :class="btnClass(num)"
            @click="$emit('jump', group.part, num)"
          >
            {{ num }}
          </button>
        </div>
        <div v-else style="font-size:12px;color:var(--muted)">
          {{
            group.part === 'writing'
              ? `已写 ${attempt.subjective_answers.writing?.word_count || 0} 词`
              : `已写 ${attempt.subjective_answers.translation?.word_count || 0} 词`
          }}
        </div>
      </div>
    </div>
  </aside>
</template>
