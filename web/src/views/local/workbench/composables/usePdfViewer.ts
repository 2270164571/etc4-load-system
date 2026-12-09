import { ref,computed,watch,nextTick,onMounted,onUnmounted } from 'vue'
import type { Ref } from 'vue'
import type { PdfPage } from '../../../../api/types'
import { workbenchApi } from '../../../../api/modules/workbench'

export function usePdfViewer(source:Ref<string>,initialPage?:Ref<number|undefined>){
  const pages=ref<PdfPage[]>([]),loading=ref(true),error=ref('')
  const scrollArea=ref<HTMLElement|null>(null),viewportWidth=ref(800),zoom=ref('fit')
  let observer:ResizeObserver|undefined,version=0
  const currentPage=ref(1)
  const displayScale=computed(()=>zoom.value==='fit'?viewportWidth.value/((pages.value[0]?.width||595)*96/72):Number(zoom.value)/100)
  const displayZoom=computed(()=>Math.round(displayScale.value*100))
  function pageWidth(page:PdfPage){return page.width*96/72*displayScale.value}
  function pageSource(page:PdfPage){const [base,query]=source.value.split('?');return `${base}/pages/${page.number}${query?'?'+query:''}`}
  function goToPage(){const number=Math.max(1,Math.min(pages.value.length,Number(currentPage.value)||1));currentPage.value=number;const area=scrollArea.value,target=area?.querySelector(`[data-page-number="${number}"]`);if(area&&target)area.scrollTop+=target.getBoundingClientRect().top-area.getBoundingClientRect().top-8}
  function adjustZoom(delta:number){zoom.value=String(Math.max(50,Math.min(200,Math.round(displayZoom.value/25)*25+delta)))}
  async function load(){
    const current=++version
    loading.value=true;error.value=''
    try{
      const info=await workbenchApi.pdfSourceInfo(source.value)
      if(current===version){pages.value=info.pages;loading.value=false;await nextTick();if(current===version)goToPage()}
    }catch(issue){if(current===version)error.value=(issue as Error).message}
    finally{if(current===version)loading.value=false}
  }
  watch(source,()=>{zoom.value='fit';currentPage.value=initialPage?.value||1;if(scrollArea.value)scrollArea.value.scrollTop=0;void load()},{immediate:true})
  if(initialPage)watch(initialPage,()=>{currentPage.value=initialPage.value||1;void nextTick().then(goToPage)})
  onMounted(()=>{
    observer=new ResizeObserver(()=>{if(scrollArea.value?.clientWidth)viewportWidth.value=Math.max(160,scrollArea.value.clientWidth-32)})
    if(scrollArea.value)observer.observe(scrollArea.value)
  })
  onUnmounted(()=>{version++;observer?.disconnect()})
  return {pages,loading,error,scrollArea,zoom,displayZoom,pageWidth,pageSource,adjustZoom,load,currentPage,goToPage}
}
