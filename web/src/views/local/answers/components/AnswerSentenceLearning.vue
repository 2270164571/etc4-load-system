<script setup lang="ts">
import type {AnswerContent,AnswerMaterial,SentenceAnalysis} from '../../../../api/answer-types'
import AnswerBilingual from './AnswerBilingual.vue'
import AnswerDetailCarousel from './AnswerDetailCarousel.vue'
import AnswerVocabulary from './AnswerVocabulary.vue'
import {useSentenceLearning} from '../composables/useSentenceLearning'
const props=defineProps<{unit:AnswerMaterial;content:AnswerContent;sentence:SentenceAnalysis|null}>()
const {allWords,sentenceNumber,originalChinese,words,labels}=useSentenceLearning(props)
</script>
<template>
 <div v-if="sentence" class="answer-sentence-learning">
  <AnswerBilingual :english="sentence.sentence_en" :chinese="unit.part==='translation'?originalChinese||sentence.translation_zh:sentence.translation_zh" :english-label="unit.part==='translation'?'参考译句':'范文原句'" :chinese-label="unit.part==='translation'&&originalChinese?'中文原句':'中文译文'" :chinese-first="unit.part==='translation'" />
  <AnswerDetailCarousel :enabled="true" :labels="labels" :item-label="`第 ${sentenceNumber} 句`" context-label="本句">
   <template #options><AnswerVocabulary :words="words" :all-words="allWords" @scope="allWords=$event" /></template>
   <section v-if="unit.part==='translation'&&sentence.translation_notes?.length" class="answer-study-section" aria-label="信息对应">
    <h4>信息对应</h4>
    <div v-for="(note,i) in sentence.translation_notes" :key="i" class="answer-study-note"><dl class="answer-study-correspondence"><div><dt>中文表达</dt><dd>{{note.source_expression_zh}}</dd></div><div><dt>英文对应</dt><dd lang="en">{{note.translation_en}}</dd></div></dl><p>{{note.explanation_zh}}</p></div>
   </section>
   <section v-if="unit.part==='writing'&&sentence.writing_function_zh" class="answer-study-section" aria-label="本句作用"><h4>本句作用</h4><p>{{sentence.writing_function_zh}}</p></section>
   <section v-if="sentence.main_clause_en||sentence.grammar_notes?.length" class="answer-study-section" :aria-label="unit.part==='translation'?'句式组织':'句式结构'">
    <h4>{{unit.part==='translation'?'句式组织':'句式结构'}}</h4>
    <div v-if="sentence.main_clause_en" class="answer-study-note"><h5>句子主干</h5><p class="answer-study-english" lang="en">{{sentence.main_clause_en}}</p></div>
    <div v-for="(note,i) in sentence.grammar_notes" :key="i" class="answer-study-note"><h5>{{note.point_zh}}</h5><p>{{note.explanation_zh}}</p></div>
   </section>
   <section v-if="sentence.expression_notes?.length" class="answer-study-section" :aria-label="unit.part==='translation'?'关键表达':'表达用法'">
    <h4>{{unit.part==='translation'?'关键表达':'表达用法'}}</h4>
    <div v-for="(note,i) in sentence.expression_notes" :key="i" class="answer-study-note"><p class="answer-study-english" lang="en">{{note.expression_en}}</p><p v-if="note.meaning_zh" class="answer-study-translation">{{note.meaning_zh}}</p><p v-if="note.usage_zh">{{note.usage_zh}}</p></div>
   </section>
   <details v-if="sentence.alternative_expressions?.length" class="answer-study-details"><summary>替代表达<span>{{sentence.alternative_expressions.length}} 项</span></summary><div v-for="(note,i) in sentence.alternative_expressions" :key="i" class="answer-study-note"><p v-if="note.source_expression_zh">{{note.source_expression_zh}}</p><p class="answer-study-english" lang="en">{{note.expression_en}}</p><p>{{note.note_zh}}</p></div></details>
   <details v-if="unit.part==='writing'&&sentence.translation_notes?.length" class="answer-study-details"><summary>译文说明<span>{{sentence.translation_notes.length}} 项</span></summary><div v-for="(note,i) in sentence.translation_notes" :key="i" class="answer-study-note"><p v-if="note.source_expression_zh">{{note.source_expression_zh}}</p><p v-if="note.translation_en" class="answer-study-english" lang="en">{{note.translation_en}}</p><p>{{note.explanation_zh}}</p></div></details>
   <p v-if="!sentence.main_clause_en&&!sentence.grammar_notes?.length&&!sentence.expression_notes?.length&&!sentence.translation_notes?.length&&!sentence.alternative_expressions?.length&&!sentence.writing_function_zh" class="answer-unfilled">本句的详细解析尚未生成。</p>
  </AnswerDetailCarousel>
 </div>
 <p v-else class="answer-unfilled">当前句子的解析尚未生成，请生成本篇答案后查看。</p>
</template>
