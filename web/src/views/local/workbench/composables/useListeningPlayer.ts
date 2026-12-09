import { computed, nextTick, onDeactivated, onUnmounted, ref, watch } from 'vue'
import type { Exam } from '../../../../api/types'

import { readStorageText, writeListeningProgress, writeStorageText } from '../../../../utils/storage'

const speeds=[0.5,0.75,1,1.25,1.5,1.75,2]
export function formatAudioTime(seconds:number){
  const value=Math.max(0,Math.floor(Number.isFinite(seconds)?seconds:0))
  return `${Math.floor(value/60).toString().padStart(2,'0')}:${(value%60).toString().padStart(2,'0')}`
}
function stored(key:string){return readStorageText(key)}
function store(key:string,value:string){writeStorageText(key,value)}

export function useListeningPlayer(getExams:()=>Exam[]){
  const dialog=ref<HTMLDialogElement|null>(null),audio=ref<HTMLAudioElement|null>(null)
  const activeId=ref(''),playing=ref(false),loading=ref(false),duration=ref(0),currentTime=ref(0),bufferedUntil=ref(0)
  const error=ref(''),notice=ref(''),pointA=ref<number|null>(null),pointB=ref<number|null>(null),loopEnabled=ref(false),repeat=ref(false)
  const savedRate=Number(stored('listening-rate')||1),savedVolume=Number(stored('listening-volume')||80)
  const rate=ref(speeds.includes(savedRate)?savedRate:1),volume=ref(Number.isFinite(savedVolume)?Math.max(0,Math.min(100,savedVolume)):80),muted=ref(false)
  const activeExam=computed(()=>getExams().find(exam=>exam.id===activeId.value)||null)
  const playlist=computed(()=>getExams().filter(exam=>exam.audio&&exam.level===activeExam.value?.level))
  const index=computed(()=>playlist.value.findIndex(exam=>exam.id===activeId.value))
  const hasPrevious=computed(()=>index.value>0),hasNext=computed(()=>index.value>=0&&index.value<playlist.value.length-1)
  const ready=computed(()=>duration.value>0&&!error.value)
  const segmentReady=computed(()=>pointA.value!==null&&pointB.value!==null)
  const segmentActive=computed(()=>segmentReady.value&&loopEnabled.value)
  const progressStyle=computed(()=>({backgroundImage:`linear-gradient(to right, var(--green) ${duration.value?currentTime.value/duration.value*100:0}%, #d9e3d3 ${duration.value?currentTime.value/duration.value*100:0}%, #d9e3d3 ${duration.value?bufferedUntil.value/duration.value*100:0}%, var(--line) ${duration.value?bufferedUntil.value/duration.value*100:0}%)`}))
  let returnFocus:HTMLElement|null=null,lastSaved=-1,generation=0
  const progressKey=()=>`listening-progress:${activeId.value}:${activeExam.value?.audio?.size||0}`
  function savePosition(){if(activeId.value&&duration.value>0)writeListeningProgress(progressKey(),currentTime.value>=duration.value-1?0:currentTime.value)}
  function applySettings(){if(audio.value){audio.value.playbackRate=rate.value;audio.value.volume=volume.value/100;audio.value.muted=muted.value}}
  watch([rate,volume,muted],()=>{applySettings();store('listening-rate',String(rate.value));store('listening-volume',String(volume.value))})
  async function play(){
    const element=audio.value,version=generation
    if(!element||error.value)return
    if(segmentActive.value&&(element.currentTime<pointA.value!||element.currentTime>=pointB.value!))element.currentTime=pointA.value!
    try{await element.play()}catch(reason){
      if(version!==generation)return
      if((reason as DOMException).name==='AbortError')return
      if((reason as DOMException).name==='NotAllowedError'){notice.value='点击播放按钮开始收听';return}
      error.value='音频无法播放，请重试或下载后查看。'
    }
  }
  function togglePlay(){if(audio.value?.paused)void play();else audio.value?.pause()}
  async function choose(id:string,autoPlay=true){
    const exam=getExams().find(item=>item.id===id)
    if(!exam?.audio)return
    const version=++generation
    savePosition();audio.value?.pause()
    activeId.value=id;playing.value=false;duration.value=0;currentTime.value=0;bufferedUntil.value=0
    pointA.value=null;pointB.value=null;loopEnabled.value=false;error.value='';notice.value='';loading.value=true;lastSaved=-1
    await nextTick()
    if(version!==generation)return
    applySettings()
    if(autoPlay)void play()
  }
  async function open(exam:Exam){
    if(!exam.audio)return
    returnFocus=document.activeElement instanceof HTMLElement?document.activeElement:null
    await choose(exam.id)
    if(dialog.value&&activeId.value&&!dialog.value.open)dialog.value.showModal()
  }
  function stop(){
    ++generation;savePosition();audio.value?.pause();activeId.value='';playing.value=false;loading.value=false
    if(returnFocus?.isConnected)returnFocus.focus()
  }
  function close(){dialog.value?.close()}
  function metadata(){
    if(!audio.value)return
    duration.value=Number.isFinite(audio.value.duration)?audio.value.duration:0
    applySettings()
    const saved=Number(stored(progressKey())||0)
    if(saved>0&&saved<duration.value-1){audio.value.currentTime=saved;currentTime.value=saved;notice.value=`已续播至 ${formatAudioTime(saved)}`}
    updateBuffer()
  }
  function updateBuffer(){
    const element=audio.value
    if(element?.buffered.length)bufferedUntil.value=element.buffered.end(element.buffered.length-1)
  }
  function syncTime(){
    const element=audio.value
    if(!element)return
    if(segmentActive.value&&!element.paused&&element.currentTime>=pointB.value!)element.currentTime=pointA.value!
    currentTime.value=element.currentTime;updateBuffer()
    if(Math.floor(currentTime.value/5)!==lastSaved){lastSaved=Math.floor(currentTime.value/5);savePosition()}
  }
  function seek(value:number){
    if(!ready.value||!audio.value)return
    let target=Math.max(0,Math.min(duration.value,value))
    if(segmentActive.value)target=Math.max(pointA.value!,Math.min(pointB.value!-.02,target))
    audio.value.currentTime=target;currentTime.value=target;savePosition()
  }
  function seekInput(event:Event){seek(Number((event.target as HTMLInputElement).value))}
  function setVolume(event:Event){volume.value=Number((event.target as HTMLInputElement).value);if(volume.value>0)muted.value=false}
  function markA(){pointA.value=currentTime.value;pointB.value=null;loopEnabled.value=false;notice.value='起点已设置，播放到终点后点击“设为 B 点”'}
  function markB(){
    if(pointA.value===null){notice.value='请先设置 A 点';return}
    if(currentTime.value<pointA.value+.5){notice.value='B 点需在 A 点之后至少半秒';return}
    pointB.value=currentTime.value;loopEnabled.value=true;notice.value='已开启 A–B 循环'
    seek(pointA.value)
  }
  function clearSegment(){pointA.value=null;pointB.value=null;loopEnabled.value=false;notice.value='已清除片段循环'}
  function adjacent(offset:number){const exam=playlist.value[index.value+offset];if(exam)void choose(exam.id)}
  function ended(){
    playing.value=false
    if(segmentActive.value){seek(pointA.value!);void play()}
    else{currentTime.value=duration.value;savePosition()}
  }
  function failed(){loading.value=false;playing.value=false;error.value='音频加载失败，请检查文件或重试。'}
  function retry(){error.value='';loading.value=true;audio.value?.load();void play()}
  function keydown(event:KeyboardEvent){
    const target=event.target as HTMLElement
    if(event.altKey||event.ctrlKey||event.metaKey||target.closest('input,select,textarea,[contenteditable="true"]'))return
    const key=event.key.toLowerCase()
    if(key==='k'||(event.code==='Space'&&!target.closest('button,a'))){event.preventDefault();togglePlay()}
    else if(key==='arrowleft'||key==='arrowright'){event.preventDefault();seek(currentTime.value+(key==='arrowleft'?-10:10))}
    else if(key==='m'){event.preventDefault();muted.value=!muted.value}
  }
  function backdrop(event:MouseEvent){const element=dialog.value;if(!element||event.target!==element)return;const rect=element.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)close()}
  onUnmounted(()=>{savePosition();audio.value?.pause();++generation})
  onDeactivated(()=>{close();stop()})
  return {dialog,audio,activeExam,playlist,playing,loading,duration,currentTime,error,notice,pointA,pointB,loopEnabled,repeat,rate,volume,muted,speeds,ready,segmentReady,segmentActive,hasPrevious,hasNext,progressStyle,open,choose,stop,close,play,togglePlay,metadata,updateBuffer,syncTime,seek,seekInput,setVolume,markA,markB,clearSegment,adjacent,ended,failed,retry,keydown,backdrop,savePosition}
}
