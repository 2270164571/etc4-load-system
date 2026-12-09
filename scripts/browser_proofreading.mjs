// Run only against an isolated EXAM_ADMIN_ROOT; creates a synthetic unpublished exam.
import {readFile,writeFile,mkdir} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base=process.env.ADMIN_QA_URL||'http://127.0.0.1:8766',key='cet4-2097-04-1',folder=resolve('output/admin-proofreading-qa')
await mkdir(folder,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[],checks=[]
page.on('pageerror',error=>errors.push(error.message));page.on('dialog',dialog=>dialog.accept())
function check(condition,message){if(!condition)throw new Error(message);checks.push(message)}
async function json(response){if(!response.ok())throw new Error(`${response.status()}: ${await response.text()}`);return response.json()}
async function detail(){return json(await page.request.get(base+`/api/admin/exams/${key}`))}
async function latest(){return (await json(await page.request.get(base+`/api/admin/exams/${key}/proofreading`))).items[0]}
async function waitDone(){let run;for(let i=0;i<300;i++){run=await latest();if(!['queued','running'].includes(run.status))return run;await page.waitForTimeout(300)}throw new Error('Proofreading timed out')}
const text='The article discusses education and the environrnent in our community and the surrounding countryside. He bought a loaf of bred at the bakery. The students are inthe classroom.'
try{
 const uploaded=await json(await page.request.post(base+'/api/admin/sources?filename=proofreading-fixture.pdf',{data:await readFile(resolve(folder,'source.pdf')),headers:{'Content-Type':'application/pdf'}}))
 let record
 const existing=await page.request.get(base+`/api/admin/exams/${key}`)
 if(existing.ok())record=await existing.json()
 else record=await json(await page.request.post(base+'/api/admin/exams',{data:{source_id:uploaded.id,level:'cet4',year:2097,month:4,set_number:1,page_start:1,page_end:2}}))
 record=await json(await page.request.put(base+`/api/admin/exams/${key}/draft`,{data:{revision:record.revision,data:{source_pdf:record.metadata.source_pdf,writing:{directions:text,figures:[]}},reviewed_parts:[],omission_specs:[],decisions:{},note:'Synthetic proofreading QA'}}))
 await page.goto(base+'/#/admin',{waitUntil:'networkidle'})
 await page.locator(`[data-admin-exam="${key}"]`).getByRole('button',{name:/校对/}).click()
 await page.getByRole('button',{name:'文字检查',exact:true}).click()
 await page.getByRole('dialog',{name:'确认文字检查',exact:true}).getByRole('button',{name:'确认并开始检查',exact:true}).click()
 let run=await waitDone()
 check(run.status==='completed'&&run.mode==='context','Default character and semantic detection completed')
 await page.waitForFunction(()=>document.querySelectorAll('[data-proof-finding]').length>0)
 check((await detail()).draft.writing.directions===text,'Detection preserved the entire draft')
 const environment=page.locator('.proof-finding').filter({has:page.locator('.proof-replacement del',{hasText:'environrnent'})})
 await environment.getByRole('button',{name:/对照原卷/}).click()
 check(await page.locator('.admin-source-column .pdf-page-jump input').inputValue()==='2','Evidence opened physical PDF page two')
 await page.screenshot({path:resolve(folder,'proofreading-combined-1440.png')})
 const join=page.locator('.proof-finding').filter({has:page.locator('.proof-replacement del',{hasText:'inthe'})})
 await join.getByRole('button',{name:'暂待核对',exact:true}).click()
 let dialog=page.getByRole('dialog',{name:'核对文字疑点'})
 await dialog.getByLabel('核对说明').fill('稍后查看原图空格')
 await dialog.getByRole('button',{name:'确认处理',exact:true}).click();await dialog.waitFor({state:'hidden'})
 check((await latest()).findings.some(f=>f.original==='inthe'&&f.decision?.status==='deferred'),'Deferred decision retained original text')
 await environment.getByRole('button',{name:'采纳建议',exact:true}).click()
 dialog=page.getByRole('dialog',{name:'核对文字疑点'})
 await dialog.getByLabel('原卷核对页码').fill('2')
 await page.screenshot({path:resolve(folder,'proofreading-decision.png')})
 await dialog.getByRole('button',{name:'确认处理',exact:true}).click();await dialog.waitFor({state:'hidden'})
 record=await detail();check(record.draft.writing.directions===text.replace('environrnent','environment'),'Acceptance replaced only the exact original word')
 run=await latest();check(run.findings.every(f=>!f.stale),'Unrelated suggestions remained available after accepting one word')
 check(run.findings.filter(f=>f.decision?.status==='accepted').length===1,'Acceptance handled only one finding')
 check(record.published===null,'Review did not publish the synthetic draft')
 await page.getByRole('button',{name:'文字检查',exact:true}).click()
 await page.getByRole('dialog',{name:'确认文字检查',exact:true}).getByRole('button',{name:'确认并开始检查',exact:true}).click()
 run=await waitDone();check(run.status==='completed'&&run.findings.some(f=>f.original==='bred'&&f.kind==='semantic'),'Real local model detected a legally spelled contextual error')
 await page.waitForFunction(()=>Array.from(document.querySelectorAll('.proof-replacement del')).some(el=>el.textContent==='bred'))
 await page.screenshot({path:resolve(folder,'proofreading-context-1440.png')})
 const bread=page.locator('.proof-finding').filter({has:page.locator('.proof-replacement del',{hasText:'bred'})})
 const inthe=page.locator('.proof-finding').filter({has:page.locator('.proof-replacement del',{hasText:'inthe'})})
 if(await inthe.count()){
   await inthe.getByRole('button',{name:'原卷如此',exact:true}).click();dialog=page.getByRole('dialog',{name:'核对文字疑点'})
   await dialog.getByLabel('核对说明').fill('保留原卷字样，验证人工确认流程');await dialog.getByLabel('原卷核对页码').fill('2')
   await dialog.getByRole('button',{name:'确认处理',exact:true}).click();await dialog.waitFor({state:'hidden'})
   check((await detail()).draft.writing.directions.includes('inthe'),'Original-text confirmation preserved content')
 }
 await bread.getByRole('button',{name:'自行修改',exact:true}).click();dialog=page.getByRole('dialog',{name:'核对文字疑点'})
 await dialog.getByLabel('替换为').fill('bread');await dialog.getByLabel('原卷核对页码').fill('2');await dialog.getByLabel('核对说明').fill('核对原图为 bread')
 await dialog.getByRole('button',{name:'确认处理',exact:true}).click();await dialog.waitFor({state:'hidden'})
 record=await detail();check(record.draft.writing.directions.includes('loaf of bread')&&record.history.some(event=>event.action==='proofreading'),'Manual replacement saved an audited draft version')
 await page.getByRole('button',{name:'已处理',exact:true}).click()
 for(const width of [1024,780,390]){
   await page.setViewportSize({width,height:900});await page.waitForTimeout(250)
   if(width<=850&&await page.getByRole('button',{name:'返回编辑内容',exact:true}).isVisible())await page.getByRole('button',{name:'返回编辑内容',exact:true}).click()
   check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`No document overflow at ${width}px`)
   await page.screenshot({path:resolve(folder,`proofreading-${width}.png`)})
 }
 await page.setViewportSize({width:1440,height:900})
 await page.getByRole('tab',{name:'试卷校对',exact:true}).click()
 await page.getByRole('tab',{name:'正文',exact:true}).click()
 const directions=page.getByLabel('作文 Markdown 正文',{exact:true})
 const before=await directions.inputValue(),saved=page.waitForResponse(response=>response.url().endsWith(`/exams/${key}/draft`)&&response.request().method()==='PUT'&&response.status()===200)
 await directions.fill(before+' A new manual sentence.');await saved
 await page.getByRole('tab',{name:'文字检查结果',exact:true}).click()
 await page.getByRole('button',{name:'已失效',exact:true}).click()
 await page.waitForFunction(()=>document.querySelectorAll('.proof-finding--stale').length>0)
 check(await page.locator('.proof-finding-actions').count()===0,'Stale findings expose no replacement actions')
 check(errors.length===0,'No browser runtime errors')
 await writeFile(resolve(folder,'browser-report.json'),JSON.stringify({passed:true,checks,errors,semanticRun:run.id},null,2),'utf8')
 console.log(`PASS: ${checks.length} proofreading browser checks`)
}catch(error){await page.screenshot({path:resolve(folder,'proofreading-failure.png')});await writeFile(resolve(folder,'browser-report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2),'utf8');throw error}
finally{await browser.close()}
