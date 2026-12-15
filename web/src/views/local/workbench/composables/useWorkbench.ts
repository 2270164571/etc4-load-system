import { ref,reactive,computed,onMounted,onUnmounted,watch,provide,inject } from 'vue'
import type { InjectionKey } from 'vue'
import type { Exam,ExportRequest,Job,Layout,Level,Part,Preview,TaskCategory,TaskCenterCounts,UnifiedTask } from '../../../../api/types'
import { workbenchApi } from '../../../../api/modules/workbench'
import { communityApi } from '../../../../api/modules/community'
import { showError, showSuccess, showWarn } from '../../../../composables/useFeedbackPopup'
import { useCompletion } from './useCompletion'

export const partNames:Record<Part,string>={writing:'作文',listening:'听力',reading_a:'选词填空',reading_b:'段落匹配',reading_c:'仔细阅读',translation:'翻译'}
export const defaultLayout:Layout={paper:'A4',orientation:'portrait',margin_top:2,margin_bottom:2,margin_left:2,margin_right:2,space_before:0,space_after:6,line_spacing:1.3,font_size:11,font_western:'Times New Roman',font_chinese:'宋体',new_page_per_exam:true,new_page_per_part:false}

const WORKBENCH_STATE_KEY = 'cet_workbench_selection_v1'
const VALID_PARTS: Part[] = ['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation']
const VALID_FORMATS: ExportRequest['format'][] = ['txt', 'docx', 'pdf', 'source_pdf']
const EXPORT_FORMAT_LABELS: Record<ExportRequest['format'], string> = {
  docx: 'Word 导出',
  pdf: 'PDF 导出',
  source_pdf: '原卷 PDF 导出',
  txt: 'TXT 导出',
}
const EXPORT_STATUS_LABELS: Record<Job['status'], string> = {
  queued: '等待处理',
  running: '正在生成',
  completed: '已完成',
  partial: '部分完成',
  failed: '未完成',
}

function jobToUnifiedTask(job: Job, fallbackRequest: ExportRequest): UnifiedTask {
  const req = job.request ?? fallbackRequest
  const fmt = req.format
  const modeLabel = req.mode === 'merged' ? '合集' : '分卷'
  const examCount = req.exam_ids?.length ?? 0
  const total = job.total ?? examCount
  const completed = job.completed ?? 0
  const status = job.status ?? 'queued'
  const progressPct = total > 0
    ? Math.max(0, Math.min(100, Math.round((completed / total) * 100)))
    : (status === 'completed' ? 100 : 0)
  const isTerminal = status === 'completed' || status === 'partial' || status === 'failed'
  return {
    id: job.id,
    category: 'export',
    title: EXPORT_FORMAT_LABELS[fmt] || `${String(fmt).toUpperCase()} 导出`,
    subtitle: `${modeLabel} · ${examCount} 份试卷`,
    status,
    stage: EXPORT_STATUS_LABELS[status] || status,
    completed,
    total,
    progress_pct: progressPct,
    created_at: job.created_at,
    finished_at: null,
    error: job.error ?? null,
    errors: (job.errors ?? []).map(err => `${err.title}：${err.message}`).filter(Boolean),
    download_url: job.download_file ? `/api/jobs/${job.id}/download` : null,
    route: !isTerminal ? '/export' : null,
    can_cancel: false,
    can_clear: isTerminal,
  }
}

interface StoredWorkbenchState {
  level?: Level
  selectedIds?: string[]
  activeExamId?: string | null
  parts?: Part[]
  format?: ExportRequest['format']
  mode?: ExportRequest['mode']
}

function loadStoredWorkbenchState(): StoredWorkbenchState {
  try {
    const raw = window.localStorage.getItem(WORKBENCH_STATE_KEY)
    if (!raw) return {}
    return JSON.parse(raw) as StoredWorkbenchState
  } catch {
    return {}
  }
}

