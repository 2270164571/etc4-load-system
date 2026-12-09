// Task drawer checks with intercepted job requests; no real records are cleared.
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base=process.env.WORKBENCH_QA_URL||'http://127.0.0.1:8772',out=resolve('output/clear-jobs-qa')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:950}}),checks=[],errors=[]
page.on('pageerror',error=>errors.push(error.message))
const makeJob=(index,status)=>({id:index.toString(16).padStart(32,'0'),kind:'export',status,completed:status==='queued'?0:1,total:1,
  created_at:'2026-10-12',request:{format:'txt'},errors:[],files:[],warnings:[],download_file:status==='completed'?'result.txt':null})
let jobs=[makeJob(1,'completed'),makeJob(2,'failed'),makeJob(3,'running'),makeJob(4,'queued')]
let failOnce=false,holdNextPoll=false,releasePoll=null
const first=jobs[0].id
await page.route('**/api/jobs**',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname
  if(request.method()==='GET'&&path==='/api/jobs'){
    const snapshot=structuredClone(jobs)
    if(holdNextPoll){holdNextPoll=false;await new Promise(resolve=>{releasePoll=resolve})}
    return route.fulfill({json:snapshot})
  }
  if(request.method()==='POST'&&path.endsWith('/clear')){
    if(failOnce){failOnce=false;return route.fulfill({status:500,json:{detail:'测试：清除暂时失败'}})}
    const id=path==='/api/jobs/clear'?null:path.split('/')[3]
    const cleared=jobs.filter(job=>(!id||job.id===id)&&['completed','partial','failed'].includes(job.status)).map(job=>job.id)
    jobs=jobs.filter(job=>!cleared.includes(job.id))
    return route.fulfill({json:{cleared:cleared.length,cleared_ids:cleared}})
  }
  throw new Error(`Unexpected task request: ${request.method()} ${path}`)
})
function check(condition,message){if(!condition)throw new Error(message);checks.push(message)}
const drawer=page.getByRole('dialog',{name:'导出任务',exact:true})
const row=id=>drawer.locator(`[data-job-id="${id}"]`)
try{
  await page.goto(base,{waitUntil:'networkidle'})
  await page.getByRole('button',{name:/导出任务/}).click()
  await row(first).waitFor()
  check(await row(first).getByRole('button',{name:'清除记录',exact:true}).isEnabled(),'Finished task has an enabled clear button')
  check(await row(jobs[2].id).getByRole('button',{name:'清除记录',exact:true}).isDisabled(),'Running task cannot be cleared')
  check(await row(jobs[3].id).getByRole('button',{name:'清除记录',exact:true}).isDisabled(),'Queued task cannot be cleared')
  failOnce=true
  await row(first).getByRole('button',{name:'清除记录',exact:true}).click()
  await drawer.getByRole('alert').waitFor()
  check(await row(first).isVisible(),'A failed clear keeps its task visible and reports the error inside the drawer')
  holdNextPoll=true
  for(let attempt=0;attempt<40&&!releasePoll;attempt++)await page.waitForTimeout(100)
  check(!!releasePoll,'A stale polling response is held during the clear operation')
  await row(first).getByRole('button',{name:'清除记录',exact:true}).click()
  await row(first).waitFor({state:'hidden'})
  releasePoll()
  await page.waitForTimeout(250)
  check(await row(first).count()===0,'Stale polling cannot restore a cleared record')
  check(await drawer.locator('[data-job-id]').count()===3,'Clearing one task preserves the other three')
  for(const width of [1440,390]){
    await page.setViewportSize({width,height:950})
    check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'Task drawer fits '+width+'px')
    await page.screenshot({path:resolve(out,`clear-jobs-${width}.png`)})
  }
  await drawer.getByRole('button',{name:'清除已结束记录',exact:true}).click()
  await row('2'.padStart(32,'0')).waitFor({state:'hidden'})
  check(await drawer.locator('[data-job-id]').count()===2,'Bulk clear preserves both active tasks')
  check(await drawer.getByRole('button',{name:'清除已结束记录',exact:true}).isDisabled(),'Bulk clear is disabled when only active tasks remain')
  await page.reload({waitUntil:'networkidle'})
  await page.getByRole('button',{name:/导出任务/}).click()
  check(await drawer.locator('[data-job-id]').count()===2,'Cleared tasks stay absent after refresh')
  jobs=jobs.map(job=>({...job,status:'completed',completed:1}))
  await drawer.getByRole('button',{name:'清除已结束记录',exact:true}).waitFor()
  for(let attempt=0;attempt<40;attempt++){
    if(await drawer.getByRole('button',{name:'清除已结束记录',exact:true}).isEnabled())break
    await page.waitForTimeout(100)
  }
  await drawer.getByRole('button',{name:'清除已结束记录',exact:true}).click()
  await drawer.getByRole('heading',{name:'暂无导出任务记录'}).waitFor()
  check(await drawer.locator('[data-job-id]').count()===0,'Clearing the last finished tasks shows an empty list')
  check(errors.length===0,'No browser runtime errors')
  await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:true,checks,errors},null,2))
  console.log(`PASS: ${checks.length} clear-task browser checks`)
}catch(error){await page.screenshot({path:resolve(out,'failure.png')});await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2));throw error}
finally{if(releasePoll)releasePoll();await browser.close()}
