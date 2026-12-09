import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const baseline=process.argv.includes('--baseline'),out=resolve('output/workbench-qa/answer-heading-20261014')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[],results=[]
page.on('pageerror',error=>errors.push(error.message))
try {
 await page.goto('http://127.0.0.1:8765/#/answers/cet4-2025-06-1',{waitUntil:'networkidle'})
 const data=await (await page.request.get('http://127.0.0.1:8765/api/exams/cet4-2025-06-1/answers')).json()
 const answers=data.documents.reading_a.result.answers
 for(const viewport of [{width:1440,height:900},{width:2560,height:1440},{width:375,height:812}]) {
  await page.setViewportSize(viewport)
  for(const answer of answers) {
   await page.getByRole('button',{name:`查看第 ${answer.number} 题`,exact:true}).click()
   const result=await page.locator('.answer-carousel-slide[aria-hidden="false"] .answer-result-heading').evaluate(el=>{
    const title=el.querySelector('h3'),meaning=el.querySelector('.answer-context-meaning'),pane=el.getBoundingClientRect(),word=title.getBoundingClientRect(),definition=meaning.getBoundingClientRect()
    return {word:title.textContent,width:word.width,height:word.height,lineHeight:parseFloat(getComputedStyle(title).lineHeight),meaning:meaning.textContent,meaningBelow:definition.top>=word.bottom,headingWidth:pane.width,scrollWidth:el.scrollWidth,clientWidth:el.clientWidth}
   })
   results.push({viewport,number:answer.number,...result})
   if(!baseline) {
    assert.equal(result.word,answer.word,'The original answer word remains unchanged')
    assert.equal(result.meaning,answer.meaning_in_context_zh,'The full saved explanation remains unchanged')
    assert(result.height<=result.lineHeight+1,`Question ${answer.number} at ${viewport.width}px must not stack its word vertically`)
    assert(result.meaningBelow,'The definition must be below the word')
    assert(result.scrollWidth<=result.clientWidth+1,'The answer heading must not overflow horizontally')
   }
   if(answer.word==='previously')await page.screenshot({path:resolve(out,`${baseline?'before':'after'}-${viewport.width}.png`),animations:'disabled'})
  }
 }
 assert.equal(errors.length,0,'No browser runtime errors')
 await writeFile(resolve(out,`${baseline?'before':'after'}-report.json`),JSON.stringify({passed:true,baseline,results,errors},null,2))
 console.log(JSON.stringify({baseline,questions:results.length,verticalWords:results.filter(r=>r.height>r.lineHeight+1).map(r=>({number:r.number,width:r.viewport.width,word:r.word}))}))
} finally {await browser.close()}
