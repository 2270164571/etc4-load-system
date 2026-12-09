<script setup lang="ts">
import { computed } from 'vue'
import type { AnswerMaterial, MaterialQuestion, QuestionAnswer } from '../../../../api/answer-types'
import Icon from '../../../../components/Icon.vue'
const props=defineProps<{unit:AnswerMaterial;questions:MaterialQuestion[];question:MaterialQuestion|null;answer?:QuestionAnswer|null;index:number;canGenerate:boolean;collapsed:boolean}>()
defineEmits<{select:[index:number];move:[offset:number];generate:[];toggle:[]}>()
const optionTranslations=computed(()=>{
 const map=new Map<string,string>()
 for(const oa of props.answer?.options_analysis||[]){
  if(oa.label&&oa.translation_zh)map.set(oa.label.trim().toUpperCase(),oa.translation_zh.trim())
 }
 return map
})
function optionZh(label:string){return optionTranslations.value.get(label.trim().toUpperCase())||''}
</script>
<template>
 <section class="answer-question-panel" aria-labelledby="answer-question-title">
  <header class="answer-question-toolbar">
   <h2 id="answer-question-title">{{unit.part==='writing'||unit.part==='translation'?'逐句':'题目'}}</h2>
   <div class="answer-question-nav"><button class="icon-button" :disabled="index===0" :aria-label="unit.part==='writing'||unit.part==='translation'?'上一句':'上一题'" @click="$emit('move',-1)"><Icon name="previous" /></button><div role="group" :aria-label="unit.part==='writing'||unit.part==='translation'?'选择句子':'选择题目'"><button v-for="(item,i) in questions" :key="item.id" :class="{active:i===index}" :aria-pressed="i===index" :aria-label="`查看第 ${item.number} ${unit.part==='writing'||unit.part==='translation'?'句':'题'}`" @click="$emit('select',i)">{{item.number}}</button></div><button class="icon-button" :disabled="index>=questions.length-1" :aria-label="unit.part==='writing'||unit.part==='translation'?'下一句':'下一题'" @click="$emit('move',1)"><Icon name="next" /></button></div>
   <button v-if="unit.part==='reading_b'||unit.part==='reading_c'" class="text-button answer-generate-question" :disabled="!canGenerate" @click="$emit('generate')">生成本题解析</button>
   <button v-if="unit.part!=='writing'&&unit.part!=='translation'" class="icon-button" :aria-label="collapsed?'显示题目':'收起题目'" :title="collapsed?'显示题目':'收起题目'" :aria-expanded="!collapsed" aria-controls="answer-question-body" @click="$emit('toggle')"><Icon :name="collapsed?'plus':'minus'" /></button>
  </header>
  <Transition name="panel-fade">
   <div v-if="unit.part!=='writing'&&unit.part!=='translation'" v-show="!collapsed" id="answer-question-body" class="answer-question-body">
    <template v-if="question">
     <p class="answer-question-stem">{{question.text}}</p>
     <p v-if="question.sentence_en" class="answer-question-translation">{{question.sentence_en}}</p>
     <div v-if="unit.part==='reading_c'" class="answer-question-options">
      <div v-for="option in question.options" :key="option.label" class="answer-question-opt-card" :class="{'is-correct':answer?.option_label&&option.label.trim().toUpperCase()===answer.option_label.trim().toUpperCase()}">
       <div class="answer-question-opt-en"><b>{{option.label}}</b><span>{{option.content}}</span></div>
       <div v-if="optionZh(option.label)" class="answer-question-opt-zh">{{optionZh(option.label)}}</div>
      </div>
     </div>
    </template>
    <p v-else class="answer-small-hint">该材料暂未提供具体题目。</p>
   </div>
  </Transition>
 </section>
</template>
