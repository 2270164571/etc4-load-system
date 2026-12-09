import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base='http://127.0.0.1:8765',key='cet4-2025-06-1',out=resolve('output/workbench-qa/answers-study')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:900}}),checks=[],errors=[]
page.on('pageerror',error=>errors.push(error.message))
const check=(ok,label)=>{assert(ok,label);checks.push(label)}
const active=()=>page.locator('.answer-carousel-slide[aria-hidden="false"]')
const detail=()=>active().locator('.answer-detail-carousel')
const detailPage=()=>detail().locator('.answer-detail-slide[aria-hidden="false"]')
const mobileAnswers=async()=>{const button=page.getByRole('button',{name:'题目与答案',exact:true});if(await button.isVisible())await button.click()}
try {
 const workspace=await(await page.request.get(`${base}/api/exams/${key}/answers`)).json()
 await page.goto(`${base}/#/answers/${key}`,{waitUntil:'networkidle'})
 await page.emulateMedia({reducedMotion:'reduce'})
 for(const [part,name,count] of [['translation','翻译',2],['writing','作文',3]]){
  const content=workspace.documents[part].result,unit=workspace.units.find(item=>item.id===part),sentences=content.sentence_analysis
  await page.getByRole('button',{name,exact:true}).click()
  check(await page.locator('.answer-carousel-slide').count()===count,`${part} exposes ${count} whole-document views`)
  check(await page.locator('.answer-carousel-toolbar').getByRole('button',{name:'显示重点词汇',exact:true}).count()===0,`${part} removes vocabulary from the outer carousel`)
  check(await active().locator('.answer-question-panel').count()===0,`${part} reference view does not display sentence controls`)
  const paragraphs=part==='writing'?content.sample_essay.paragraphs:content.reference_translation
  for(let i=0;i<paragraphs.length;i++){
   const block=active().locator('.answer-reference-paragraph').nth(i)
   check(await block.locator('.answer-reference-english').textContent()===(paragraphs[i].text_en),`${part} paragraph ${i+1} retains its exact English including sentence boundaries`)
   check(await block.locator('.answer-bilingual-chinese').innerText()===(part==='writing'?paragraphs[i].translation_zh:unit.paragraphs.find(p=>p.index===paragraphs[i].paragraph_index).text),`${part} paragraph ${i+1} pairs the correct Chinese text`)
  }
  const last=sentences.length
  await active().getByRole('button',{name:`学习第 ${last} 句`,exact:true}).click()
  check((await page.locator('.answer-view-title').innerText())==='逐句学习',`${part} clicking an English sentence opens sentence learning`)
  check(await active().getByRole('button',{name:`查看第 ${last} 句`,exact:true}).getAttribute('aria-pressed')==='true',`${part} reference jump selects the correct sentence number`)
  check(await page.evaluate(()=>!document.activeElement.closest('[inert]')),`${part} reference jump moves focus out of the hidden reference view`)
  for(let i=0;i<sentences.length;i++){
   const sentence=sentences[i]
   await active().getByRole('button',{name:`查看第 ${i+1} 句`,exact:true}).click()
   check((await detail().locator('.answer-detail-caption').innerText()).includes('1 / 2'),`${part} sentence ${i+1} opens its analysis first`)
   check(await active().locator('.answer-bilingual-english').innerText()===sentence.sentence_en,`${part} sentence ${i+1} displays its exact reference sentence`)
   const chinese=part==='translation'?(sentence.source_sentence_ids||[]).map(id=>unit.source_sentences.find(s=>s.id===id).text).join(''):sentence.translation_zh
   check(await active().locator('.answer-bilingual-chinese').innerText()===chinese,`${part} sentence ${i+1} displays the corresponding Chinese text in the same block`)
   check(await active().locator('.answer-question-body').count()===0,`${part} sentence ${i+1} avoids repeating the sentence above its bilingual block`)
   if(i===0){
    const expected=part==='translation'?['信息对应','句式组织','关键表达']:['本句作用','句式结构','表达用法']
    check(JSON.stringify(await detailPage().locator('.answer-study-section>h4').allTextContents())===JSON.stringify(expected),`${part} analysis follows its teaching sequence`)
   }
   await detail().getByRole('button',{name:'显示本句词汇',exact:true}).click()
   const words=content.vocabulary.filter(word=>sentence.vocabulary_ids?.includes(word.id))
   check(JSON.stringify(await detailPage().locator('.answer-study-word header>h4').allTextContents())===JSON.stringify(words.map(word=>word.term_en||word.word)),`${part} sentence ${i+1} filters vocabulary by its saved associations`)
  }
  await detailPage().getByRole('button',{name:'查看全文词汇',exact:true}).click()
  check(await detailPage().locator('.answer-study-word').count()===content.vocabulary.length,`${part} full-vocabulary scope preserves every saved entry`)
  check((await detail().locator('.answer-detail-toolbar>h3').innerText()).includes('全文词汇'),`${part} vocabulary title agrees with the selected scope`)
  await detail().getByRole('button',{name:'下一页本句内容',exact:true}).focus()
  await page.keyboard.press('ArrowRight')
  check((await detail().locator('.answer-detail-caption').innerText()).includes('1 / 2')&&(await page.locator('.answer-view-title').innerText())==='逐句学习',`${part} inner keyboard navigation preserves the outer view`)
  await page.getByRole('button',{name:part==='writing'?'显示参考范文':'显示参考译文',exact:true}).click()
  await active().getByRole('button',{name:`学习第 ${last} 句`,exact:true}).click()
  check((await detail().locator('.answer-detail-caption').innerText()).includes('1 / 2'),`${part} reopening the same sentence resets its inner page`)
  await detail().getByRole('button',{name:'显示本句词汇',exact:true}).click()
  check(await detailPage().getByRole('button',{name:'仅看本句词汇',exact:true}).getAttribute('aria-pressed')==='true',`${part} reopening a sentence resets vocabulary scope`)
  await active().getByRole('button',{name:'查看第 1 句',exact:true}).click()
  const colours=await active().evaluate(el=>({pair:getComputedStyle(el.querySelector('.answer-bilingual')).backgroundColor,source:getComputedStyle(el).getPropertyValue('--answer-source-surface').trim()}))
  check(colours.pair==='rgb(237, 243, 232)'&&colours.source==='#edf3e8',`${part} bilingual content uses the shared source/reference surface`)
  for(const viewport of [{width:1440,height:900},{width:375,height:812},{width:812,height:375}]){
   await page.setViewportSize(viewport);await mobileAnswers()
   check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight),`${part} ${viewport.width}px keeps the page within the screen`)
   check(await active().locator('.answer-sentence-learning').evaluate(el=>el.scrollWidth<=el.clientWidth+1),`${part} ${viewport.width}px wraps paired text and analysis`)
   await active().evaluate(el=>el.scrollTop=0)
   await page.screenshot({path:resolve(out,`${part}-sentence-${viewport.width}.png`),animations:'disabled'})
  }
  await page.setViewportSize({width:1440,height:900})
  if(part==='writing'){
   await page.getByRole('button',{name:'显示审题与思路',exact:true}).click()
   check(JSON.stringify(await active().locator('.answer-study-section>h3').allTextContents())===JSON.stringify(['题目要求','中心观点','段落安排']),'Writing guidance orders task requirements, central view, and paragraph outline')
   check(await active().getByRole('region',{name:'题目要求',exact:true}).locator('.answer-study-translation').innerText()===content.task_analysis.prompt_translation_zh,'Writing guidance retains the complete task translation')
   check(await active().getByRole('region',{name:'中心观点',exact:true}).locator('p').innerText()===content.writing_plan.central_view_zh,'Writing guidance retains the central argument')
   check(await active().locator('.answer-outline-card').count()===content.writing_plan.paragraph_outline.length,'Writing guidance retains every paragraph outline')
   check((await active().locator('.answer-study-requirement').innerText()).includes('120–180'),'Writing guidance keeps the original word limit')
   check(await active().locator('.answer-question-panel').count()===0,'Writing guidance does not include sentence switching')
   await page.screenshot({path:resolve(out,'writing-guide-1440.png'),animations:'disabled'})
  }
 }
 // Browser-only incomplete data states leave the saved answer files unchanged.
 let mode='unlinked'
 await page.route(`**/api/exams/${key}/answers`,async route=>{
  const response=await route.fetch(),data=await response.json(),content=data.documents.translation.result
  if(mode==='unlinked')content.sentence_analysis[0].vocabulary_ids=[]
  if(mode==='missing')content.sentence_analysis=[]
  if(mode==='partial')content.sentence_analysis[0].sentence_en='Sentence analysis text is unavailable in the reference.'
  if(mode==='empty')data.documents.translation=null
  await route.fulfill({response,json:data})
 })
 await page.reload({waitUntil:'networkidle'})
 await page.getByRole('button',{name:'翻译',exact:true}).click()
 await page.getByRole('button',{name:'显示逐句学习',exact:true}).click()
 await detail().getByRole('button',{name:'显示本句词汇',exact:true}).click()
 check(await detailPage().locator('.answer-study-word').count()===0,'Unlinked sentences do not misrepresent the full vocabulary as sentence-specific')
 check((await detailPage().innerText()).includes('本句尚未关联词汇'),'Missing sentence vocabulary has a clear recovery message')
 await detailPage().getByRole('button',{name:'查看全文词汇',exact:true}).click()
 check(await detailPage().locator('.answer-study-word').count()>0,'Full vocabulary is still available when sentence associations are missing')
 mode='missing';await page.reload({waitUntil:'networkidle'})
 await page.getByRole('button',{name:'翻译',exact:true}).click()
 check(await active().locator('.answer-reference-english').textContent()===workspace.documents.translation.result.reference_translation[0].text_en,'Missing sentence metadata does not remove or change the full reference translation')
 await page.getByRole('button',{name:'显示逐句学习',exact:true}).click()
 check((await active().innerText()).includes('当前句子的解析尚未生成'),'Missing sentence analysis displays a clear empty state')
 mode='partial';await page.reload({waitUntil:'networkidle'})
 await page.getByRole('button',{name:'翻译',exact:true}).click()
 check(await active().locator('.answer-reference-english').textContent()===workspace.documents.translation.result.reference_translation[0].text_en,'Partially unmatched sentence metadata preserves every character of the reference')
 mode='empty';await page.reload({waitUntil:'networkidle'})
 await page.getByRole('button',{name:'翻译',exact:true}).click()
 check(await active().locator('.answer-empty').count()===1,'A module without saved answers keeps its generation entry point')
 check(errors.length===0,'Study modules have no browser runtime errors')
 await writeFile(resolve(out,'report.json'),JSON.stringify({passed:true,checks,errors},null,2))
 console.log(`Translation and writing study checks passed: ${checks.length}`)
}catch(error){await page.screenshot({path:resolve(out,'failure.png'),animations:'disabled'});await writeFile(resolve(out,'report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2));throw error}
finally{await browser.close()}
