<script setup lang="ts">
import { computed } from 'vue'
import type { AnswerContent, AnswerMaterial, Evidence, QuestionAnswer } from '../../../../api/answer-types'
import Icon from '../../../../components/Icon.vue'

const props=defineProps<{ unit: AnswerMaterial; content: AnswerContent; answer: QuestionAnswer | null }>()
defineEmits<{ locate: [evidence: Evidence] }>()
const matchedParagraph=computed(()=>{
 const label=props.answer?.paragraph_label
 if(!label)return null
 const source=props.unit.paragraphs.find(paragraph=>paragraph.label===label)
 return source?props.content.paragraph_analysis?.find(paragraph=>paragraph.paragraph_index===source.index)||null:null
})
</script>

<template>
 <div v-if="answer" class="answer-matching">
  <header class="answer-matching-result">
   <span>参考答案</span>
   <strong v-if="answer.paragraph_label">{{answer.paragraph_label}} 段</strong>
   <strong v-else>待核对</strong>
  </header>

  <section class="answer-matching-section" aria-label="题目翻译">
   <h3>题目翻译</h3>
   <p class="answer-matching-translation">{{answer.statement_translation_zh||'本题译文尚未生成。'}}</p>
  </section>

  <section v-for="(item,i) in answer.evidence" :key="i" class="answer-matching-section" aria-label="原文定位与翻译">
   <header class="answer-matching-source-heading">
    <h3>原文定位<span>{{unit.paragraphs[item.paragraph_index]?.label?`${unit.paragraphs[item.paragraph_index]?.label} 段`:`第 ${item.paragraph_index+1} 段`}}</span></h3>
    <button class="text-button" @click="$emit('locate',item)">定位原文 <Icon name="arrow" /></button>
   </header>
   <div class="answer-matching-excerpt">
    <blockquote class="answer-matching-source" lang="en">{{item.quote}}</blockquote>
    <div class="answer-matching-excerpt-translation">
     <h4>原文翻译</h4>
     <p>{{item.translation_zh}}</p>
    </div>
   </div>
  </section>
  <p v-if="!answer.evidence?.length" class="answer-matching-missing">{{answer.paragraph_label?'本题的原文定位与翻译尚未生成。':'本题尚未确定匹配段落，暂无法提供原文定位。'}}</p>

  <section class="answer-matching-section" aria-label="匹配依据">
   <h3>匹配依据</h3>
   <p>{{answer.explanation_zh||'本题匹配依据尚未生成。'}}</p>
  </section>

  <section v-if="answer.paragraph_label" class="answer-matching-section" aria-label="匹配段落翻译">
   <h3 class="answer-matching-paragraph-heading">匹配段落翻译<span>{{answer.paragraph_label}} 段</span></h3>
   <p v-if="matchedParagraph?.translation_zh" class="answer-matching-translation">{{matchedParagraph.translation_zh}}</p>
   <p v-else class="answer-small-hint">该匹配段落的完整译文尚未生成，可生成本篇答案后查看。</p>
  </section>

  <details v-if="answer.paraphrase_matches?.length" :key="`paraphrases-${answer.number}`" class="answer-matching-details">
   <summary>同义替换<span>{{answer.paraphrase_matches.length}} 组</span></summary>
   <div v-for="(pair,i) in answer.paraphrase_matches" :key="i" class="answer-matching-paraphrase">
    <dl>
     <div><dt>题目表述</dt><dd lang="en">{{pair.statement_phrase}}</dd></div>
     <div><dt>原文表述</dt><dd lang="en">{{pair.paragraph_phrase}}</dd></div>
    </dl>
    <p>{{pair.meaning_zh}}</p>
   </div>
  </details>

  <details v-if="answer.distractors?.length" :key="`distractors-${answer.number}`" class="answer-matching-details">
   <summary>易混项辨析<span>{{answer.distractors.length}} 项</span></summary>
   <p v-for="(item,i) in answer.distractors" :key="i" class="answer-matching-distractor"><strong>{{item.paragraph_label}} 段</strong>{{item.reason_zh}}</p>
  </details>
 </div>
 <p v-else class="answer-unfilled">本题尚未生成解析。可使用上方“生成本题解析”或生成整篇答案。</p>
</template>
