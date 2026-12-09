import {nextTick,ref,toRef,watch} from 'vue'
import type {AnswerWorkspace} from '../../../../api/answer-types'
import {useGenerationSelection} from './useGenerationSelection'

export function useGenerationDialog(props:{workspace:AnswerWorkspace|null;disabled:boolean;busy:boolean;resetKey:string}){
 const dialog=ref<HTMLDialogElement|null>(null),trigger=ref<HTMLButtonElement|null>(null)
 const selection=useGenerationSelection(toRef(props,'workspace'))
 async function open(){if(props.disabled)return;selection.clear();await nextTick();dialog.value?.showModal()}
 function close(){const wasOpen=dialog.value?.open;dialog.value?.close();selection.clear();if(wasOpen)trigger.value?.focus()}
 function backdrop(event:MouseEvent){const element=dialog.value;if(!element||event.target!==element)return;const rect=element.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)close()}
 watch(()=>props.resetKey,()=>close())
 watch(()=>props.busy,value=>{if(value&&dialog.value?.open)close()})
 return {...selection,dialog,trigger,open,close,backdrop}
}
