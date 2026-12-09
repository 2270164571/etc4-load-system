import { computed } from 'vue'
import { useWorkbenchContext } from './useWorkbench'

export function useExamPreview(){
  const state=useWorkbenchContext()
  const previewExams=computed(()=>{
    const exams=state.selected.value.length?state.selected.value:state.visible.value
    const active=state.activeExam.value
    return active&&!exams.some(exam=>exam.id===active.id)?[active,...exams]:exams
  })
  const previewExamId=computed(()=>state.activeExam.value?.id||'')
  const sourcePdfUrl=computed(()=>state.activeExam.value?`/api/exams/${state.activeExam.value.id}/source`:'')
  function selectTab(nextTab:'source'|'content'|'layout'|'answers'){
    state.tab.value=nextTab
    if(nextTab==='layout'&&!state.pdfPreview.value&&!state.previewPending.value&&!state.submitting.value&&state.activeExam.value&&state.parts.value.length&&state.pdfAvailable.value){
      void state.submit(true)
    }
  }
  function changePreview(event:Event){
    const id=(event.target as HTMLSelectElement).value
    const exam=previewExams.value.find(item=>item.id===id)
    if(exam){
      void state.openExam(exam).then(()=>{
        if(state.tab.value==='layout'&&!state.pdfPreview.value&&!state.previewPending.value&&!state.submitting.value&&state.parts.value.length&&state.pdfAvailable.value){
          void state.submit(true)
        }
      })
    }
  }
  return {...state,previewExams,previewExamId,sourcePdfUrl,selectTab,changePreview}
}
