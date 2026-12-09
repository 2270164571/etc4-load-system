import { computed } from 'vue'
import type { Omission,Part,PartQuality } from '../../../../api/types'

export type AvailabilityState = 'complete'|'review'|'missing'|'omitted'|'omitted_no_source'
export interface PartAvailabilitySource {
  parts: Record<Part, PartQuality>
  omissions?: Omission[]
}
export interface PartAvailabilityItem {
  part: Part
  letter: string
  code: AvailabilityState
  description: string
  icon: string
}
export const availabilityStates:{code:AvailabilityState;label:string;icon:string}[]=[
  {code:'complete',label:'完整',icon:'M2 6l2.5 2.5L10 3'},
  {code:'review',label:'需核对',icon:'M6 2v5 M6 9h.01'},
  {code:'missing',label:'缺失',icon:'M2 6h8'},
  {code:'omitted',label:'省略·有来源',icon:'M2 6h8 M6 2v8'},
  {code:'omitted_no_source',label:'省略·无来源',icon:'M3 3l6 6 M9 3L3 9'}
]
const parts:{part:Part;letter:string;name:string}[]=[
  {part:'writing',letter:'写',name:'作文'},
  {part:'listening',letter:'听',name:'听力'},
  {part:'reading_a',letter:'A',name:'选词填空'},
  {part:'reading_b',letter:'B',name:'段落匹配'},
  {part:'reading_c',letter:'C',name:'仔细阅读'},
  {part:'translation',letter:'译',name:'翻译'}
]

function describePart(exam:PartAvailabilitySource,part:Part,name:string){
  const omission=(exam.omissions||[]).find(o=>o.part===part)
  const quality=exam.parts[part]
  if(omission){
    if(omission.state==='not_provided'){
      return {code:'missing' as const,description:`${omission.label}：源文件未提供。${omission.candidates.length?'有练习补充候选，共用关系未确认，需在导出时手动选择。':'没有可用补充来源。'}`}
    }
    if(!omission.candidates.length){
      return {code:'omitted_no_source' as const,description:`${omission.label}：原卷省略，无可用关联来源；可导出省略说明，当前无法补全。`}
    }
    const sources=omission.candidates.map(c=>`${c.source_title}（${c.kind==='exact'?'已确认关联':'练习补充'}）`).join('；')
    return {code:'omitted' as const,description:`${omission.label}：原卷省略，有可用来源。${sources}。在导出时选择补充；练习来源不代表本套原始题序。`}
  }
  if(!quality?.available){
    return {code:'missing' as const,description:`${name}：缺失。${quality?.issues.join('；')||'原文未提供或尚未提取'}；该板块当前不可导出。`}
  }
  if(quality.issues.length){
    return {code:'review' as const,description:`${name}：需核对。${quality.issues.join('；')}。`}
  }
  return {code:'complete' as const,description:`${name}：题目结构完整，可导出；结构检查不能替代逐字校对。`}
}

export function usePartAvailability<T extends PartAvailabilitySource>(getExams:()=>T[]){
  const rows=computed(()=>getExams().map(exam=>({exam,availability:parts.map(({part,letter,name}):PartAvailabilityItem=>{
    const state=describePart(exam,part,name)
    const definition=availabilityStates.find(item=>item.code===state.code)!
    return {part,letter,...state,icon:definition.icon}
  })})))
  return {rows}
}
