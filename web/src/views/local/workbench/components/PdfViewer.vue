<script setup lang="ts">
import { ref,toRef,nextTick,useId } from 'vue'
import type { PdfPage, CropRegion } from '../../../../api/types'
import Icon from '../../../../components/Icon.vue'
import { usePdfViewer } from '../composables/usePdfViewer'
const props=defineProps<{url:string;initialPage?:number;controlsAtBottom?:boolean;captureMode?:boolean;captureRegions?:CropRegion[]}>()
const emit=defineEmits<{addRegion:[region:CropRegion];removeRegion:[index:number]}>()
const viewerId=useId(),zoomId=viewerId+'-zoom',pageJumpId=viewerId+'-page'
const {pages,loading,error,scrollArea,zoom,displayZoom,pageWidth,pageSource,adjustZoom,load,currentPage,goToPage}=usePdfViewer(toRef(props,'url'),toRef(props,'initialPage'))
const drawing=ref<{page:number;startX:number;startY:number;curX:number;curY:number;width:number;height:number}|null>(null)
function clamp01(value:number){return Math.max(0,Math.min(1,value))}
function pageRegions(pageNumber:number){
  return (props.captureRegions||[]).map((region,index)=>({region,index})).filter(item=>item.region.page===pageNumber)
}
function boxStyle(bbox:[number,number,number,number],page:PdfPage){
  const [x0,y0,x1,y1]=bbox
  return {
    left:`${(x0/page.width)*100}%`,
    top:`${(y0/page.height)*100}%`,
    width:`${((x1-x0)/page.width)*100}%`,
    height:`${((y1-y0)/page.height)*100}%`
  }
}
function draftStyle(){
  const d=drawing.value;if(!d)return {}
  const x0=Math.min(d.startX,d.curX),y0=Math.min(d.startY,d.curY),x1=Math.max(d.startX,d.curX),y1=Math.max(d.startY,d.curY)
  return {left:`${x0*100}%`,top:`${y0*100}%`,width:`${(x1-x0)*100}%`,height:`${(y1-y0)*100}%`}
}
function startDraw(event:PointerEvent,page:PdfPage){
  if(!props.captureMode||event.button!==0)return
  if((event.target as HTMLElement).closest('.pdf-capture-remove'))return
  const stage=event.currentTarget as HTMLElement
  const rect=stage.getBoundingClientRect()
  if(!rect.width||!rect.height)return
  event.preventDefault()
  stage.setPointerCapture(event.pointerId)
  const x=clamp01((event.clientX-rect.left)/rect.width),y=clamp01((event.clientY-rect.top)/rect.height)
  drawing.value={page:page.number,startX:x,startY:y,curX:x,curY:y,width:page.width,height:page.height}
}
function moveDraw(event:PointerEvent,page:PdfPage){
  const d=drawing.value
  if(!d||d.page!==page.number)return
  const stage=event.currentTarget as HTMLElement
  const rect=stage.getBoundingClientRect()
  if(!rect.width||!rect.height)return
  d.curX=clamp01((event.clientX-rect.left)/rect.width)
  d.curY=clamp01((event.clientY-rect.top)/rect.height)
}
function endDraw(event:PointerEvent,page:PdfPage){
  const d=drawing.value
  if(!d||d.page!==page.number)return
  const stage=event.currentTarget as HTMLElement
  if(stage.hasPointerCapture(event.pointerId))stage.releasePointerCapture(event.pointerId)
  const x0=Math.round(Math.min(d.startX,d.curX)*d.width*10)/10
  const y0=Math.round(Math.min(d.startY,d.curY)*d.height*10)/10
  const x1=Math.round(Math.max(d.startX,d.curX)*d.width*10)/10
  const y1=Math.round(Math.max(d.startY,d.curY)*d.height*10)/10
  drawing.value=null
  if(x1-x0>=10&&y1-y0>=10)emit('addRegion',{page:page.number,bbox:[x0,y0,x1,y1]})
}
defineExpose({jumpToPage(number:number){currentPage.value=number;void nextTick().then(goToPage)}})
</script>
<template>
  <div class="pdf-document" :class="{'pdf-document--bottom':controlsAtBottom}">
    <div class="pdf-tools"><span v-if="!controlsAtBottom" class="pdf-page-count">{{pages.length}} 页</span><div class="pdf-zoom-controls"><button class="icon-button" aria-label="缩小 PDF" :disabled="displayZoom<=50" @click="adjustZoom(-25)"><Icon name="minus" /></button><label class="sr-only" :for="zoomId">PDF 缩放</label><select :id="zoomId" v-model="zoom"><option value="fit">适合宽度</option><option v-for="value in [50,75,100,125,150,175,200]" :key="value" :value="String(value)">{{value}}%</option></select><button class="icon-button" aria-label="放大 PDF" :disabled="displayZoom>=200" @click="adjustZoom(25)"><Icon name="plus" /></button></div><a v-if="!controlsAtBottom" :href="url" target="_blank" rel="noopener" class="pdf-open">打开 PDF<Icon name="arrow" /></a></div>
    <form v-if="pages.length&&!error" class="pdf-page-jump" @submit.prevent="goToPage"><label :for="pageJumpId">{{controlsAtBottom?'页码':'跳转至'}}</label><input :id="pageJumpId" v-model.number="currentPage" aria-label="PDF 跳转页码" type="number" min="1" :max="pages.length"><span v-if="controlsAtBottom" class="pdf-page-count">/ {{pages.length}} 页</span><button type="submit">前往</button></form>
    <div ref="scrollArea" class="pdf-scroll" tabindex="0" aria-label="PDF 连续滚动预览">
      <div v-if="loading" class="preview-empty"><span class="spinner"></span><p>正在加载 PDF</p></div>
      <div v-else-if="error" class="preview-empty"><p role="alert">{{error}}</p><button class="secondary-button" @click="load">重新加载</button></div>
      <figure v-for="page in loading||error?[]:pages" :key="page.number" :data-page-number="page.number" class="pdf-page" :style="{width:`${pageWidth(page)}px`}">
        <div class="pdf-page-stage" :class="{'pdf-page-stage--capture':captureMode}" @pointerdown="startDraw($event,page)" @pointermove="moveDraw($event,page)" @pointerup="endDraw($event,page)" @pointercancel="drawing=null">
          <img :src="pageSource(page)" :alt="`PDF 第 ${page.number} 页`" loading="lazy" draggable="false" :style="{aspectRatio:`${page.width}/${page.height}`}" @error="error='PDF 页面加载失败，请重新加载。'">
          <template v-if="captureMode">
            <div v-for="item in pageRegions(page.number)" :key="item.index" class="pdf-capture-box" :style="boxStyle(item.region.bbox,page)">
              <span class="pdf-capture-badge">#{{item.index+1}}</span>
              <button type="button" class="pdf-capture-remove" :aria-label="`移除选区 ${item.index+1}`" @click.stop="emit('removeRegion',item.index)">×</button>
            </div>
            <div v-if="drawing&&drawing.page===page.number" class="pdf-capture-draft" :style="draftStyle()"></div>
          </template>
        </div>
        <figcaption>第 {{page.number}} 页 / 共 {{pages.length}} 页</figcaption>
      </figure>
    </div>
  </div>
</template>
