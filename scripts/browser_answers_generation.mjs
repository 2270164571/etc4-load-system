import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base='http://127.0.0.1:8765',key='cet4-2025-06-1',out=resolve('output/workbench-qa/answers-generation-modules')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:900}}),checks=[],requests=[],errors=[]
page.on('pageerror',error=>errors.push(error.message))
const check=(ok,label)=>{assert(ok,label);checks.push(label)}
const dialog=()=>page.getByRole('dialog',{name:'重新生成答案',exact:true})
const input=name=>dialog().getByRole('checkbox',{name,exact:true})
const open=()=>page.getByRole('button',{name:'重新生成答案',exact:true}).click()
const close=()=>dialog().getByRole('button',{name:'关闭模块选择',exact:true}).click()
let rejected=true
try{
 const saved=await(await page.request.get(`${base}/api/exams/${key}/answers`)).json()
 // Intercept generation requests: the real saved answers and model settings stay untouched.
 const run={id:'a'.repeat(32),exam_id:key,unit_id:'reading_c-1',scope:'batch',status:'running',stage:'正在重新生成所选模块',completed:0,total:4,created_at:new Date().toISOString(),model:'browser-fixture',cancel_requested:false,error:null}
 await page.route(`**/api/exams/${key}/answer-batches`,async route=>{requests.push(route.request().postDataJSON());await route.fulfill(rejected?{status:422,json:{detail:'提交失败，请重试。'}}:{status:202,json:run})})
 await page.route(`**/api/exams/${key}/answer-runs/${run.id}`,route=>route.fulfill({json:run}))
 await page.goto(`${base}/#/answers/${key}`,{waitUntil:'networkidle'})
 await open()
 check(await dialog().getByRole('checkbox').count()===6,'Selector contains only the six material modules')
 check(await dialog().locator('table,details').count()===0,'Question tables and nested selection controls are removed')
 check(await dialog().locator('input:checked').count()===0,'All modules are unselected by default')
 check(await dialog().getByRole('button',{name:'重新生成所选模块',exact:true}).isDisabled(),'Empty selection cannot be submitted')
 await dialog().getByRole('button',{name:'全选',exact:true}).click()
 check(await dialog().locator('input:checked').count()===saved.units.filter(unit=>unit.available).length,'Select all includes each available module')
 await input('作文').uncheck()
 check(!await input('作文').isChecked(),'Individual modules can be removed after select all')
 await dialog().getByRole('button',{name:'清空',exact:true}).click()
 check(await dialog().locator('input:checked').count()===0,'Clear removes all selections')
 await close();await open();await page.keyboard.press('Escape')
 check(!await dialog().isVisible(),'Escape closes the selector')
 check(await page.getByRole('button',{name:'重新生成答案',exact:true}).evaluate(el=>el===document.activeElement),'Closing restores focus to the trigger')
 for(const viewport of [{width:1440,height:900},{width:375,height:812},{width:812,height:375}]){
  await page.setViewportSize(viewport);await open()
  await input('选词填空').check();await input('翻译').check()
  check(await dialog().evaluate(el=>{const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.top>=0&&r.bottom<=innerHeight+1}),`${viewport.width}px dialog fits the screen`)
  check(await dialog().locator('footer').evaluate(el=>{const r=el.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}),`${viewport.width}px submit controls stay visible`)
  check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`${viewport.width}px has no horizontal overflow`)
  await page.screenshot({path:resolve(out,`module-selection-${viewport.width}.png`),animations:'disabled'});await close()
 }
 await page.setViewportSize({width:1440,height:900});await open()
 check(await dialog().locator('input:checked').count()===0,'Reopening clears previous choices')
 for(const title of ['仔细阅读 · 第 2 篇','翻译','作文'])await input(title).check()
 let response=page.waitForResponse(`${base}/api/exams/${key}/answer-batches`)
 await dialog().getByRole('button',{name:'重新生成所选模块',exact:true}).click();await response;await dialog().getByRole('alert').waitFor()
 check(await dialog().isVisible()&&await dialog().locator('input:checked').count()===3,'Failed submission keeps the dialog and selected modules')
 const expected=saved.units.filter(unit=>['reading_c-1','translation','writing'].includes(unit.id)).map(unit=>({unit_id:unit.id,full:true,modules:[],items:[]}))
 check(JSON.stringify(requests[0].selections)===JSON.stringify(expected),'Only the three checked modules are submitted for full regeneration')
 rejected=false;response=page.waitForResponse(`${base}/api/exams/${key}/answer-batches`)
 await dialog().getByRole('button',{name:'重新生成所选模块',exact:true}).click();await response
 await page.waitForFunction(()=>!document.querySelector('#answer-generation-dialog').open)
 check(await page.locator('.answers-heading-actions>.primary-button').isDisabled(),'Accepted generation closes the selector and prevents duplicate submission')
 check(!errors.length,'No browser runtime errors')
 await writeFile(resolve(out,'report.json'),JSON.stringify({passed:true,checks,requests,errors},null,2))
 console.log(`Module checkbox checks passed: ${checks.length}`)
}catch(error){await page.screenshot({path:resolve(out,'failure.png')});await writeFile(resolve(out,'report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2));throw error}
finally{await browser.close()}
