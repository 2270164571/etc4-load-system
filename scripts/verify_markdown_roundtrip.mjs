import {readFile,writeFile,mkdir,readdir} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
const ts=(await import('../web/node_modules/typescript/lib/typescript.js')).default
const out=resolve('output/admin-markdown-qa/modules');await mkdir(out,{recursive:true})
for(const name of ['editor-data','markdown-model','markdown-reader','markdown-serialize','markdown-parse','markdown-cache']){
  const input=await readFile(resolve(`web/src/views/admin/exams/composables/${name}.ts`),'utf8')
  let code=ts.transpileModule(input,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
  code=code.replace(/from '(\.\/[^']+)'/g,"from '$1.mjs'")
  await writeFile(resolve(out,`${name}.mjs`),code,'utf8')
}
const {parseMarkdown}=await import(pathToFileURL(resolve(out,'markdown-parse.mjs')).href)
const {serializeMarkdown}=await import(pathToFileURL(resolve(out,'markdown-serialize.mjs')).href)
const {getPart,partNames}=await import(pathToFileURL(resolve(out,'editor-data.mjs')).href)
const {fingerprint,storeMarkdown,markdownCache,markdownIssues,reconcileMarkdown}=await import(pathToFileURL(resolve(out,'markdown-cache.mjs')).href)
const failures=[],checks=[];let papers=0,modules=0
for(const level of ['cet4','cet6'])for(const name of (await readdir(resolve(`output/${level}`))).filter(name=>name.endsWith('.exam.json'))){
  const data=JSON.parse(await readFile(resolve(`output/${level}`,name),'utf8'));papers++
  for(const part of Object.keys(partNames)){
    const value=getPart(data,part),text=serializeMarkdown(part,value),parsed=parseMarkdown(part,text,value,level);modules++
    try{assert.deepEqual(parsed.errors,[]);assert.deepEqual(parsed.value,value);for(const span of parsed.spans.filter(span=>!span.path.includes('.figures.')))assert.equal(text.slice(span.start,span.end),span.value,`Source mapping: ${span.path}`)}catch(error){failures.push({paper:name,part,errors:parsed.errors,error:error.message.slice(0,3500),markdown:text})}
  }
}
await writeFile(resolve(out,'../roundtrip-report.json'),JSON.stringify({papers,modules,failures},null,2),'utf8')
if(failures.length){console.log(JSON.stringify(failures.slice(0,8),null,2));throw new Error(`${failures.length} of ${modules} modules failed round-trip`)}
console.log(`PASS: ${papers} existing papers, ${modules} module round-trips preserved exactly`)
const writing={part_prefix:'Part I',part_title:'Writing',time_info:'(30 minutes)',directions:'“A student 😃” protects the environrnent.',figures:[{image_path:'output/assets/figure.png',description:'A chart',source_page:2,source_bbox:[10,20,30,40]}],provenance:{method:'source'}}
const source=serializeMarkdown('writing',writing).replace('## 作答要求\n\n','## 作答要求\n\n\n')
const corrected=structuredClone(writing);corrected.directions=corrected.directions.replace('environrnent','environment')
const reconciled=reconcileMarkdown('writing',{text:source,source:fingerprint(writing),errors:[]},corrected,'cet4')
assert.equal(reconciled.text,source.replace('environrnent','environment'));assert.deepEqual(parseMarkdown('writing',reconciled.text,corrected).value,corrected)
checks.push('Word replacement preserves editor formatting, Unicode text, images and source metadata')
const data={source_pdf:'source.pdf',writing,extraction:{existing:'metadata'}}
const malformed=source.replace('# 作文','# invalid'),invalid=parseMarkdown('writing',malformed,writing)
storeMarkdown(data,'writing',{text:malformed,source:fingerprint(writing),errors:invalid.errors})
assert.equal(markdownCache(data,'writing').text,malformed);assert.ok(markdownIssues(data).some(issue=>issue.line===1));assert.equal(data.extraction.existing,'metadata');assert.deepEqual(data.writing,writing)
checks.push('Incomplete Markdown is storable, produces line-based issues, and preserves the structured module')
data.writing=corrected;assert.deepEqual(markdownIssues(data),[])
checks.push('Old editor issues do not apply to newer structured content')
const duplicate=serializeMarkdown('writing',writing).replace('## 作答要求','## 作答要求\n\n## 作答要求')
assert.ok(parseMarkdown('writing',duplicate,writing).errors.some(issue=>issue.message.includes('重复')))
checks.push('Duplicate semantic headings are reported')
await writeFile(resolve(out,'../codec-checks.json'),JSON.stringify({checks,passed:true},null,2),'utf8')
console.log(`PASS: ${checks.length} Markdown persistence and mapping invariants`)
