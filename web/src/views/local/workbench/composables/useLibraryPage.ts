import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import type { Exam } from '../../../../api/types'
import type { PracticeExamSummary } from '../../../../api/practice-types'
import { practiceApi } from '../../../../api/modules/practice'
import { useWorkbenchContext } from './useWorkbench'

export function useLibraryPage(){
  const state=useWorkbenchContext()
  const router=useRouter()
  const practiceSummary=ref<Record<string,PracticeExamSummary>>({})
  async function loadPracticeSummary(){
    try{practiceSummary.value=await practiceApi.summaryMap()}catch{practiceSummary.value={}}
  }
  onMounted(()=>{void loadPracticeSummary()})
  function viewExam(exam:Exam){
    if(!state.selectedIds.value.includes(exam.id)){
      state.selectedIds.value=[...state.selectedIds.value,exam.id]
    }
    state.tab.value='content'
    void state.openExam(exam)
    void router.push('/export')
  }
  function continueToExport(){
    const first=state.selected.value[0]
    if(!first)return
    if(!state.selected.value.some(exam=>exam.id===state.activeExam.value?.id)){
      state.tab.value='content'
      void state.openExam(first)
    }
    void router.push('/export')
  }
  function viewAnswers(exam:Exam){void router.push(`/answers/${exam.id}`)}
  function practiceExam(exam:Exam){void router.push(`/practice/${exam.id}`)}
  function editLocalExam(exam:Exam){void router.push(`/override/${exam.id}`)}
  return {...state,practiceSummary,viewExam,viewAnswers,practiceExam,editLocalExam,continueToExport}
}
