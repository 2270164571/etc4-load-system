import { computed,onActivated,onDeactivated,onUnmounted,ref,watch } from 'vue'
import { useRoute,useRouter } from 'vue-router'
import { answersApi } from '../../../../api/modules/answers'
import type { AnswerWorkspace,AnswerRun,AnswerModelSettings,MaterialQuestion,Evidence,AnswerGenerationScope,AnswerGenerationModule,AnswerGenerationSelection } from '../../../../api/answer-types'
import { useWorkbenchContext } from '../../workbench/composables/useWorkbench'
import { showError, showSuccess, showWarn } from '../../../../composables/useFeedbackPopup'
import { retrySelectionsForRun } from './useGenerationSelection'

export function useAnswersPage(){
  const route=useRoute(),router=useRouter(),{exams}=useWorkbenchContext()
  const workspace=ref<AnswerWorkspace|null>(null),unitId=ref(''),questionIndex=ref(0),slideIndex=ref(0)
  const loading=ref(false),busy=ref(false),error=ref(''),notice=ref(''),settingsOpen=ref(false)
  const progressOpen=ref(false),trackedRunId=ref<string|null>(null)
  const settings=ref<AnswerModelSettings|null>(null),testingSettings=ref(false),settingsNotice=ref(''),settingsError=ref('')
  const highlight=ref<Evidence|null>(null),mobilePanel=ref<'material'|'questions'>('questions')
  const dismissedStaleKeys=ref<Record<string,boolean>>({})
  const units=computed(()=>workspace.value?.units||[])
  const unit=computed(()=>units.value.find(value=>value.id===unitId.value)||units.value[0]||null)
  const unitIndex=computed(()=>units.value.findIndex(value=>value.id===unit.value?.id))
  const document=computed(()=>unit.value?workspace.value?.documents[unit.value.id]||null:null)
  const result=computed(()=>document.value?.result||null)
  const staleNoticeVisible=computed(()=>Boolean(document.value?.stale&&unit.value&&!dismissedStaleKeys.value[`${workspace.value?.exam.id||''}:${unit.value.id}`]))
  const content=computed(()=>result.value?.passages?.[0]||result.value)
  const questions=computed<MaterialQuestion[]>(()=>{
    if(unit.value?.part==='writing'&&content.value?.sentence_analysis?.length)return content.value.sentence_analysis.map((s,i)=>({id:s.sentence_id,number:i+1,text:s.sentence_en,options:[]}))
    if(unit.value?.part==='translation'&&content.value?.sentence_analysis?.length)return content.value.sentence_analysis.map((s,i)=>({id:s.sentence_id,number:i+1,text:(s.source_sentence_ids||[]).map(id=>unit.value!.source_sentences?.find(value=>value.id===id)?.text||'').join(''),sentence_en:s.sentence_en,options:[]}))
    return unit.value?.questions||[]
  })
  const question=computed(()=>questions.value[questionIndex.value]||questions.value[0]||null)
  const answer=computed(()=>content.value?.answers?.find(value=>value.number===question.value?.number)||null)
  const sentence=computed(()=>content.value?.sentence_analysis?.find(value=>value.sentence_id===question.value?.id)||null)
  const activeRun=computed(()=>workspace.value?.runs.find(run=>['queued','running'].includes(run.status))||null)
  const trackedRun=computed(()=>(trackedRunId.value?workspace.value?.runs.find(run=>run.id===trackedRunId.value):null)||activeRun.value||null)
  const lastRun=computed(()=>workspace.value?.runs.find(run=>run.unit_id===unit.value?.id||run.tasks?.some(t=>t.unit_id===unit.value?.id))||workspace.value?.runs[0]||null)
  const slides=computed(()=>{
    if(unit.value?.part==='writing')return [{key:'reference',label:'参考范文'},{key:'guide',label:'审题与思路'},{key:'sentence',label:'逐句学习'}]
    if(unit.value?.part==='translation')return [{key:'reference',label:'参考译文'},{key:'sentence',label:'逐句学习'}]
    if(unit.value?.part==='reading_b')return [{key:'answer',label:'答案解析'},{key:'material',label:'全部段落译文'}]
    if(unit.value?.part==='reading_c')return [{key:'answer',label:'答案解析'},{key:'material',label:'材料译文'}]
    return [{key:'answer',label:'答案解析'},{key:'options',label:'全部词库释义'},{key:'material',label:'材料译文'}]
  })
  const canGenerate=computed(()=>!!unit.value?.available&&!activeRun.value&&!busy.value&&!loading.value)
  const canGenerateQuestion=computed(()=>canGenerate.value&&['reading_b','reading_c'].includes(unit.value!.part)&&!!question.value)
  const coverage=computed(()=>content.value?.answers?.length||content.value?.sentence_analysis?.length||0)
  const canGenerateSelection=computed(()=>units.value.some(unit=>unit.available)&&!activeRun.value&&!busy.value&&!loading.value)
  let sequence=0,controller:AbortController|null=null,timer:ReturnType<typeof setInterval>|undefined,polling=false
  async function load(){
    const id=String(route.params.examId||'');if(!id)return
    const version=++sequence;controller?.abort();controller=new AbortController();loading.value=true;error.value=''
    try{const value=await answersApi.workspace(id,controller.signal);if(version!==sequence)return;workspace.value=value;if(!value.units.some(u=>u.id===unitId.value))unitId.value=value.units[0]?.id||''}
    catch(issue){if(version===sequence&&(issue as Error).name!=='AbortError')error.value=(issue as Error).message}
    finally{if(version===sequence)loading.value=false}
  }
  function chooseUnit(id:string){unitId.value=id;questionIndex.value=0;slideIndex.value=0;highlight.value=null;error.value='';notice.value=''}
  function moveUnit(offset:number){const selected=units.value[unitIndex.value+offset];if(selected)chooseUnit(selected.id)}
  function chooseQuestion(index:number){questionIndex.value=index;highlight.value=null;if(['writing','translation'].includes(unit.value?.part||'')&&content.value)slideIndex.value=slides.value.findIndex(s=>s.key==='sentence');else slideIndex.value=0}
  function moveQuestion(offset:number){const next=questionIndex.value+offset;if(next>=0&&next<questions.value.length)chooseQuestion(next)}
  function studySentence(id:string){const index=questions.value.findIndex(question=>question.id===id);if(index>=0){chooseQuestion(index);mobilePanel.value='questions'}}
  function moveSlide(offset:number){slideIndex.value=(slideIndex.value+offset+slides.value.length)%slides.value.length}
  async function generate(scope:AnswerGenerationScope='unit',module?:AnswerGenerationModule){
    if(!canGenerate.value||!unit.value||!workspace.value)return
    const id=workspace.value.exam.id,selected=unit.value.id,current=['question','sentence'].includes(scope)?question.value?.id:undefined
    busy.value=true;error.value='';notice.value=''
    try{const run=await answersApi.generate(id,selected,scope,current,module);if(workspace.value.exam.id===id){workspace.value.runs=[run,...workspace.value.runs];trackedRunId.value=run.id;progressOpen.value=true;notice.value='更新已开始，可在进度弹窗中实时查看。'}}catch(issue){error.value=(issue as Error).message}finally{busy.value=false}
  }
  async function poll(){
    const run=activeRun.value;if(!run||polling)return
    const version=sequence;polling=true
    try{const updated=await answersApi.run(run.exam_id,run.id);if(version!==sequence||workspace.value?.exam.id!==run.exam_id)return;workspace.value.runs=workspace.value.runs.map(r=>r.id===updated.id?updated:r);if(!['queued','running'].includes(updated.status)){await load();if(workspace.value?.exam.id!==run.exam_id)return;notice.value=updated.status==='completed'?'答案已生成并保存。':updated.status==='partial'?'部分题型已生成并保存，失败项可在进度弹窗中重试。':updated.status==='cancelled'?'已停止生成。':'';if(updated.error)error.value=updated.error}}
    catch(issue){if(version===sequence)error.value=(issue as Error).message}finally{polling=false}
  }
  async function generateBatch(selections:AnswerGenerationSelection[]){
    if(!canGenerateSelection.value||!workspace.value||!selections.length)return
    const id=workspace.value.exam.id;busy.value=true;error.value='';notice.value=''
    try{const run=await answersApi.batch(id,selections);if(workspace.value?.exam.id===id){workspace.value.runs=[run,...workspace.value.runs];trackedRunId.value=run.id;progressOpen.value=true;notice.value='所选内容已加入生成任务。'}}catch(issue){error.value=(issue as Error).message}finally{busy.value=false}
  }
  async function retryRun(unitIds?:string[]){
    const run=trackedRun.value||lastRun.value;if(!run||!canGenerateSelection.value||!workspace.value)return
    if(run.scope!=='batch'&&run.scope!=='choices'&&!unitIds?.length){
      busy.value=true;error.value='';notice.value=''
      try{const next=await answersApi.generate(run.exam_id,run.unit_id,run.scope,run.question_id||undefined,run.module||undefined);if(workspace.value?.exam.id===run.exam_id){workspace.value.runs=[next,...workspace.value.runs];trackedRunId.value=next.id;progressOpen.value=true;notice.value='已重新发起生成任务。'}}catch(issue){error.value=(issue as Error).message}finally{busy.value=false}
      return
    }
    const selections=retrySelectionsForRun(run,unitIds)
    if(selections.length)await generateBatch(selections)
  }
  function openProgress(runId?:string){
    const targetId=runId||activeRun.value?.id||trackedRun.value?.id||null
    if(!targetId)return
    trackedRunId.value=targetId
    progressOpen.value=true
  }
  function closeProgress(){progressOpen.value=false}
  async function cancel(){const run=activeRun.value;if(!run)return;try{const updated=await answersApi.cancel(run.exam_id,run.id);if(workspace.value?.exam.id===run.exam_id)workspace.value.runs=workspace.value.runs.map(r=>r.id===run.id?updated:r)}catch(issue){error.value=(issue as Error).message}}
  async function loadSettings(){settingsError.value='';try{settings.value=await answersApi.settings()}catch(issue){showError('读取模型设置失败',(issue as Error).message)}}
  async function openSettings(){settingsError.value='';settingsNotice.value='';settingsOpen.value=true;await loadSettings()}
  async function testSettings(){
    if(!settings.value||testingSettings.value)return
    testingSettings.value=true;settingsError.value='';settingsNotice.value=''
    try{
      const res=await answersApi.testSettings()
      if(res.connected) showSuccess('模型连接测试通过',res.message)
      else showWarn('模型连接测试异常',res.message)
    }catch(issue){showError('测试模型连接失败',(issue as Error).message)}finally{testingSettings.value=false}
  }
  function locate(value:Evidence){highlight.value=value;mobilePanel.value='material'}
  function dismissStaleNotice(){if(workspace.value&&unit.value)dismissedStaleKeys.value={...dismissedStaleKeys.value,[`${workspace.value.exam.id}:${unit.value.id}`]:true}}
  function openOverrideAnswers(){if(!workspace.value)return;void router.push({path:`/override/${workspace.value.exam.id}`,query:{tab:'answers',...(unit.value?{unit:unit.value.id}:{})}})}
  function stop(){if(timer)clearInterval(timer);timer=undefined;controller?.abort();sequence++}
  onActivated(()=>{stop();timer=setInterval(poll,1000);void load();void loadSettings()})
  onDeactivated(()=>{stop();settingsOpen.value=false;progressOpen.value=false})
  onUnmounted(stop)
  watch(()=>route.params.examId,()=>{workspace.value=null;unitId.value='';questionIndex.value=0;slideIndex.value=0;highlight.value=null;progressOpen.value=false;trackedRunId.value=null;void load()},{immediate:true})
  watch(()=>questions.value.length,()=>{if(questionIndex.value>=questions.value.length)questionIndex.value=0})
  watch(error,msg=>{if(!msg)return;showError('操作提示',msg);error.value=''})
  watch(notice,msg=>{if(!msg)return;showSuccess('操作完成',msg);notice.value=''})
  void loadSettings()
  return {workspace,exams,units,unit,unitIndex,document,result,content,questions,question,questionIndex,answer,sentence,slides,slideIndex,loading,busy,error,notice,activeRun,trackedRun,lastRun,canGenerate,canGenerateQuestion,coverage,canGenerateSelection,staleNoticeVisible,settingsOpen,progressOpen,settings,testingSettings,settingsNotice,settingsError,highlight,mobilePanel,load,chooseUnit,moveUnit,chooseQuestion,moveQuestion,studySentence,moveSlide,generate,generateBatch,retryRun,openProgress,closeProgress,cancel,openSettings,testSettings,locate,dismissStaleNotice,openOverrideAnswers,back:()=>router.push('/'),switchExam:(id:string)=>router.push(`/answers/${id}`)}
}
export type AnswersState=ReturnType<typeof useAnswersPage>
