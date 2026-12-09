<script setup lang="ts">
import type { AnswerMaterial,AnswerContent,QuestionAnswer,SentenceAnalysis,Evidence,WordNote } from '../../../../api/answer-types'
import {posLabel,questionTypeLabel} from '../composables/answerLabels'
import AnswerMatching from './AnswerMatching.vue'
import AnswerOptions from './AnswerOptions.vue'
import AnswerReference from './AnswerReference.vue'
import AnswerSentenceLearning from './AnswerSentenceLearning.vue'
import AnswerWritingGuide from './AnswerWritingGuide.vue'
const props=defineProps<{mode:string;unit:AnswerMaterial;content:AnswerContent;answer:QuestionAnswer|null;sentence:SentenceAnalysis|null;active?:boolean}>()
defineEmits<{locate:[evidence:Evidence];study:[id:string]}>()
function uses(word:WordNote){const numbers=props.content.answers?.filter(a=>a.option_label===word.label).map(a=>a.number)||[];return numbers.length?numbers.map(n=>`${n}题`).join('、'):props.content.answers?.some(a=>a.option_label===null)?'待核对':'未使用'}
</script>
<template>
 <div class="answer-content">
  <template v-if="unit.part==='writing'">
   <section class="answer-study-block" aria-label="审题与思路">
    <AnswerWritingGuide :unit="unit" :content="content" />
   </section>
   <section class="answer-study-block" aria-label="参考范文">
    <AnswerReference :unit="unit" :content="content" @study="$emit('study',$event)" />
   </section>
   <section id="answer-sentence-learning" class="answer-study-block answer-sentence-section" aria-label="逐句学习">
    <h3 class="answer-section-heading">逐句学习</h3>
    <slot name="sentence-nav" />
    <AnswerSentenceLearning :key="`${unit.id}-${sentence?.sentence_id}`" :unit="unit" :content="content" :sentence="sentence" />
   </section>
  </template>

  <template v-else-if="unit.part==='translation'">
   <section class="answer-study-block" aria-label="参考译文">
    <AnswerReference :unit="unit" :content="content" @study="$emit('study',$event)" />
   </section>
   <section id="answer-sentence-learning" class="answer-study-block answer-sentence-section" aria-label="逐句学习">
    <h3 class="answer-section-heading">逐句学习</h3>
    <slot name="sentence-nav" />
    <AnswerSentenceLearning :key="`${unit.id}-${sentence?.sentence_id}`" :unit="unit" :content="content" :sentence="sentence" />
   </section>
  </template>

  <AnswerMatching v-else-if="unit.part==='reading_b'" :unit="unit" :content="content" :answer="answer" @locate="$emit('locate',$event)" />

  <template v-else>
   <template v-if="answer">
    <div class="answer-result-card">
     <div class="answer-result-heading">
      <span class="answer-result-label">{{answer.option_label||answer.paragraph_label||'?'}}</span>
      <div class="answer-result-meta">
       <div class="answer-result-topline">
        <span class="answer-small-hint">{{answer.option_label||answer.paragraph_label?'参考答案':'待核对'}}</span>
        <span v-if="answer.question_type" class="answer-type-tag">{{questionTypeLabel(answer.question_type)}}</span>
       </div>
       <h3>{{answer.word||answer.meaning_in_context_zh||'原文定位与选择依据'}}</h3>
       <span v-if="answer.word&&answer.meaning_in_context_zh" class="answer-context-meaning">语境词义：{{answer.meaning_in_context_zh}}</span>
      </div>
     </div>
     <p v-if="answer.question_translation_zh||answer.statement_translation_zh" class="answer-stem-meaning">{{answer.question_translation_zh||answer.statement_translation_zh}}</p>
    </div>

    <div class="answer-subcards">
     <section v-if="answer.grammar&&(answer.grammar.required_part_of_speech||answer.grammar.required_form||answer.grammar.reason_zh)" class="answer-subcard answer-subcard-grammar">
      <h4>语法线索<span><template v-if="answer.grammar.required_part_of_speech">{{posLabel(answer.grammar.required_part_of_speech)}}</template><template v-if="answer.grammar.required_part_of_speech&&answer.grammar.required_form"> · </template><template v-if="answer.grammar.required_form">{{posLabel(answer.grammar.required_form)}}</template></span></h4>
      <p v-if="answer.grammar.reason_zh">{{answer.grammar.reason_zh}}</p>
     </section>

     <section v-if="answer.context_reason_zh||answer.explanation_zh" class="answer-subcard">
      <h4>{{unit.part==='reading_a'?'语境依据':'答案解析'}}</h4>
      <p>{{answer.context_reason_zh||answer.explanation_zh}}</p>
     </section>

     <div v-for="(item,i) in answer.evidence" :key="i" class="answer-evidence">
      <div><span>原文证据 · {{unit.paragraphs[item.paragraph_index]?.label||`第 ${item.paragraph_index+1} 段`}}</span><button class="text-button" @click="$emit('locate',item)">定位原文 ↗</button></div>
      <blockquote lang="en">{{item.quote}}</blockquote>
      <p v-if="item.translation_zh">{{item.translation_zh}}</p>
     </div>

     <div v-for="(pair,i) in answer.paraphrase_matches" :key="i" class="answer-paraphrase">
      <div><span lang="en">{{pair.statement_phrase}}</span><span>↔</span><span lang="en">{{pair.paragraph_phrase}}</span></div>
      <p>{{pair.meaning_zh}}</p>
     </div>

     <section v-if="answer.distractors?.length" class="answer-subcard answer-subcard-distractors">
      <h4>易混项辨析</h4>
      <ul class="answer-distractor-list">
       <li v-for="(item,i) in answer.distractors" :key="i">
        <b v-if="item.option_label||item.paragraph_label||item.word">{{[item.option_label||item.paragraph_label,item.word].filter(Boolean).join(' ')}}</b>
        <span>{{item.reason_zh}}</span>
       </li>
      </ul>
     </section>
    </div>
   </template>
   <p v-else class="answer-unfilled">本题尚未生成解析。可使用上方“生成本题解析”或生成整篇答案。</p>

   <details v-if="unit.part==='reading_c'&&answer?.options_analysis?.length" class="answer-extra-details" open>
    <summary>全部选项释义<span>{{answer.options_analysis.length}} 项</span></summary>
    <AnswerOptions :answer="answer" />
   </details>

   <details v-if="unit.part==='reading_a'&&content.word_bank_analysis?.length" class="answer-extra-details">
    <summary>全部词库释义（A–O）<span>{{content.word_bank_analysis.length}} 词</span></summary>
    <div class="answer-wordbank-cards">
     <article v-for="word in content.word_bank_analysis" :key="word.label" class="answer-word-card" :class="{'is-used':uses(word)!=='未使用'&&uses(word)!=='待核对'}">
      <header>
       <b class="answer-option-letter">{{word.label}}</b>
       <h3>{{word.word}}</h3>
       <span class="answer-word-usage" :class="{'is-used':uses(word)!=='未使用'&&uses(word)!=='待核对'}">{{uses(word)}}</span>
      </header>
      <div class="answer-word-card-body">
       <p><span v-if="word.part_of_speech" class="answer-pos">{{posLabel(word.part_of_speech)}}</span><span>{{word.meaning_in_context_zh?.trim()||'无释义'}}</span></p>
       <small v-if="word.form">词形：{{posLabel(word.form)}}</small>
      </div>
     </article>
    </div>
   </details>
  </template>
 </div>
</template>
