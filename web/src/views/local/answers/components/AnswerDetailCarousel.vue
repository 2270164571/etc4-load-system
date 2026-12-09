<script setup lang="ts">
import { computed, ref } from 'vue'
import Icon from '../../../../components/Icon.vue'
import { useAnswerCarousel } from '../composables/useAnswerCarousel'

const props=defineProps<{enabled:boolean;questionNumber?:number;labels?:[string,string];itemLabel?:string;contextLabel?:string}>()
const index=ref(0)
const slides=computed(()=>props.labels||['本题解析','全部选项释义'])
const {down,up,cancel,keydown}=useAnswerCarousel(offset=>{index.value=(index.value+offset+slides.value.length)%slides.value.length})
</script>

<template>
 <section v-if="enabled" class="answer-detail-carousel" :aria-label="slides.join('与')" aria-roledescription="轮播" @keydown.stop="keydown" @pointerdown.stop="down" @pointerup.stop="up" @pointercancel.stop="cancel">
  <header class="answer-detail-toolbar">
   <h3>{{slides[index]}}<span v-if="itemLabel||questionNumber">{{itemLabel||`第 ${questionNumber} 题`}}</span></h3>
   <div class="answer-carousel-controls answer-detail-controls">
    <button class="icon-button" :aria-label="`上一页${contextLabel||'本题'}内容`" :title="`上一页${contextLabel||'本题'}内容`" @click="index=(index+1)%2"><Icon name="previous" /></button>
    <nav class="answer-detail-dots" :aria-label="`切换${contextLabel||'本题'}解析内容`"><button v-for="(label,i) in slides" :key="i" :aria-label="`显示${label}`" :title="label" :aria-current="index===i?'true':undefined" @click="index=i"><span aria-hidden="true"></span></button></nav>
    <span class="answer-detail-caption" aria-live="polite" aria-atomic="true"><span class="sr-only">{{slides[index]}} · </span>{{index+1}} / {{slides.length}}</span>
    <button class="icon-button" :aria-label="`下一页${contextLabel||'本题'}内容`" :title="`下一页${contextLabel||'本题'}内容`" @click="index=(index+1)%2"><Icon name="next" /></button>
   </div>
  </header>
  <div class="answer-detail-viewport">
   <div class="answer-detail-track">
    <article v-for="(label,i) in slides" :key="i" class="answer-detail-slide" :style="{transform:`translateX(${(i-index)*100}%)`}" role="group" aria-roledescription="幻灯片" :aria-label="`${i+1} / ${slides.length} · ${label}`" :aria-hidden="index!==i" :inert="index!==i" tabindex="0">
     <slot v-if="i===0" /><slot v-else name="options" />
    </article>
   </div>
  </div>
 </section>
 <slot v-else />
</template>