function saveStoredWorkbenchState(payload: StoredWorkbenchState) {
  try {
    window.localStorage.setItem(WORKBENCH_STATE_KEY, JSON.stringify(payload))
  } catch {
    // Ignore storage access errors
  }
}

export function useWorkbench(){
  const stored=loadStoredWorkbenchState()
  const initialLevel:Level=stored.level==='cet6'?'cet6':'cet4'
  const initialSelectedIds=Array.isArray(stored.selectedIds)?stored.selectedIds.filter((id):id is string=>typeof id==='string'):[]
  const initialParts=Array.isArray(stored.parts)?stored.parts.filter((p):p is Part=>VALID_PARTS.includes(p)):[]
  const initialFormat:ExportRequest['format']=stored.format&&VALID_FORMATS.includes(stored.format)?stored.format:'pdf'
  const initialMode:ExportRequest['mode']=stored.mode==='merged'?'merged':'separate'
  let restoredActiveExamId=typeof stored.activeExamId==='string'?stored.activeExamId:null

  const level=ref<Level>(initialLevel),exams=ref<Exam[]>([]),years=ref<number[]>([]),selectedYears=ref<number[]>([])
  const selectedIds=ref<string[]>(initialSelectedIds),parts=ref<Part[]>(initialParts.length?initialParts:['writing','listening','reading_a','reading_b','reading_c','translation']),query=ref(''),status=ref('all')
  const format=ref<ExportRequest['format']>(initialFormat),mode=ref<ExportRequest['mode']>(initialMode),allowWarnings=ref(false)
  const includeAudio=ref(false),includeAnswers=ref(false),answerMode=ref<'quick'|'detailed'>('detailed')
  watch(includeAnswers,(checked)=>{if(!checked&&tab.value==='answers')tab.value='content'})
  const layout=reactive<Layout>({...defaultLayout}),jobs=ref<Job[]>([]),tasks=ref<UnifiedTask[]>([]),taskCounts=ref<TaskCenterCounts>({total:0,active:0,by_category:{export:0,answer:0,el_import:0,speaklab_tts:0}}),loading=ref(true),submitting=ref(false),error=ref('')
  const counts=ref({cet4:0,cet6:0}),pdfAvailable=ref(false),activeExam=ref<Exam|null>(null),preview=ref<Preview|null>(null)
  const previewLoading=ref(false),pdfPreview=ref<string|null>(null),tab=ref<'source'|'content'|'layout'|'answers'>('content')
  const settingsTab=ref<'content'|'layout'>('content'),tasksOpen=ref(false),previewJobId=ref<string|null>(null)
  const clearingJobs=ref(false),jobNotice=ref(''),jobError=ref(''),syncAlertCount=ref(0)
  const previewPending=computed(()=>previewJobId.value!==null)
  let timer:ReturnType<typeof setInterval>|undefined,previewVersion=0,polling=false,jobsVersion=0
  const visible=computed(()=>exams.value.filter(e=>e.level===level.value&&(!selectedYears.value.length||selectedYears.value.includes(e.year))&&(!query.value||(e.title+`${e.year}年${e.month}月第${e.set_number}套`).replace(/\s/g,'').includes(query.value.replace(/\s/g,'')))&&(status.value==='all'||e.status===status.value)))
  const selected=computed(()=>exams.value.filter(e=>selectedIds.value.includes(e.id)))
  const completion=useCompletion(selected,activeExam,parts,exams)
  const allSelected=computed(()=>visible.value.length>0&&visible.value.every(e=>selectedIds.value.includes(e.id)))
  const problems=computed(()=>selected.value.flatMap(e=>parts.value.flatMap(part=>{
    if(e.omissions.some(o=>o.part===part))return []
    const quality=e.parts[part]
    return !quality?.available?[`${e.title} · ${partNames[part]}不可用`]:quality.issues.map(issue=>`${e.title} · ${partNames[part]}：${issue}`)
  })))
  const hasMissing=computed(()=>selected.value.some(e=>parts.value.some(p=>!e.parts[p]?.available&&!e.omissions.some(o=>o.part===p))))
  const canExport=computed(()=>{
    if(!selectedIds.value.length||submitting.value)return false
    if(format.value==='source_pdf')return selected.value.some(e=>e.has_exam_pdf!==false)
    return parts.value.length>0&&!hasMissing.value&&(!problems.value.length||allowWarnings.value)&&(format.value!=='pdf'||pdfAvailable.value)
  })
  const busyJobs=computed(()=>jobs.value.filter(j=>j.status==='queued'||j.status==='running'))
  const busyTaskCount=computed(()=>taskCounts.value.active)

  async function load(){
    error.value=''
    try{
      const data=await workbenchApi.catalogue()
      exams.value=data.items;counts.value=data.counts;pdfAvailable.value=data.pdf.available
      if(data.sync) syncAlertCount.value=Math.max(syncAlertCount.value,data.sync.conflict_count||0)
      selectedIds.value=selectedIds.value.filter(id=>exams.value.some(exam=>exam.id===id))
      years.value=[...new Set(exams.value.filter(e=>e.level===level.value).map(e=>e.year))].sort((a,b)=>b-a)
      const activeId=activeExam.value?.id||restoredActiveExamId
      restoredActiveExamId=null
      const active=(activeId?exams.value.find(e=>e.id===activeId):undefined)||selected.value[0]||visible.value[0]
      if(active) await openExam(active)
    }catch(e){error.value=(e as Error).message}finally{loading.value=false}
  }
  function toggleExam(id:string){selectedIds.value=selectedIds.value.includes(id)?selectedIds.value.filter(x=>x!==id):[...selectedIds.value,id]}
  function toggleAll(){const ids=visible.value.map(e=>e.id);selectedIds.value=allSelected.value?selectedIds.value.filter(id=>!ids.includes(id)):[...new Set([...selectedIds.value,...ids])]}
  function toggleYear(year:number){selectedYears.value=selectedYears.value.includes(year)?selectedYears.value.filter(y=>y!==year):[...selectedYears.value,year]}
  function togglePart(part:Part){parts.value=parts.value.includes(part)?parts.value.filter(p=>p!==part):[...parts.value,part]}
  function toggleReading(){const keys:Part[]=['reading_a','reading_b','reading_c'];parts.value=keys.every(p=>parts.value.includes(p))?parts.value.filter(p=>!keys.includes(p)):[...new Set([...parts.value,...keys])]}
  async function openExam(exam:Exam){
    activeExam.value=exam;pdfPreview.value=null;previewJobId.value=null;previewLoading.value=true
    const version=++previewVersion
    try{if(!parts.value.length){preview.value=null;return}const data=await workbenchApi.preview(exam.id,parts.value,completion.completionFor([exam.id]));if(version===previewVersion) preview.value=data}
    catch(e){error.value=(e as Error).message}
    finally{if(version===previewVersion) previewLoading.value=false}
  }
  async function submit(previewOnly=false){
    if(previewOnly&&!activeExam.value) return
    submitting.value=true;error.value=''
    try{
      const ids=previewOnly?[activeExam.value!.id]:selectedIds.value
      const request:ExportRequest={exam_ids:ids,parts:parts.value,format:previewOnly?'pdf':format.value,mode:previewOnly?'merged':mode.value,allow_warnings:allowWarnings.value,include_audio:previewOnly?false:includeAudio.value,include_answers:previewOnly?false:includeAnswers.value,answer_mode:previewOnly?undefined:answerMode.value,layout:{...layout},...completion.completionFor(ids)}
      const job=await workbenchApi.export(request)
      jobsVersion++
      jobs.value=[job,...jobs.value.filter(j=>j.id!==job.id)]
      if(previewOnly){
        previewJobId.value=job.id;tab.value='layout'
      }else{
        const task=jobToUnifiedTask(job,request)
        const existed=tasks.value.some(t=>t.category==='export'&&t.id===task.id)
        tasks.value=[task,...tasks.value.filter(t=>!(t.category==='export'&&t.id===task.id))]
        if(!existed){
          taskCounts.value={
            total:taskCounts.value.total+1,
            active:taskCounts.value.active+(task.status==='queued'||task.status==='running'?1:0),
            by_category:{
              ...taskCounts.value.by_category,
              export:(taskCounts.value.by_category.export??0)+1,
            },
          }
        }
        tasksOpen.value=true
      }
      triggerPollNow()
    }catch(e){error.value=(e as Error).message}finally{submitting.value=false}
  }
  async function pollJobs(){
    if(polling) return
    polling=true
    const version=jobsVersion
    try{
      const [jobsResult,tasksResult]=await Promise.allSettled([workbenchApi.jobs(),workbenchApi.tasks()])
      if(jobsResult.status==='fulfilled'){
        const latest=jobsResult.value
        const previewJob=previewJobId.value&&!latest.some(job=>job.id===previewJobId.value)
          ?await workbenchApi.job(previewJobId.value):null
        if(version!==jobsVersion)return
        jobs.value=latest
        for(const job of previewJob?[...latest,previewJob]:latest){
          if(previewJobId.value===job.id){
            if(job.status==='completed'||job.status==='partial'){pdfPreview.value=`/api/jobs/${job.id}/preview`;previewJobId.value=null;tab.value='layout'}
            else if(job.status==='failed'){previewJobId.value=null;error.value=job.error||job.errors[0]?.message||'排版预览生成失败，请查看任务详情'}
          }
        }
      }
      if(tasksResult.status==='fulfilled'&&version===jobsVersion){
        tasks.value=tasksResult.value.items
        taskCounts.value=tasksResult.value.counts
      }
    }catch{/* The catalogue load reports connectivity failures. */}finally{polling=false}
  }
  async function cancelTask(category:TaskCategory,id:string){
    try{
      await workbenchApi.cancelTask(category,id)
      showSuccess('已发送停止请求','任务将在当前步骤结束后停止')
      await pollJobs()
    }catch(issue){showError('停止任务失败',(issue as Error).message)}
  }
  async function clearTasks(category?:TaskCategory,id?:string){
    if(clearingJobs.value)return
    clearingJobs.value=true;jobError.value='';jobNotice.value='';jobsVersion++
    try{
      const result=await workbenchApi.clearTasks(category,id)
      jobsVersion++
      const cleared=new Set(result.cleared_ids)
      jobs.value=jobs.value.filter(job=>!cleared.has(job.id))
      tasks.value=tasks.value.filter(task=>!cleared.has(task.id))
      const refreshed=await workbenchApi.tasks().catch(()=>null)
      if(refreshed){tasks.value=refreshed.items;taskCounts.value=refreshed.counts}
      if(result.cleared) showSuccess('任务记录已清除',`已清除 ${result.cleared} 条任务记录`)
      else showWarn('无可清除记录','没有可清除的已结束记录')
    }catch(issue){showError('清除任务失败',(issue as Error).message)}finally{clearingJobs.value=false}
  }
  async function clearJobs(id?:string){
    if(clearingJobs.value)return
    clearingJobs.value=true;jobError.value='';jobNotice.value='';jobsVersion++
    try{
      const result=await workbenchApi.clearJobs(id)
      jobsVersion++
      const cleared=new Set(result.cleared_ids)
      jobs.value=jobs.value.filter(job=>!cleared.has(job.id))
      if(result.cleared) showSuccess('任务记录已清除',`已清除 ${result.cleared} 条任务记录，文件仍保存在本机`)
      else showWarn('无可清除记录','没有可清除的已结束记录')
    }catch(issue){showError('清除任务失败',(issue as Error).message)}finally{clearingJobs.value=false}
  }
  async function refresh(){loading.value=true;try{await workbenchApi.refresh();await load()}catch(e){error.value=(e as Error).message;loading.value=false}}
  watch([level,selectedIds,activeExam,parts,format,mode],()=>{
    saveStoredWorkbenchState({
      level:level.value,
      selectedIds:selectedIds.value,
      activeExamId:activeExam.value?.id||restoredActiveExamId,
      parts:parts.value,
      format:format.value,
      mode:mode.value,
    })
  },{deep:true})
  watch(error,msg=>{if(msg){showError('操作失败',msg);error.value=''}})
  watch(level,()=>{selectedIds.value=[];selectedYears.value=[];activeExam.value=null;preview.value=null;pdfPreview.value=null;years.value=[...new Set(exams.value.filter(e=>e.level===level.value).map(e=>e.year))].sort((a,b)=>b-a);if(visible.value[0])void openExam(visible.value[0])})
  watch(parts,()=>{if(activeExam.value)void openExam(activeExam.value)},{deep:true})
  watch([completion.completionMode,completion.choices],()=>{if(activeExam.value)void openExam(activeExam.value)},{deep:true})
  watch(layout,()=>{pdfPreview.value=null;previewJobId.value=null})
  watch(format,()=>{
    if(format.value==='txt'||format.value==='source_pdf')settingsTab.value='content'
    if(format.value==='source_pdf')tab.value='source'
  })
  async function backgroundSync(){
    try{
      const st=await communityApi.syncStatus()
      let alerts=st.conflict_count||0
      if(st.auto_check_on_startup){
        const chk=await communityApi.syncCheck()
        if(chk.has_updates) alerts+=chk.added_count+chk.modified_count+chk.deleted_count
      }
      syncAlertCount.value=alerts
    }catch{/* silent if upstream not yet published */}
  }
  function scheduleNextPoll(){
    if(timer) clearTimeout(timer)
    const delay=busyTaskCount.value>0||tasksOpen.value?1500:15000
    timer=setTimeout(async()=>{
      if(typeof document==='undefined'||!document.hidden) await pollJobs()
      scheduleNextPoll()
    },delay)
  }
  function triggerPollNow(){
    if(timer) clearTimeout(timer)
    void pollJobs().finally(()=>scheduleNextPoll())
  }
  watch(tasksOpen,open=>{if(open) triggerPollNow()})
  function catalogueChanged(){void load()}
  onMounted(async()=>{window.addEventListener('exam-catalogue-changed',catalogueChanged);await load();await pollJobs();void backgroundSync();scheduleNextPoll()})
  onUnmounted(()=>{if(timer)clearTimeout(timer);window.removeEventListener('exam-catalogue-changed',catalogueChanged)})
  return {...completion,exams,level,years,selectedYears,selectedIds,parts,query,status,format,mode,allowWarnings,includeAudio,includeAnswers,answerMode,layout,jobs,tasks,taskCounts,busyTaskCount,loading,submitting,error,counts,pdfAvailable,activeExam,preview,previewLoading,pdfPreview,previewPending,tab,settingsTab,tasksOpen,clearingJobs,jobNotice,jobError,syncAlertCount,clearJobs,cancelTask,clearTasks,visible,selected,allSelected,problems,hasMissing,canExport,busyJobs,toggleExam,toggleAll,toggleYear,togglePart,toggleReading,openExam,submit,refresh,resetLayout:()=>Object.assign(layout,defaultLayout)}
}

const workbenchKey:InjectionKey<ReturnType<typeof useWorkbench>>=Symbol('workbench')
export function provideWorkbench(){
  const state=useWorkbench()
  provide(workbenchKey,state)
  return state
}
export function useWorkbenchContext(){
  const state=inject(workbenchKey)
  if(!state)throw new Error('工作台页面需要共享状态容器')
  return state
}
