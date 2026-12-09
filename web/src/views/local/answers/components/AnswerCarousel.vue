<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import type { AnswerMaterial,AnswerContent,QuestionAnswer,SentenceAnalysis,Evidence } from '../../../../api/answer-types'
import Icon from '../../../../components/Icon.vue'
import AnswerContentPanel from './AnswerContent.vue'
const props=defineProps<{unit:AnswerMaterial;content:AnswerContent|null|undefined;answer:QuestionAnswer|null;sentence:SentenceAnalysis|null;canGenerate:boolean;stale:boolean;staleNotice?:boolean;focused:boolean}>()
const emit=defineEmits<{generate:[];edit:[];dismissStale:[];locate:[evidence:Evidence];focus:[];study:[id:string]}>()
const scroll=ref<HTMLElement|null>(null)
const isStudyUnit=computed(()=>props.unit.part==='writing'||props.unit.part==='translation')
const panelTitle=computed(()=>{
 if(props.unit.part==='writing')return '写作参考与精讲'
 if(props.unit.part==='translation')return '翻译参考与精讲'
 return '答案与解析'
})
async function study(id:string){
 emit('study',id)
 await nextTick()
 const target=scroll.value?.querySelector<HTMLElement>('#answer-sentence-learning')
 target?.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})
}
</script>
<template>
 <section class="answer-carousel-panel" aria-label="答案与解析">
  <header class="answer-carousel-toolbar">
   <h2 class="answer-view-title">{{panelTitle}}</h2>
   <div class="answer-carousel-controls">
    <button class="text-button answer-focus-button" :aria-pressed="focused" @click="emit('focus')"><Icon name="eye" />{{focused?'返回解析':'切换视图'}}</button>
   </div>
  </header>
  <Transition name="panel-fade">
   <div v-if="staleNotice && content" class="answer-stale-banner" role="status">
    <div class="answer-stale-text">
     <strong>试卷原文已修改</strong>
     <span>当前展示的是修改前的答案与解析，是否需要前往修改或更新答案？</span>
    </div>
    <div class="answer-stale-actions">
     <button type="button" class="secondary-button" @click="emit('edit')">修改答案</button>
     <button v-if="canGenerate" type="button" class="text-button" @click="emit('generate')">重新生成</button>
     <button type="button" class="icon-button" aria-label="关闭提示" title="关闭提示" @click="emit('dismissStale')"><Icon name="close" /></button>
    </div>
   </div>
  </Transition>
  <div ref="scroll" class="answer-panel-scroll" tabindex="0">
   <slot v-if="!isStudyUnit" name="question" />
   <template v-if="content">
    <AnswerContentPanel mode="answer" :unit="unit" :content="content" :answer="answer" :sentence="sentence" active @locate="emit('locate',$event)" @study="study">
     <template #sentence-nav><slot name="question" /></template>
    </AnswerContentPanel>
   </template>
   <div v-else class="answer-empty"><Icon name="book" /><h3>尚未生成答案</h3><p>{{unit.available?'生成后可查看参考答案、完整释义与原文依据。':unit.unavailable_reason}}</p><button class="secondary-button" :disabled="!canGenerate" @click="emit('generate')"><Icon name="plus" />生成当前材料答案</button></div>
  </div>
 </section>
</template>
