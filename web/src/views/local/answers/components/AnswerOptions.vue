<script setup lang="ts">
import type { QuestionAnswer } from '../../../../api/answer-types'
import { errorLabel } from '../composables/answerLabels'

defineProps<{answer:QuestionAnswer|null}>()
</script>

<template>
 <div v-if="answer?.options_analysis?.length" class="answer-options-stack">
  <article v-for="option in answer.options_analysis" :key="option.label" class="answer-option-card" :class="{correct:option.label===answer?.option_label}">
   <header>
    <b class="answer-option-letter">{{option.label}}</b>
    <span class="answer-option-status" :class="{correct:option.label===answer?.option_label}">
     {{option.label===answer?.option_label?'正确选项':option.error_type?errorLabel(option.error_type):'干扰项'}}
    </span>
   </header>
   <p v-if="option.translation_zh" class="answer-option-meaning">{{option.translation_zh}}</p>
   <p v-if="option.reason_zh" class="answer-option-reason">{{option.reason_zh}}</p>
   <div v-if="option.key_phrases?.length" class="answer-option-phrases">
    <span v-for="phrase in option.key_phrases" :key="phrase.text"><b>{{phrase.text}}</b> · {{phrase.meaning_zh}}</span>
   </div>
  </article>
 </div>
 <p v-else class="answer-unfilled">本题的全部选项释义尚未生成。</p>
</template>
