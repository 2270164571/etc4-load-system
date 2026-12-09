import { requestJson } from '../client'
import type { Catalogue,ClearTasksResponse,CompletionOptions,ExportRequest,Job,Part,Preview,PdfPreview,TaskCategory,TaskCenterResponse } from '../types'
const call = <T>(url:string,body?:unknown)=>requestJson<T>(url,{body,fallbackError:'参数无效，请检查排版设置和试卷选择'})
export const workbenchApi={
  catalogue:()=>call<Catalogue>('/api/catalogue'),
  refresh:()=>call<{count:number}>('/api/catalogue/refresh',{}),
  preview:(id:string,parts:Part[],completion:CompletionOptions)=>call<Preview>(`/api/exams/${id}/preview`,{exam_ids:[id],parts,...completion}),
  export:(request:ExportRequest)=>call<Job>('/api/exports',request),
  /** GET /api/jobs/{id}/preview/info — actual PDF page sizes in points. */
  pdfInfo:(id:string)=>call<PdfPreview>(`/api/jobs/${id}/preview/info`),
  pdfSourceInfo:(url:string)=>call<PdfPreview>(url.split('?')[0]+'/info'+(url.includes('?')?'?'+url.split('?')[1]:'')),
  jobs:()=>call<Job[]>('/api/jobs'),
  clearJobs:(id?:string)=>call<{cleared:number;cleared_ids:string[]}>(id?`/api/jobs/${id}/clear`:'/api/jobs/clear',{}),
  job:(id:string)=>call<Job>(`/api/jobs/${id}`),
  tasks:()=>call<TaskCenterResponse>('/api/tasks'),
  cancelTask:(category:TaskCategory,id:string)=>call<unknown>(`/api/tasks/${encodeURIComponent(category)}/${encodeURIComponent(id)}/cancel`,{}),
  clearTasks:(category?:TaskCategory,id?:string)=>{
    const params=new URLSearchParams()
    if(category) params.set('category',category)
    if(id) params.set('task_id',id)
    const qs=params.toString()
    return call<ClearTasksResponse>(qs?`/api/tasks/clear?${qs}`:'/api/tasks/clear',{})
  }
}
