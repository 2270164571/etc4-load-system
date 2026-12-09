import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const out=resolve('output/workbench-qa/answers-matching'),base='http://127.0.0.1:8765',key='cet4-2025-06-1'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:900}}),checks=[],errors=[]
page.on('pageerror',error=>errors.push(error.message))
const check=(condition,label)=>{assert(condition,label);checks.push(label)}
const matching=()=>page.locator('.answer-carousel-slide[aria-hidden="false"] .answer-matching')
const fits=()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight)

try {
 const saved=await(await page.request.get(`${base}/api/exams/${key}/answers`)).json()
 await page.goto(`${base}/#/answers/${key}`,{waitUntil:'networkidle'})
 await page.getByRole('button',{name:'段落匹配',exact:true}).click()
 check(await page.locator('.answer-carousel-slide').count()===2,'Matching has only explanation and all-paragraph translation views')
 check(await page.getByRole('button',{name:'显示材料译文',exact:true}).count()===0,'Matching removes the duplicate material translation view')
 for(const answer of saved.documents.reading_b.result.answers){
  await page.getByRole('button',{name:`查看第 ${answer.number} 题`,exact:true}).click()
  check((await matching().locator('.answer-matching-result').innerText()).includes(`${answer.paragraph_label} 段`),`Question ${answer.number} displays its saved matching paragraph`)
  check(await matching().getByRole('region',{name:'题目翻译',exact:true}).locator('p').innerText()===answer.statement_translation_zh,`Question ${answer.number} explicitly labels the exact question translation`)
  const evidence=matching().getByRole('region',{name:'原文定位与翻译',exact:true})
  check(await evidence.count()===answer.evidence.length,`Question ${answer.number} keeps all saved source evidence`)
  for(let i=0;i<answer.evidence.length;i++){
   check(await evidence.nth(i).locator('blockquote').innerText()===answer.evidence[i].quote,`Question ${answer.number} quotes original English without rewriting`)
   check(await evidence.nth(i).locator('.answer-matching-excerpt-translation p').innerText()===answer.evidence[i].translation_zh,`Question ${answer.number} groups the source translation with the original quote`)
  }
  check(await matching().getByRole('region',{name:'匹配依据',exact:true}).locator('p').innerText()===answer.explanation_zh,`Question ${answer.number} preserves the saved matching explanation`)
  const source=saved.units.find(unit=>unit.id==='reading_b').paragraphs.find(p=>p.label===answer.paragraph_label)
  const paragraph=saved.documents.reading_b.result.paragraph_analysis.find(p=>p.paragraph_index===source.index)
  check(await matching().getByRole('region',{name:'匹配段落翻译',exact:true}).locator('p').innerText()===paragraph.translation_zh,`Question ${answer.number} shows the full translation of its matched paragraph`)
 }
 await page.getByRole('button',{name:'查看第 36 题',exact:true}).click()
 const roles=await matching().evaluate(el=>{
  const question=el.querySelector('[aria-label="题目翻译"]'),source=el.querySelector('blockquote'),translation=el.querySelector('.answer-matching-excerpt-translation'),reason=el.querySelector('[aria-label="匹配依据"]'),paragraph=el.querySelector('[aria-label="匹配段落翻译"]')
  return {order:question.compareDocumentPosition(source)&Node.DOCUMENT_POSITION_FOLLOWING&&source.compareDocumentPosition(translation)&Node.DOCUMENT_POSITION_FOLLOWING&&translation.compareDocumentPosition(reason)&Node.DOCUMENT_POSITION_FOLLOWING&&reason.compareDocumentPosition(paragraph)&Node.DOCUMENT_POSITION_FOLLOWING,
   grouped:source.parentElement===translation.parentElement,
   chinese:[...el.querySelectorAll('.answer-matching-translation')].map(p=>getComputedStyle(p).backgroundColor),source:getComputedStyle(source.parentElement).backgroundColor,reason:getComputedStyle(reason).backgroundColor}
 })
 check(roles.order,'Reading order is question translation, bilingual source excerpt, matching reason, full paragraph translation')
 check(roles.grouped,'Original quote and its translation share a single evidence block')
 check(new Set(roles.chinese).size===1&&roles.chinese[0]!==roles.source,'Question and full-paragraph translations share one surface distinct from bilingual evidence')
 check(roles.reason==='rgba(0, 0, 0, 0)','Analysis uses plain text rather than an unrelated colored block')
 check(await matching().locator('.answer-result-label,.answer-evidence,.answer-paraphrase').count()===0,'Legacy decorative result and evidence cards are replaced in matching answers')
 const details=matching().locator('details').first()
 check(!await details.evaluate(el=>el.open),'Supplementary phrase comparisons start collapsed')
 await details.locator('summary').focus()
 await page.keyboard.press('Enter')
 check(await details.evaluate(el=>el.open),'Keyboard opens the labelled phrase comparison')
 check(await details.getByText('题目表述',{exact:true}).isVisible()&&await details.getByText('原文表述',{exact:true}).isVisible(),'Phrase comparisons name both sides instead of relying on arrows or colors')
 await page.keyboard.press('Enter')
 await page.getByRole('button',{name:'定位原文',exact:true}).first().click()
 check(await page.locator('.answer-source-paper mark').count()>0,'Source location still highlights literal original evidence')

 for(const viewport of [{width:1440,height:900},{width:1024,height:768},{width:375,height:812},{width:812,height:375}]){
  await page.setViewportSize(viewport)
  if(await page.getByRole('button',{name:'题目与答案',exact:true}).isVisible())await page.getByRole('button',{name:'题目与答案',exact:true}).click()
  await matching().evaluate(el=>el.closest('.answer-carousel-slide').scrollTop=0)
  check(await matching().isVisible(),`${viewport.width}px displays the matching explanation`)
  check(await fits(),`${viewport.width}px matching layout stays within the page`)
  check(await matching().evaluate(el=>el.scrollWidth<=el.clientWidth+1),`${viewport.width}px matching content wraps without horizontal overflow`)
  await page.screenshot({path:resolve(out,`matching-${viewport.width}.png`),animations:'disabled'})
  if(viewport.width===375){
   await matching().evaluate(el=>el.closest('.answer-carousel-slide').scrollTop=el.parentElement.offsetTop)
   await page.screenshot({path:resolve(out,'matching-content-375.png'),animations:'disabled'})
  }
 }
 await page.setViewportSize({width:375,height:812})
 await page.emulateMedia({reducedMotion:'reduce'})
 await page.getByRole('button',{name:'显示全部段落译文',exact:true}).click()
 await page.getByRole('button',{name:'显示答案解析',exact:true}).click()
 check(await matching().getByRole('heading',{name:'题目翻译',exact:true}).isVisible(),'Reduced-motion carousel returns to the labelled matching explanation')
 await page.getByRole('button',{name:'定位原文',exact:true}).first().click()
 check(await page.locator('.answers-material-panel').isVisible(),'Phone source-location action switches to the original material')
 await page.getByRole('button',{name:'题目与答案',exact:true}).click()

 // Override browser responses only to exercise incomplete and multiple-evidence states.
 let incomplete=false
 await page.route(`**/api/exams/${key}/answers`,async route=>{
  const response=await route.fetch(),data=await response.json(),answer=data.documents.reading_b.result.answers[0]
  if(incomplete){answer.paragraph_label=null;answer.evidence=[];answer.paraphrase_matches=[]}
  else {answer.evidence=[...answer.evidence,...answer.evidence];answer.distractors=[{paragraph_label:'A',reason_zh:'这里缺少题目要求的关键信息。'}]}
  await route.fulfill({response,json:data})
 })
 await page.reload({waitUntil:'networkidle'})
 await page.getByRole('button',{name:'段落匹配',exact:true}).click()
 check(await matching().getByRole('heading',{name:'原文翻译',exact:true}).count()===2,'Multiple evidence excerpts each have their own labelled Chinese translation')
 await matching().locator('summary').filter({hasText:'易混项辨析'}).click()
 check(await matching().getByText('这里缺少题目要求的关键信息。',{exact:false}).isVisible(),'Supplementary distractor explanation remains accessible')
 incomplete=true
 await page.reload({waitUntil:'networkidle'})
 await page.getByRole('button',{name:'段落匹配',exact:true}).click()
 check((await matching().locator('.answer-matching-result').innerText()).includes('待核对'),'Unresolved matches have an explicit pending label')
 check(await matching().locator('.answer-matching-missing').isVisible(),'Missing evidence has a clear text state')
 check(await matching().getByRole('button',{name:'定位原文',exact:true}).count()===0,'Unresolved answers do not offer a fabricated source location')
 check(await matching().getByRole('region',{name:'匹配段落翻译',exact:true}).count()===0,'Unresolved answers do not show an unrelated paragraph translation')
 check(errors.length===0,'Matching UI has no browser runtime errors')
 await writeFile(resolve(out,'report.json'),JSON.stringify({passed:true,checks,errors},null,2))
 console.log(`Matching answer checks passed: ${checks.length}`)
}catch(error){
 await page.screenshot({path:resolve(out,'failure.png'),animations:'disabled'})
 await writeFile(resolve(out,'report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2))
 throw error
}finally{await browser.close()}
