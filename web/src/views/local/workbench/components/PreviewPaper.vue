<script setup lang="ts">
import type { Preview } from '../../../../api/types'
import { wordRows,questionRows,blankSegments } from '../composables/usePreviewLayout'
import '../styles/preview-paper.css'
defineProps<{preview:Preview}>()
</script>
<template>
  <article class="preview-paper"><h3>{{preview.title}}</h3>
    <template v-for="(block,index) in preview.layout_blocks" :key="index">
      <table v-if="block.kind==='part_header'" class="part-header-preview" :aria-label="`${block.prefix} ${block.title}`"><colgroup><col><col><col></colgroup><tbody><tr><td>{{block.prefix}}</td><td>{{block.title}}</td><td>{{block.time}}</td></tr></tbody></table>
      <table v-else-if="block.kind==='question'" class="question-preview-table" :data-question="block.number" :aria-label="`第 ${block.number} 题`"><colgroup><col class="question-number-column"><col></colgroup><tbody><tr v-for="(text,row) in questionRows(block)" :key="row"><td v-if="row===0" class="question-number" :rowspan="questionRows(block).length">{{block.number}}.</td><td class="question-content">{{text}}</td></tr></tbody></table>
      <table v-else-if="block.kind==='word_bank'" class="word-bank-preview" aria-label="三列选项词库"><colgroup><col><col><col></colgroup><tbody><tr v-for="(row,rowIndex) in wordRows(block.items)" :key="rowIndex"><td v-for="column in 3" :key="column"><template v-if="row[column-1]">{{row[column-1]!.label}}) {{row[column-1]!.content}}</template></td></tr></tbody></table>
      <table v-else-if="block.kind==='statements'" class="statements-preview" aria-label="段落匹配题目"><colgroup><col class="question-number-column"><col></colgroup><tbody><tr v-for="item in block.items" :key="item.number"><td class="question-number">{{item.number}}.</td><td>{{item.content}}</td></tr></tbody></table>
      <figure v-else-if="block.kind==='image'" class="writing-figure-preview"><img :src="block.src" :alt="block.alt" loading="lazy"></figure>
      <p v-else-if="block.kind==='notice'" class="availability-notice" :class="`notice-${block.tone}`">{{block.text}}</p>
      <p v-else :class="[`block-${block.kind}`,{'preview-body-paragraph':block.kind==='paragraph','preview-indent':block.indent,'preview-bold':block.bold}]"><template v-if="block.fill"><span v-for="(segment,segmentIndex) in blankSegments(block.text)" :key="segmentIndex" :class="{'preview-blank':segment.blank}">{{segment.text}}</span></template><template v-else>{{block.text}}</template></p>
    </template>
  </article>
</template>
