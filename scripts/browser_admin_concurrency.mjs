// Candidate completion must not interrupt an unrelated in-progress manual edit.
// Run after browser_admin_smoke.mjs against the same isolated QA store.
import {writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base=process.env.ADMIN_QA_URL||'http://127.0.0.1:8766',key='cet4-2099-03-1'
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[]
page.on('pageerror',error=>errors.push(error.message));page.on('dialog',dialog=>dialog.accept())
let intercepted=false,candidateId='',sawConflict=false
page.on('response',response=>{if(response.url().endsWith(`/exams/${key}/draft`)&&response.status()===409)sawConflict=true})
try{
 await page.goto(base+'/#/admin',{waitUntil:'networkidle'})
 await page.locator(`[data-admin-exam="${key}"]`).getByRole('button',{name:/校对/}).click()
 const directions=page.getByLabel('作文 Markdown 正文',{exact:true});await directions.waitFor()
 const before=await directions.inputValue(),edited=before+' [识别完成期间的人工校对]',editedDirections=edited.split('## 作答要求\n\n').at(-1).trim()
 await page.route(`**/api/admin/exams/${key}/draft`,async route=>{
   if(intercepted){await route.continue();return}
   intercepted=true
   const body=route.request().postDataJSON()
   const response=await page.request.post(base+`/api/admin/exams/${key}/extract`,{data:{revision:body.revision,strategy:'pymupdf'}})
   if(response.status()!==202)throw new Error(await response.text())
   candidateId=(await response.json()).id
   let done=false
   for(let i=0;i<200;i++){const tasks=await (await page.request.get(base+'/api/admin/tasks')).json();const task=tasks.find(t=>t.id===candidateId);if(task?.status==='failed')throw new Error(task.error);if(task?.status==='completed'){done=true;break}await page.waitForTimeout(100)}
   if(!done)throw new Error('Candidate timed out')
   await route.continue()
 })
 const saved=page.waitForResponse(response=>response.url().endsWith(`/exams/${key}/draft`)&&response.status()===200)
 await directions.fill(edited);await saved
 await page.waitForFunction(()=>document.querySelector('.admin-save-status')?.textContent.includes('草稿已保存'))
 const detail=await (await page.request.get(base+`/api/admin/exams/${key}`)).json()
 if(!intercepted||!sawConflict||detail.candidate?.id!==candidateId||detail.draft.writing.directions!==editedDirections||await page.locator('.admin-inline-error').count()||errors.length)throw new Error('Concurrent candidate completion did not preserve the edited draft')
 await page.getByRole('button',{name:'返回列表',exact:true}).click()
 const collectionKey='cet6-2025-06-1'
 await page.locator(`[data-admin-exam="${collectionKey}"]`).getByRole('button',{name:/校对/}).click()
 const collection=await (await page.request.get(base+`/api/admin/exams/${collectionKey}`)).json()
 const start=collection.metadata.page_start
 await page.waitForFunction(start=>document.querySelector('.admin-source-column .pdf-page-jump input')?.value===String(start)&&document.querySelector('.admin-source-column .pdf-scroll')?.scrollTop>100,start)
 await page.waitForFunction(start=>{const image=document.querySelector(`.admin-source-column [data-page-number="${start}"] img`);return image?.complete&&image.naturalWidth>0},start)
 const jump=await page.locator('.admin-source-column .pdf-page-jump').boundingBox()
 if(!jump||jump.height<25)throw new Error('PDF page jump controls are clipped')
 await page.screenshot({path:resolve('output/admin-qa/admin-cet6-source.png')})
 await writeFile(resolve('output/admin-qa/concurrency-report.json'),JSON.stringify({passed:true,sawConflict,candidateId,collectionStartPage:start,errors},null,2),'utf8')
 console.log('PASS: candidate completion preserved and saved the in-progress manual correction')
}finally{await browser.close()}
