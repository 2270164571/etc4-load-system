<script setup lang="ts">
import type {AnswerContent,AnswerMaterial} from '../../../../api/answer-types'
defineProps<{unit:AnswerMaterial;content:AnswerContent}>()
</script>
<template>
 <div class="answer-writing-guide">
  <section class="answer-study-section" aria-label="题目要求"><h3>题目要求</h3><p v-if="content.task_analysis?.prompt_translation_zh" class="answer-study-translation">{{content.task_analysis.prompt_translation_zh}}</p><ul v-if="content.task_analysis?.required_points_zh?.length"><li v-for="point in content.task_analysis.required_points_zh" :key="point">{{point}}</li></ul><p v-if="(unit.word_limit||content.task_analysis?.word_limit)?.min||(unit.word_limit||content.task_analysis?.word_limit)?.max" class="answer-study-requirement">正文词数：{{(unit.word_limit||content.task_analysis?.word_limit)?.min??'不限'}}–{{(unit.word_limit||content.task_analysis?.word_limit)?.max??'不限'}}</p><p v-if="unit.word_limit?.required_title_en||content.task_analysis?.required_title_en">指定标题：<span lang="en">{{unit.word_limit?.required_title_en||content.task_analysis?.required_title_en}}</span></p><p v-if="unit.word_limit?.required_opening_en||content.task_analysis?.required_opening_en">指定开头：<span lang="en">{{unit.word_limit?.required_opening_en||content.task_analysis?.required_opening_en}}</span></p><p v-if="!content.task_analysis" class="answer-unfilled">审题说明尚未生成，请结合左侧原题查看要求。</p></section>
  <section class="answer-study-section" aria-label="中心观点"><h3>中心观点</h3><p>{{content.writing_plan?.central_view_zh||'中心观点尚未生成。'}}</p></section>
  <section class="answer-study-section" aria-label="段落安排"><h3>段落安排</h3><article v-for="(paragraph,i) in content.writing_plan?.paragraph_outline" :key="paragraph.paragraph_id" class="answer-outline-card"><h4>第 {{i+1}} 段 · {{paragraph.purpose_zh}}</h4><ul><li v-for="point in paragraph.key_points_zh" :key="point">{{point}}</li></ul></article><p v-if="!content.writing_plan?.paragraph_outline?.length" class="answer-unfilled">段落安排尚未生成。</p></section>
 </div>
</template>
