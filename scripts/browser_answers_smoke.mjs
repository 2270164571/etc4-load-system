import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base='http://127.0.0.1:8769',out=resolve('output/workbench-qa/answers'),key='cet4-2098-06-1'
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:900}}),checks=[],errors=[]
page.on('pageerror',error=>errors.push(error.message))
const check=(condition,message)=>{assert(condition,message);checks.push(message)}
const workspace=async()=>await(await page.request.get(`${base}/api/exams/${key}/answers`)).json()
async function unit(name){await page.getByRole('button',{name,exact:true}).click()}
async function beginGeneration(){const title=await page.locator('.answer-unit-buttons button.active').getAttribute('aria-label');await page.getByRole('button',{name:'重新生成答案',exact:true}).click();const dialog=page.getByRole('dialog',{name:'重新生成答案',exact:true});await dialog.getByRole('checkbox',{name:title,exact:true}).check();await dialog.getByRole('button',{name:'重新生成所选模块',exact:true}).click()}
async function generate(){await beginGeneration();await page.waitForFunction(()=>document.querySelector('.answers-statusbar').textContent.includes('答案已生成并保存'),{},{timeout:15000})}
async function setModel(model){const response=await page.request.get(base+'/api/answers/settings');await page.request.put(base+'/api/answers/settings',{data:{...await response.json(),model}})}
const fits=()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight)
try{
 await page.goto(base+'/#/answers/cet4-2025-06-1',{waitUntil:'networkidle'})
 await page.locator('.answer-source-paper').waitFor()
 check(await page.locator('.answer-unit-buttons button').count()===6,'Real paper exposes six material buttons')
 check(await page.locator('.answer-question-nav>div>button').count()===10,'Real word-bank article exposes all ten blanks')
 check(await fits(),'Desktop page stays inside the viewport')
 const bounds=await page.evaluate(()=>({left:document.querySelector('.answers-material-panel').getBoundingClientRect().right,right:document.querySelector('.answers-right').getBoundingClientRect().left,nested:!!document.querySelector('.answer-carousel-slide .answer-question-panel')}))
 check(bounds.left<bounds.right&&bounds.nested,'Article sits left; question belongs inside the explanation view on the right')
 await page.screenshot({path:resolve(out,'answers-layout-1440.png')})
 await page.getByRole('button',{name:'显示全部词库释义',exact:true}).click()
 check((await page.locator('.answer-carousel-caption').innerText()).includes('2 / 3'),'Carousel dot selects the requested answer page')
 await page.getByRole('button',{name:'下一页答案内容',exact:true}).click()
 check((await page.locator('.answer-carousel-caption').innerText()).includes('3 / 3'),'Carousel next button advances')
 await page.getByRole('button',{name:'下一页答案内容',exact:true}).focus();await page.keyboard.press('ArrowRight')
 check((await page.locator('.answer-carousel-caption').innerText()).includes('1 / 3'),'Keyboard navigation wraps the carousel')
 check(await page.locator('.answer-carousel-slide[aria-hidden="true"]').evaluateAll(slides=>slides.every(slide=>slide.inert)),'Hidden carousel pages cannot receive focus')
 await page.locator('#answers-exam').selectOption(key)
 await page.waitForFunction(()=>document.querySelector('.answers-page-title').textContent.includes('功能验证试卷'))
 await page.getByRole('button',{name:'模型设置',exact:true}).click()
 await page.getByLabel('模型名称',{exact:true}).fill('fixture-model')
 await page.getByRole('button',{name:'保存并测试连接',exact:true}).click()
 await page.getByText('模型连接正常，可以生成答案。',{exact:true}).waitFor()
 check(true,'Settings save and real HTTP model connection test succeed')
 await page.getByRole('button',{name:'关闭模型设置',exact:true}).click()
 await generate()
 check(await page.locator('.answer-result-label').first().innerText()==='A','Generation publishes the current answer')
 await page.getByRole('button',{name:'显示全部词库释义',exact:true}).click()
 check(await page.locator('.answer-carousel-slide[aria-hidden="false"] .answer-word-card').count()===3,'All word-bank choices including the unused one have definitions')
 await unit('段落匹配');await generate()
 check((await workspace()).documents.reading_b.result.answers.every(answer=>answer.paragraph_label==='A'),'Matching permits the same paragraph for multiple statements')
 await page.getByRole('button',{name:'定位原文',exact:true}).click()
 check(await page.locator('.answer-source-paper mark').count()===1,'Evidence action locates and highlights literal source text')
 await unit('仔细阅读 · 第 1 篇');await generate()
 await page.getByRole('button',{name:'显示全部选项释义',exact:true}).click()
 check(await page.locator('.answer-carousel-slide[aria-hidden="false"] .answer-option-card').count()===4,'Every reading option displays its translation and explanation')
 await page.getByRole('button',{name:'显示答案解析',exact:true}).click()
 await page.getByRole('button',{name:'查看第 47 题',exact:true}).click()
 check((await page.locator('.answer-question-stem').innerText()).includes('What benefits'),'Question buttons change the question and corresponding answer')
 await page.getByRole('button',{name:'生成本题解析',exact:true}).click()
 await page.waitForFunction(()=>document.querySelector('.answers-statusbar').textContent.includes('答案已生成并保存'),{},{timeout:15000})
 check((await workspace()).documents['reading_c-0'].result.passages[0].answers.length===2,'Single-question regeneration preserves other answers')
 await unit('翻译');await generate()
 check((await page.locator('.answer-carousel-slide[aria-hidden="false"]').innerText()).includes('20-30%'),'Reference translation is displayed with preserved numbers')
 await page.getByRole('button',{name:'显示逐句学习',exact:true}).click()
 check(await page.locator('.answer-carousel-slide[aria-hidden="false"] .answer-study-section').count()>0,'Sentence grammar explanations display')
 await page.getByRole('button',{name:'显示本句词汇',exact:true}).click()
 check(await page.locator('.answer-carousel-slide[aria-hidden="false"] .answer-word-card').count()>0,'Translation vocabulary definitions display')
 await unit('作文');await generate()
 check((await page.locator('.answer-reference-heading').innerText()).includes('词'),'Essay shows the program-counted word total')
 await page.getByRole('button',{name:'显示审题与思路',exact:true}).click()
 check(await page.locator('.answer-carousel-slide[aria-hidden="false"] .answer-outline-card').count()>0,'Writing outline displays paragraph purpose and points')
 check((await page.locator('.answer-carousel-slide[aria-hidden="false"]').innerText()).includes('20–60'),'Essay requirements and limits display')
 await unit('选词填空')
 const preserved=(await workspace()).documents.reading_a.created_at
 await setModel('offline-test');await beginGeneration()
 await page.locator('.answers-statusbar [role="alert"]').waitFor({timeout:15000})
 check((await page.locator('.answers-statusbar').innerText()).includes('HTTP 503'),'Model failure is clearly displayed')
 check((await workspace()).documents.reading_a.created_at===preserved,'Failed generation retains the saved answer')
 await setModel('slow-fixture');await beginGeneration()
 await page.getByRole('button',{name:'停止生成',exact:true}).waitFor()
 await page.getByRole('button',{name:'停止生成',exact:true}).click()
 await page.waitForFunction(()=>document.querySelector('.answers-statusbar').textContent.includes('已停止生成'),{},{timeout:15000})
 check((await workspace()).documents.reading_a.created_at===preserved,'Stopping generation retains the saved answer')
 await setModel('fixture-model')
 await unit('仔细阅读 · 第 1 篇')
 for(const viewport of [{width:1024,height:768},{width:375,height:812},{width:812,height:375}]){
  await page.setViewportSize(viewport)
  check(await fits(),'Workspace fits '+viewport.width+'px')
  if(viewport.width===375){await page.getByRole('button',{name:'文章与材料',exact:true}).click();check(await page.locator('.answers-material-panel').isVisible(),'Phone can switch to article and material controls');await page.getByRole('button',{name:'题目与答案',exact:true}).click()}
  if(viewport.width===812){check(await page.locator('.answer-carousel-viewport').evaluate(element=>element.clientHeight>=45),'Landscape keeps a readable answer viewport');await page.getByRole('button',{name:'文章与材料',exact:true}).click();check(await page.locator('.answer-material-scroll').evaluate(element=>element.clientHeight>=50),'Landscape keeps a readable material viewport');await page.getByRole('button',{name:'题目与答案',exact:true}).click()}
  await page.screenshot({path:resolve(out,`answers-${viewport.width}.png`)})
 }
 check(errors.length===0,'No browser runtime errors')
 await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:true,checks,errors},null,2))
 console.log(`Answer browser checks passed: ${checks.length}`)
}catch(error){await page.screenshot({path:resolve(out,'failure.png')});await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2));throw error}
finally{await browser.close()}
