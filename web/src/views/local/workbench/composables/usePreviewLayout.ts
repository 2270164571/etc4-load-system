import type { PreviewLayoutBlock,PreviewOption } from '../../../../api/types'

export function wordRows(items:PreviewOption[]){
  const rows:PreviewOption[][]=[]
  for(let index=0;index<items.length;index+=3)rows.push(items.slice(index,index+3))
  return rows
}

export function questionRows(block:Extract<PreviewLayoutBlock,{kind:'question'}>){
  const rows=block.options.map(option=>`${option.label}) ${option.content}`)
  if(block.text.trim())rows.unshift(block.text)
  return rows.length?rows:['']
}

export function blankSegments(text:string){
  const value=text.replace(/<\s*u\s*>\s*(?:__\s*)?(\d{1,2})(?:\s*__)?\s*<\s*\/\s*u\s*>/gi,'__$1__').replace(/<\/?\s*u\s*>/gi,'')
  const result:{text:string;blank:boolean}[]=[]
  let start=0
  for(const match of value.matchAll(/__(\d{1,2})__/g)){
    result.push({text:value.slice(start,match.index),blank:false},{text:match[1]!,blank:true})
    start=match.index!+match[0].length
  }
  result.push({text:value.slice(start),blank:false})
  return result
}
