// Run against markdown_qa_server.py only; all edits belong to its temporary fixture.
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base=process.env.ADMIN_QA_URL||'http://127.0.0.1:8771',key='cet4-2098-06-1',out=resolve('output/admin-proofreading-actions-qa')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:1000}}),checks=[],errors=[]
page.on('pageerror',error=>errors.push(error.message))
function check(condition,message){if(!condition)throw new Error(message);checks.push(message)}
async function json(response){if(!response.ok())throw new Error(`${response.status()}: ${await response.text()}`);return response.json()}
const detail=()=>page.request.get(`${base}/api/admin/exams/${key}`).then(json)
const latest=async()=>(await json(await page.request.get(`${base}/api/admin/exams/${key}/proofreading`))).items[0]
const panel=page.locator('.proof-panel')
const finding=word=>panel.locator('.proof-finding').filter({has:page.locator('.proof-replacement del',{hasText:word})})
const text='Protect the environrnent. He bought a loaf of bred. The students are inthe classroom.'
async function accept(word){
  await finding(word).getByRole('button',{name:'采纳建议',exact:true}).click()
  const dialog=page.getByRole('dialog',{name:'核对文字疑点'})
  await dialog.getByRole('button',{name:'确认处理',exact:true}).click()
  await dialog.waitFor({state:'hidden'})
}
async function waitText(expected){await page.waitForFunction(async({base,key,expected})=>{
  const record=await fetch(`${base}/api/admin/exams/${key}`).then(response=>response.json())
  return record.draft.writing.directions===expected
},{base,key,expected})}
try{
  let record=await detail()
  record.draft.writing.directions=text
  await json(await page.request.put(`${base}/api/admin/exams/${key}/draft`,{data:{revision:record.revision,data:record.draft,reviewed_parts:[],omission_specs:record.omission_specs,decisions:record.decisions}}))
  record=await detail()
  const started=await json(await page.request.post(`${base}/api/admin/exams/${key}/proofreading`,{data:{revision:record.revision,parts:['writing'],mode:'context'}}))
  for(let attempt=0;attempt<100;attempt++){if((await latest()).status==='completed')break;await page.waitForTimeout(100)}
  await page.goto(`${base}/#/admin`,{waitUntil:'networkidle'})
  await page.locator(`[data-admin-exam="${key}"]`).getByRole('button',{name:/校对/}).click()
  await page.getByRole('tab',{name:'文字检查结果',exact:true}).click()
  await panel.locator('.proof-finding').first().waitFor()
  check(await panel.locator('.proof-finding').count()===3,'Three individual findings are initially pending')
  await accept('environrnent')
  await waitText(text.replace('environrnent','environment'))
  await finding('inthe').getByRole('button',{name:'采纳建议',exact:true}).waitFor()
  let run=await latest()
  check(run.findings.filter(f=>f.decision?.status==='accepted').length===1,'Accepting one suggestion sets only its own decision')
  check(run.findings.filter(f=>!f.decision&&!f.stale).length===2,'Other two suggestions remain pending and actionable')
  check(await panel.locator('.proof-recent-action').getByRole('button',{name:'撤销采纳',exact:true}).isEnabled(),'Immediate undo is available in pending view')
  await panel.locator('.proof-recent-action').getByRole('button',{name:'撤销采纳',exact:true}).click()
  await waitText(text)
  await finding('environrnent').waitFor()
  check((await latest()).findings.every(f=>!f.decision&&!f.stale),'Undo returns only that suggestion to pending')
  await accept('environrnent')
  await finding('inthe').getByRole('button',{name:'采纳建议',exact:true}).waitFor()
  await accept('inthe')
  await waitText(text.replace('environrnent','environment').replace('inthe','in the'))
  await panel.getByRole('button',{name:'已处理',exact:true}).click()
  await finding('environrnent').getByRole('button',{name:'撤销采纳',exact:true}).click()
  await waitText(text.replace('inthe','in the'))
  check((await detail()).draft.writing.directions.includes('in the classroom'),'Undoing an earlier acceptance preserves the later correction')
  await finding('inthe').getByRole('button',{name:'撤销采纳',exact:true}).click()
  await waitText(text)
  await panel.getByRole('button',{name:'待核对',exact:true}).click()
  await finding('environrnent').waitFor()
  check(await panel.locator('.proof-finding').count()===3,'All three suggestions return to pending after individual undo')
  await accept('environrnent')
  await panel.getByRole('button',{name:'已处理',exact:true}).click()
  await finding('environrnent').getByRole('button',{name:'撤销采纳',exact:true}).waitFor()
  for(const width of [1440,390]){
    await page.setViewportSize({width,height:1000})
    await page.waitForTimeout(250)
    await finding('environrnent').getByRole('button',{name:'撤销采纳',exact:true}).scrollIntoViewIfNeeded()
    check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`Undo controls do not overflow at ${width}px`)
    await page.screenshot({path:resolve(out,`undo-${width}.png`)})
  }
  await page.setViewportSize({width:1440,height:1000})
  record=await detail()
  record.draft.writing.directions+=' A newer manual edit.'
  await json(await page.request.put(`${base}/api/admin/exams/${key}/draft`,{data:{revision:record.revision,data:record.draft,reviewed_parts:[],omission_specs:record.omission_specs,decisions:record.decisions}}))
  await page.reload({waitUntil:'networkidle'})
  await page.locator(`[data-admin-exam="${key}"]`).getByRole('button',{name:/校对/}).click()
  await page.getByRole('tab',{name:'文字检查结果',exact:true}).click()
  await panel.getByRole('button',{name:'已处理',exact:true}).click()
  check(await finding('environrnent').getByRole('button',{name:'撤销采纳',exact:true}).isDisabled(),'Undo is disabled after conflicting manual edits')
  check(errors.length===0,'No browser runtime errors')
  await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:true,checks,errors,run:started.id},null,2))
  console.log(`PASS: ${checks.length} proofreading action checks`)
}catch(error){await page.screenshot({path:resolve(out,'failure.png')});await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2));throw error}
finally{await browser.close()}
