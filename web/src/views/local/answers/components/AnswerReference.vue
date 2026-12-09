<script setup lang="ts">
import type {AnswerContent,AnswerMaterial} from '../../../../api/answer-types'
import AnswerBilingual from './AnswerBilingual.vue'
import { useAnswerReference } from '../composables/useAnswerReference'
const props=defineProps<{unit:AnswerMaterial;content:AnswerContent}>()
defineEmits<{study:[id:string]}>()
const {paragraphs}=useAnswerReference(props)
</script>
<template>
 <div class="answer-reference-study">
  <header class="answer-reference-heading"><h3>{{unit.part==='writing'?content.sample_essay?.title_en||'参考范文':'参考译文'}}</h3><span v-if="content.sample_essay">{{content.sample_essay.word_count}} 词</span></header>
  <p v-if="content.sentence_analysis?.length" class="answer-study-hint">点击英文句子，查看对应的逐句解析。</p>
  <section v-for="paragraph in paragraphs" :key="paragraph.id" class="answer-reference-paragraph" :aria-label="`第 ${paragraph.number} 段参考内容`">
   <h4 class="answer-study-paragraph-label">第 {{paragraph.number}} 段</h4>
   <AnswerBilingual :chinese="paragraph.chinese" :english-label="unit.part==='writing'?'范文原文':'参考译文'" :chinese-label="unit.part==='writing'?'中文译文':'中文原文'">
    <template #english><p class="answer-reference-english"><template v-for="(segment,i) in paragraph.segments" :key="i"><button v-if="segment.id" class="answer-reference-sentence" :aria-label="`学习第 ${segment.number} 句`" :title="`学习第 ${segment.number} 句`" @click="$emit('study',segment.id)">{{segment.text}}</button><span v-else>{{segment.text}}</span></template></p></template>
   </AnswerBilingual>
  </section>
  <p v-if="!paragraphs.length" class="answer-unfilled">{{unit.part==='writing'?'参考范文尚未生成。':'参考译文尚未生成。'}}</p>
 </div>
</template>
