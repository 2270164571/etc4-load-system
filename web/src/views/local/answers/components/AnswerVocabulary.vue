<script setup lang="ts">
import type {WordNote} from '../../../../api/answer-types'
import {posLabel} from '../composables/answerLabels'
defineProps<{words:WordNote[];allWords:boolean}>()
defineEmits<{scope:[all:boolean]}>()
</script>
<template>
 <div class="answer-vocabulary-scope" role="group" aria-label="词汇范围"><button :aria-pressed="!allWords" aria-label="仅看本句词汇" @click="$emit('scope',false)">本句词汇</button><button :aria-pressed="allWords" aria-label="查看全文词汇" @click="$emit('scope',true)">全文词汇</button></div>
 <article v-for="(word,i) in words" :key="word.id||i" class="answer-word-card answer-study-word">
  <header><h4 lang="en">{{word.term_en||word.word}}</h4><span>{{posLabel(word.part_of_speech||'')}}</span></header>
  <p class="answer-study-translation">{{word.meanings_zh?.join('；')}}</p>
  <dl class="answer-study-word-notes"><template v-if="word.meaning_in_context_zh"><dt>语境含义</dt><dd>{{word.meaning_in_context_zh}}</dd></template><template v-if="word.usage_zh"><dt>用法</dt><dd>{{word.usage_zh}}</dd></template></dl>
  <p v-for="(collocation,index) in word.collocations" :key="index" class="answer-study-collocation"><span lang="en">{{collocation.expression_en}}</span><span>{{collocation.meaning_zh}}</span></p>
 </article>
 <p v-if="!words.length" class="answer-unfilled">{{allWords?'当前材料尚无词汇条目。':'本句尚未关联词汇，可切换到全文词汇查看。'}}</p>
</template>
