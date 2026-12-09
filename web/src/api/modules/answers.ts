import { requestJson } from '../client'
import type { AnswerDocument, AnswerModelSettings, AnswerRun, AnswerWorkspace, AnswerGenerationScope, AnswerGenerationModule, AnswerGenerationSelection } from '../answer-types'
const call = <T>(url:string,method='GET',body?:unknown,signal?:AbortSignal)=>requestJson<T>(url,{method,body,signal,fallbackError:'请求未完成，请检查填写的内容。'})
export const answersApi={
  workspace:(id:string,signal?:AbortSignal)=>call<AnswerWorkspace>(`/api/exams/${encodeURIComponent(id)}/answers`,'GET',undefined,signal),
  saveDocument:(id:string,unit_id:string,result:Record<string,unknown>)=>call<AnswerDocument>(`/api/exams/${encodeURIComponent(id)}/answers/${encodeURIComponent(unit_id)}`,'PUT',{result}),
  revertDocument:(id:string,unit_id:string)=>call<{deleted:boolean;unit_id:string;document:AnswerDocument|null}>(`/api/exams/${encodeURIComponent(id)}/answers/${encodeURIComponent(unit_id)}`,'DELETE'),
  generate:(id:string,unit_id:string,scope:AnswerGenerationScope,question_id?:string,module?:AnswerGenerationModule)=>call<AnswerRun>(`/api/exams/${encodeURIComponent(id)}/answer-runs`,'POST',{unit_id,scope,question_id,module}),
  batch:(id:string,selections:AnswerGenerationSelection[])=>call<AnswerRun>(`/api/exams/${encodeURIComponent(id)}/answer-batches`,'POST',{selections}),
  run:(id:string,run:string)=>call<AnswerRun>(`/api/exams/${encodeURIComponent(id)}/answer-runs/${run}`),
  cancel:(id:string,run:string)=>call<AnswerRun>(`/api/exams/${encodeURIComponent(id)}/answer-runs/${run}/cancel`,'POST',{}),
  settings:()=>call<AnswerModelSettings>('/api/answers/settings'),
  saveSettings:(body:AnswerModelSettings&{api_key?:string;clear_key:boolean})=>call<AnswerModelSettings>('/api/answers/settings','PUT',body),
  testSettings:()=>call<{connected:boolean;message:string}>('/api/answers/settings/test','POST',{})
}
