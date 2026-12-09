import { computed,ref,watch } from 'vue'
import type { Ref } from 'vue'
import type { Exam,Part,Omission,CompletionChoice,CompletionOptions } from '../../../../api/types'

export function useCompletion(selected:Ref<Exam[]>,active:Ref<Exam|null>,parts:Ref<Part[]>,exams:Ref<Exam[]>){
  const completionMode=ref<CompletionOptions['completion_mode']>('original')
  const choices=ref<Record<string,CompletionChoice>>({})
  const exportOmissions=computed(()=>selected.value.flatMap(exam=>exam.omissions.filter(o=>parts.value.includes(o.part))))
  const completionRows=computed(()=>{
    const targets=active.value&&!selected.value.some(e=>e.id===active.value!.id)?[...selected.value,active.value]:selected.value
    return targets.flatMap(exam=>exam.omissions.filter(o=>parts.value.includes(o.part)).map(omission=>({exam,omission,previewOnly:!selected.value.some(e=>e.id===exam.id)})))
  })
  function defaultCandidate(omission:Omission){
    return omission.candidates.find(c=>c.kind==='exact')||omission.candidates[0]
  }
  function choiceFor(omission:Omission):CompletionChoice|undefined{
    const candidate=defaultCandidate(omission)
    if(!candidate)return undefined
    return {
      exam_id:omission.exam_id,
      part:omission.part,
      source_id:candidate.source_id,
      source_hash:candidate.source_hash,
      accept_practice:candidate.kind==='practice',
    }
  }
  function isFilled(omission:Omission){return completionMode.value==='fill'&&Boolean(defaultCandidate(omission))}
  function setFilled(omission:Omission,filled:boolean){
    const candidate=filled?defaultCandidate(omission):undefined
    const next={...choices.value}
    if(candidate)next[omission.id]=choiceFor(omission)!
    else delete next[omission.id]
    choices.value=next
  }
  function fillAllLinked(){
    const next={...choices.value}
    for(const {omission} of completionRows.value){
      const c=choiceFor(omission)
      if(c)next[omission.id]=c
    }
    choices.value=next
  }
  watch(completionMode,(mode)=>{
    if(mode==='fill')fillAllLinked()
  })
  function completionFor(ids:string[]):CompletionOptions{
    if(completionMode.value!=='fill'){
      return {completion_mode:'original',completion_choices:[]}
    }
    return {completion_mode:'fill',completion_choices:ids.flatMap(id=>{
      const exam=exams.value.find(e=>e.id===id)
      return (exam?.omissions||[]).filter(o=>parts.value.includes(o.part)).flatMap(o=>{const c=choiceFor(o);return c?[c]:[]})
    })}
  }
  const filledCount=computed(()=>completionMode.value==='fill'?exportOmissions.value.filter(o=>Boolean(defaultCandidate(o))).length:0)
  const remainingCount=computed(()=>exportOmissions.value.length-filledCount.value)
  watch(exams,()=>{ // Refreshed hashes invalidate prior choices instead of silently adopting new data.
    const next:Record<string,CompletionChoice>={}
    if(completionMode.value==='fill'){
      for(const exam of exams.value)for(const omission of exam.omissions){const choice=choiceFor(omission);if(choice)next[omission.id]=choice}
    }
    choices.value=next
  })
  return {completionMode,choices,exportOmissions,completionRows,defaultCandidate,isFilled,setFilled,completionFor,filledCount,remainingCount,fillAllLinked,clearCompletions:()=>{choices.value={}}}
}
