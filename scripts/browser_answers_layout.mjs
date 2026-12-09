import assert from 'node:assert/strict'
import {mkdir, writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const baseline=process.argv.includes('--baseline')
const out=resolve('output/workbench-qa/answers-layout-20261014')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1920,height:1080}})
const errors=[],checks=[],measurements=[]
page.on('pageerror',error=>errors.push(error.message))
const check=(condition,label)=>{assert(condition,label);checks.push(label)}
const visible=()=>page.locator('.answer-carousel-slide[aria-hidden="false"]')
const measure=()=>page.evaluate(()=>{
 const bounds=selector=>{const r=document.querySelector(selector).getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height}}
 return {screen:{width:innerWidth,height:innerHeight},header:bounds('.answers-page-heading'),material:bounds('.answers-material-panel'),right:bounds('.answers-right'),question:bounds('.answer-question-panel'),answer:bounds('.answer-carousel-panel'),body:bounds('.answer-carousel-viewport'),font:getComputedStyle(document.querySelector('.answer-content')).fontSize,fits:document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight}
})

try {
 await page.goto('http://127.0.0.1:8765/#/answers/cet4-2025-06-1',{waitUntil:'networkidle'})
 await page.getByRole('button',{name:'仔细阅读 · 第 2 篇',exact:true}).click()
 await visible().locator('.answer-content').waitFor()
 for(const viewport of [{width:1920,height:1080},{width:2560,height:1440},{width:1440,height:900},{width:1024,height:768},{width:375,height:812},{width:812,height:375}]) {
  await page.setViewportSize(viewport)
  const result=await measure();measurements.push(result)
  await page.screenshot({path:resolve(out,`${baseline?'before':'after'}-${viewport.width}.png`),animations:'disabled'})
  if(baseline)continue
  check(result.fits,`${viewport.width}px has no page overflow`)
  check(result.body.height>=65,`${viewport.width}px keeps answer content readable`)
  const visibleAnswerHeight=Math.min(result.body.y+result.body.height,result.right.y+result.right.height)-Math.max(result.body.y,result.right.y)
  check(visibleAnswerHeight>=65,`${viewport.width}px shows the answer body inside the workspace`)
  if(viewport.width>=1024) {
   check(result.material.x+result.material.width<result.right.x,'Article remains left of question and answer')
   if(viewport.width>=1440)check(result.body.height/result.right.height>=0.68,`${viewport.width}px gives most right-panel height to answer content`)
  }
  const circles=await page.locator('.answer-unit-circle').evaluateAll(items=>items.map(item=>item.getBoundingClientRect().top))
  check(circles.length===6&&Math.max(...circles)-Math.min(...circles)<1,`${viewport.width}px keeps all six circles on one line`)
  if(await page.locator('.answer-question-body').isVisible()) {
   check(await page.locator('.answer-question-body').evaluate(el=>el.scrollHeight<=el.clientHeight+1&&el.scrollWidth<=el.clientWidth+1),`${viewport.width}px displays the full question without internal scrolling`)
  }
  if(viewport.height<500&&!baseline) {
   check(await page.locator('.answer-question-stem').isHidden(),'Short landscape screen folds the question by default')
   await page.getByRole('button',{name:'显示题目',exact:true}).click()
   check(await page.locator('.answer-question-stem').isVisible(),'Landscape can expand the question when needed')
   await page.getByRole('button',{name:'收起题目',exact:true}).click()
  }
 }
 if(!baseline) {
  await page.setViewportSize({width:1920,height:1080})
  if(await page.getByRole('button',{name:'显示题目',exact:true}).isVisible())await page.getByRole('button',{name:'显示题目',exact:true}).click()
  check(await page.locator('.answers-material-heading,.answer-unit-pagination,.answer-carousel-pagination').count()===0,'Duplicate material headings and footer controls are removed')
  const title=await page.locator('.answers-title-line').evaluate(element=>{const h=element.querySelector('h1').getBoundingClientRect(),p=element.querySelector('p').getBoundingClientRect();return p.left>=h.right&&p.bottom<=h.bottom+5})
  check(title,'Exam name sits beside the lower right of the page title')
  check(await page.getByRole('button',{name:'展开题目',exact:true}).count()===0,'Natural question height needs no extra expand control')
  await page.getByRole('button',{name:'收起题目',exact:true}).click()
  check(await page.locator('.answer-question-stem').isHidden(),'Collapse hides question content')
  await page.getByRole('button',{name:'显示题目',exact:true}).click()
  check(await page.locator('.answer-question-stem').isVisible(),'Question content can be restored')
  await page.getByRole('button',{name:'显示全部选项释义',exact:true}).click()
  check(await visible().locator('.answer-option-card').count()===4,'All four option explanations remain available')
  check(await page.locator('.answer-question-panel').isVisible(),'Option explanations keep the current question visible')
  check(await visible().locator('.answer-detail-carousel').count()===1,'Option explanations switch inside the question explanation container')
  check(await page.locator('.answer-mode-buttons').count()===0,'Supplementary content does not share the question navigation bar')
  await page.getByRole('button',{name:'专注看答案',exact:true}).click()
  check(await page.locator('.answers-material-panel').isHidden(),'Focus mode gives article space to the answer')
  check(await page.locator('.answers-right').evaluate(el=>el.clientWidth)>1700,'Focus mode expands the answer width')
  await page.getByRole('button',{name:'显示答案解析',exact:true}).click()
  await page.getByRole('button',{name:'显示本题解析',exact:true}).click()
  await visible().getByRole('button',{name:'定位原文 ↗',exact:true}).first().click()
  check(await page.locator('.answers-material-panel').isVisible(),'Locate evidence restores the article from focus mode')
  check(await page.locator('.answer-source-paper mark').count()>0,'Locate evidence still highlights the original text')
  await page.getByRole('button',{name:'专注看答案',exact:true}).click()
  await page.getByRole('button',{name:'作文',exact:true}).click()
  check(await visible().locator('.answer-reference-paragraph').count()>0,'Material switching works while focusing on the answer')
  await page.getByRole('button',{name:'恢复布局',exact:true}).click()
  check(await page.locator('.answers-material-panel').isVisible(),'Focus mode restores the two-column layout')
  await page.emulateMedia({reducedMotion:'reduce'})
  check(await page.locator('.answer-carousel-track').evaluate(el=>getComputedStyle(el).transitionDuration)==='0s','Reduced motion disables carousel animation')
  await page.getByRole('button',{name:'下一页答案内容',exact:true}).focus()
  await page.keyboard.press('ArrowRight')
  check((await page.locator('.answer-carousel-caption').innerText()).includes('2 / 3'),'Keyboard can still move through three answer views')
  await page.setViewportSize({width:375,height:812})
  await page.getByRole('button',{name:'文章与材料',exact:true}).click()
  check(await page.locator('.answer-material-scroll').evaluate(el=>el.clientHeight)>200,'Phone gives the article usable reading space')
  await page.getByRole('button',{name:'题目与答案',exact:true}).click()
  check(await visible().locator('.answer-content').isVisible(),'Phone can return to answers')
  await page.getByRole('button',{name:'选词填空',exact:true}).click()
  check(await page.getByText('根据左侧文章与词库选择合适的单词。',{exact:true}).count()===0,'Unnecessary word-bank instruction is removed')

  // Change only the response in this browser, preserving every saved exam file.
  await page.route('**/api/exams/cet4-2025-06-1/answers',async route=>{
   const response=await route.fetch(),data=await response.json()
   const question=data.units.find(unit=>unit.id==='reading_c-1').questions[0]
   question.text='Explain how the argument connects natural talent, persistent effort, and the examples given in the passage. '.repeat(14)
   for(const option of question.options)option.content+=' This longer option adds details about the author’s argument and supporting examples.'.repeat(5)
   await route.fulfill({response,json:data})
  })
  await page.reload({waitUntil:'networkidle'})
  await page.getByRole('button',{name:'仔细阅读 · 第 2 篇',exact:true}).click()
  for(const viewport of [{width:1920,height:1080},{width:1024,height:768},{width:375,height:812}]) {
   await page.setViewportSize(viewport)
   const questionBounds=await page.locator('.answer-question-panel').evaluate(el=>{
    const body=el.querySelector('.answer-question-body'),last=el.querySelector('.answer-question-options>div:last-child'),panel=el.getBoundingClientRect()
    return {height:panel.height,bodyHeight:body.clientHeight,bodyScroll:body.scrollHeight,bodyWidth:body.clientWidth,bodyScrollWidth:body.scrollWidth,overflow:getComputedStyle(body).overflowY,lastBottom:last.getBoundingClientRect().bottom,panelBottom:panel.bottom}
   })
   check(questionBounds.height>200,`${viewport.width}px lets long questions grow beyond the old height limit`)
   check(questionBounds.bodyScroll<=questionBounds.bodyHeight+1&&questionBounds.bodyScrollWidth<=questionBounds.bodyWidth+1&&questionBounds.overflow==='visible',`${viewport.width}px has no long-question internal scrolling or clipping`)
   check(questionBounds.lastBottom<=questionBounds.panelBottom,`${viewport.width}px includes the entire last option`)
   const position=await visible().evaluate(el=>({question:el.querySelector('.answer-question-panel').getBoundingClientRect().bottom,answer:el.querySelector('.answer-content').getBoundingClientRect().top}))
   check(position.question<=position.answer,`${viewport.width}px places the answer after the complete question inside its view`)
   await visible().locator('.answer-content').scrollIntoViewIfNeeded()
   check(await visible().evaluate(el=>el.scrollTop>0),`${viewport.width}px scrolls long questions and explanations in one view`)
   const reading=await measure()
   check(Math.min(reading.body.y+reading.body.height,reading.right.y+reading.right.height)-Math.max(reading.body.y,reading.right.y)>=65,`${viewport.width}px keeps the answer reachable after a very long question`)
   await page.screenshot({path:resolve(out,`long-question-${viewport.width}.png`),animations:'disabled'})
  }
  check(errors.length===0,'No browser runtime errors')
 }
 await writeFile(resolve(out,`${baseline?'before':'after'}-report.json`),JSON.stringify({passed:true,checks,measurements,errors},null,2))
 console.log(JSON.stringify({baseline,checks:checks.length,measurements},null,2))
} catch(error) {
 await page.screenshot({path:resolve(out,'failure.png')})
 await writeFile(resolve(out,'failure-report.json'),JSON.stringify({passed:false,checks,measurements,errors,error:String(error)},null,2))
 throw error
} finally {await browser.close()}
