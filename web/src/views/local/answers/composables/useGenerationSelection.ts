import {computed,ref,type Ref} from 'vue'
import type {AnswerWorkspace,AnswerGenerationSelection,AnswerRun} from '../../../../api/answer-types'

export function retrySelectionsForRun(run:AnswerRun,unitIds?:string[]):AnswerGenerationSelection[]{
 const targetIds=unitIds?.length?unitIds:(run.tasks?.filter(t=>t.status==='failed').map(t=>t.unit_id)||[run.unit_id])
 const byUnit=new Map<string,AnswerGenerationSelection>()
 for(const sel of run.selections||[]){
  byUnit.set(sel.unit_id,{unit_id:sel.unit_id,full:Boolean(sel.full),modules:[...(sel.modules||[])],items:[...(sel.items||[])]})
 }
 return targetIds.map(id=>byUnit.get(id)||{unit_id:id,full:true,modules:[],items:[]})
}

export function useGenerationSelection(workspace:Ref<AnswerWorkspace|null>){
 const selected=ref<string[]>([])
 const modules=computed(()=>workspace.value?.units||[])
 const selections=computed<AnswerGenerationSelection[]>(()=>modules.value.filter(unit=>unit.available&&selected.value.includes(unit.id)).map(unit=>({unit_id:unit.id,full:true,modules:[],items:[]})))
 const summary=computed(()=>selections.value.length?`已选择 ${selections.value.length} 个模块`:'尚未选择模块')
 function selectAll(){selected.value=modules.value.filter(unit=>unit.available).map(unit=>unit.id)}
 function clear(){selected.value=[]}
 return {modules,selected,selections,summary,selectAll,clear}
}
