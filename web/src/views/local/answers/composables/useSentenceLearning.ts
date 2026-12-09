import { computed, ref } from 'vue'
import type {AnswerContent,AnswerMaterial,SentenceAnalysis} from '../../../../api/answer-types'

export function useSentenceLearning(props:{unit:AnswerMaterial;content:AnswerContent;sentence:SentenceAnalysis|null}){
 const allWords=ref(false)
 const sentenceNumber=computed(()=>(props.content.sentence_analysis||[]).findIndex(sentence=>sentence.sentence_id===props.sentence?.sentence_id)+1)
 const originalChinese=computed(()=>(props.sentence?.source_sentence_ids||[]).map(id=>props.unit.source_sentences?.find(sentence=>sentence.id===id)?.text||'').join(''))
 const words=computed(()=>allWords.value?props.content.vocabulary||[]:(props.content.vocabulary||[]).filter(word=>!!word.id&&props.sentence?.vocabulary_ids?.includes(word.id)))
 const labels=computed<[string,string]>(()=>[props.unit.part==='translation'?'翻译解析':'表达解析',allWords.value?'全文词汇':'本句词汇'])
 return {allWords,sentenceNumber,originalChinese,words,labels}
}
