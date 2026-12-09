import { computed } from 'vue'
import type { AnswerContent, AnswerMaterial, SentenceAnalysis } from '../../../../api/answer-types'

export function useAnswerReference(props:{unit:AnswerMaterial;content:AnswerContent}){
 function segments(text:string,sentences:SentenceAnalysis[]){
  const pieces:{text:string;id?:string;number?:number}[]=[]
  let cursor=0
  for(const sentence of sentences){
   if(!sentence.sentence_en)continue
   const start=text.indexOf(sentence.sentence_en,cursor)
   if(start<0)continue
   if(start>cursor)pieces.push({text:text.slice(cursor,start)})
   pieces.push({text:sentence.sentence_en,id:sentence.sentence_id,number:(props.content.sentence_analysis||[]).findIndex(item=>item.sentence_id===sentence.sentence_id)+1})
   cursor=start+sentence.sentence_en.length
  }
  if(cursor<text.length)pieces.push({text:text.slice(cursor)})
  return pieces
 }
 const paragraphs=computed(()=>props.unit.part==='writing'?(props.content.sample_essay?.paragraphs||[]).map((paragraph,index)=>({
  id:paragraph.paragraph_id,number:index+1,chinese:paragraph.translation_zh,
  segments:segments(paragraph.text_en,(props.content.sentence_analysis||[]).filter(sentence=>sentence.paragraph_id===paragraph.paragraph_id))
 })):(props.content.reference_translation||[]).map(paragraph=>({
  id:String(paragraph.paragraph_index),number:paragraph.paragraph_index+1,
  chinese:props.unit.paragraphs.find(source=>source.index===paragraph.paragraph_index)?.text||'',
  segments:segments(paragraph.text_en,(props.content.sentence_analysis||[]).filter(sentence=>sentence.paragraph_index===paragraph.paragraph_index))
 })))
 return {paragraphs}
}
