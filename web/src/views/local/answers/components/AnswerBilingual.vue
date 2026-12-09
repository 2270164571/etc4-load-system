<script setup lang="ts">
defineProps<{english?:string;chinese:string;englishLabel:string;chineseLabel:string;chineseFirst?:boolean}>()
</script>
<template>
 <div class="answer-bilingual">
  <div v-if="chineseFirst" class="answer-bilingual-part"><h4>{{chineseLabel}}</h4><p class="answer-bilingual-chinese">{{chinese||'中文内容尚未提供。'}}</p></div>
  <div class="answer-bilingual-part"><h4>{{englishLabel}}</h4><div class="answer-bilingual-english" lang="en"><slot name="english">{{english}}</slot></div></div>
  <div v-if="!chineseFirst" class="answer-bilingual-part"><h4>{{chineseLabel}}</h4><p class="answer-bilingual-chinese">{{chinese||'中文内容尚未提供。'}}</p></div>
 </div>
</template>
