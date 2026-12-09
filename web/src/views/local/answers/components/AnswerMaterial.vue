<script setup lang="ts">
import {computed,nextTick,ref,watch} from 'vue'
import type { AnswerMaterial,AnswerContent,Evidence,WordNote } from '../../../../api/answer-types'
import { posLabel } from '../composables/answerLabels'
import Icon from '../../../../components/Icon.vue'
const props=defineProps<{unit:AnswerMaterial;content:AnswerContent|null|undefined;highlight:Evidence|null}>()
const scroll=ref<HTMLElement|null>(null),translated=ref(false)
const canTranslate=computed(()=>!!props.content?.paragraph_analysis?.length||!!props.content?.reference_translation?.length||!!props.content?.task_analysis?.prompt_translation_zh||!!props.content?.word_bank_analysis?.length)
const isTranslation=computed(()=>props.unit.part==='translation')
const bilingualHeaders=computed(()=>isTranslation.value?{left:'中文原文',right:'参考译文'}:{left:'英文原文',right:'中文译文'})
const wordBankNotes=computed(()=>{
 const map=new Map<string,WordNote>()
 for(const note of props.content?.word_bank_analysis||[]){
  if(note.label)map.set(note.label.trim().toUpperCase(),note)
 }
 return map
})
function paragraphTranslation(index:number){
 const paraZh=props.content?.paragraph_analysis?.find(p=>p.paragraph_index===index)?.translation_zh
 if(paraZh)return paraZh.trim()
 const refEn=props.content?.reference_translation?.find(p=>p.paragraph_index===index)?.text_en
 if(refEn)return refEn.trim()
 const promptZh=props.content?.task_analysis?.prompt_translation_zh
 if(promptZh&&index===props.unit.paragraphs.length-1)return promptZh.trim()
 return ''
}
function wordNoteFor(label:string){return wordBankNotes.value.get(label.trim().toUpperCase())}
function pieces(text:string,index:number){const quote=props.highlight?.paragraph_index===index?props.highlight.quote:'';const start=quote?text.indexOf(quote):-1;return start<0?{before:text,quote:'',after:''}:{before:text.slice(0,start),quote,after:text.slice(start+quote.length)}}
watch(()=>props.unit.id,()=>{translated.value=false;if(scroll.value)scroll.value.scrollTop=0})
watch(()=>props.highlight,async value=>{if(!value)return;await nextTick();scroll.value?.querySelector(`[data-paragraph="${value.paragraph_index}"]`)?.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})})
</script>
<template>
 <div class="answer-material-body">
  <div class="answer-source-tools"><span>原卷材料</span><div v-if="canTranslate" class="answer-language"><button :class="{active:!translated}" @click="translated=false">原文</button><button :class="{active:translated}" @click="translated=true">中英对照</button></div></div>
  <div ref="scroll" class="answer-material-scroll" tabindex="0" aria-label="文章与题目材料滚动区域">
   <div v-if="!unit.available" class="answer-source-notice"><Icon name="file" /><p>{{unit.unavailable_reason}}</p></div>
   <article class="answer-source-paper" :class="{'answer-source-chinese':isTranslation&&!translated}">
    <h3 v-if="unit.source.passage_title||unit.source.title||unit.source.label">{{unit.source.passage_title||unit.source.title||unit.source.label}}</h3>
    <Transition name="panel-fade" mode="out-in">
     <div v-if="translated" key="bilingual" class="answer-bilingual-card">
      <div class="answer-bilingual-head"><span>{{bilingualHeaders.left}}</span><span>{{bilingualHeaders.right}}</span></div>
      <div v-for="paragraph in unit.paragraphs" :key="paragraph.index" class="answer-bilingual-row" :class="{'is-located':highlight?.paragraph_index===paragraph.index}" :data-paragraph="paragraph.index">
       <div class="answer-bilingual-col-src" :class="{'has-label':paragraph.label}">
        <span v-if="paragraph.label" class="answer-paragraph-letter">{{paragraph.label}}</span>
        <p>{{pieces(paragraph.text,paragraph.index).before}}<mark v-if="pieces(paragraph.text,paragraph.index).quote">{{pieces(paragraph.text,paragraph.index).quote}}</mark>{{pieces(paragraph.text,paragraph.index).after}}</p>
       </div>
       <p class="answer-bilingual-col-trans" :class="{'is-english':isTranslation,'is-empty':!paragraphTranslation(paragraph.index)}" :lang="isTranslation?'en':'zh-CN'">{{paragraphTranslation(paragraph.index)||'暂无对应译文'}}</p>
      </div>
     </div>
     <div v-else key="source">
      <div v-for="paragraph in unit.paragraphs" :key="paragraph.index" class="answer-source-paragraph" :class="{'has-label':paragraph.label,'is-located':highlight?.paragraph_index===paragraph.index}" :data-paragraph="paragraph.index"><span v-if="paragraph.label" class="answer-paragraph-letter">{{paragraph.label}}</span><p>{{pieces(paragraph.text,paragraph.index).before}}<mark v-if="pieces(paragraph.text,paragraph.index).quote">{{pieces(paragraph.text,paragraph.index).quote}}</mark>{{pieces(paragraph.text,paragraph.index).after}}</p></div>
     </div>
    </Transition>
    <figure v-for="figure in unit.source.figures" :key="figure.url" class="answer-source-figure"><img :src="figure.url" :alt="figure.description" loading="lazy"><figcaption>{{figure.description}}</figcaption></figure>
   </article>
   <section v-if="unit.source.word_bank?.length" class="answer-original-bank" aria-label="原题词库">
    <h3>词库</h3>
    <div v-if="translated" class="answer-bank-bilingual-grid">
     <div v-for="option in unit.source.word_bank" :key="option.label" class="answer-bank-bilingual-item">
      <div class="answer-bank-en"><b>{{option.label}}</b><span>{{option.content}}</span></div>
      <div class="answer-bank-zh" :class="{'is-empty':!wordNoteFor(option.label)?.meaning_in_context_zh}">
       <span v-if="wordNoteFor(option.label)?.part_of_speech" class="answer-bank-pos">{{posLabel(wordNoteFor(option.label)!.part_of_speech!)}}</span>
       <span>{{wordNoteFor(option.label)?.meaning_in_context_zh?.trim()||'暂无释义'}}</span>
      </div>
     </div>
    </div>
    <div v-else><span v-for="option in unit.source.word_bank" :key="option.label"><b>{{option.label}}</b>{{option.content}}</span></div>
   </section>
  </div>
 </div>
</template>
