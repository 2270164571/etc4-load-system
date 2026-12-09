import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const out=resolve('output/workbench-qa');await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1366,height:768}})
const checks=[],errors=[]
page.on('pageerror',error=>errors.push(error.message))
const check=(value,message)=>{if(!value)throw Error(message);checks.push(message)}
try{
 await page.request.post('http://127.0.0.1:8765/api/catalogue/refresh')
 const catalogue=await (await page.request.get('http://127.0.0.1:8765/api/catalogue?level=cet6')).json()
 check(catalogue.items.length===58,'58 CET6 papers available')
 check(catalogue.items.filter(row=>row.status==='ready').length===57,'57 papers pass structural checks')
 check(catalogue.items.find(row=>row.status==='review')?.id==='cet6-2019-12-2','Missing source writing remains visible')
 await page.goto('http://127.0.0.1:8765/',{waitUntil:'networkidle'})
 await page.getByRole('button',{name:/六级.*58/}).click()
 await page.getByLabel('2021',{exact:true}).check()
 await page.getByRole('button',{name:'查看 2021.06 六级 · 第 2 套',exact:true}).click()
 await page.getByLabel('选词填空',{exact:true}).check()
 await page.locator('.word-bank-preview').waitFor()
 const image=page.locator('.writing-figure-preview img')
 await image.waitFor();await image.scrollIntoViewIfNeeded()
 await page.waitForFunction(()=>{const image=document.querySelector('.writing-figure-preview img');return image?.complete&&image.naturalWidth>0})
 check(await image.evaluate(image=>image.naturalWidth>1000),'Original chart loads at readable resolution')
 check(await image.evaluate(image=>image.getBoundingClientRect().width<=image.closest('.preview-paper').getBoundingClientRect().width),'Chart fits preview width')
 check(/Professor D\. B\. Dowd/.test(await page.locator('.question-preview-table[data-question="48"]').innerText()),'Name initials remain in question stem')
 check(await page.locator('.word-bank-preview td').count()===15,'15 reading bank options remain in three columns')
 check(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight&&document.documentElement.scrollWidth<=innerWidth),'Page remains inside desktop viewport')
 await page.screenshot({path:resolve(out,'cet6-chart-preview.png')})
 for(const set of [1,2,3]){
  const response=await page.request.get(`http://127.0.0.1:8765/api/exams/cet6-2021-06-${set}/figures/0`)
  check(response.ok()&&response.headers()['content-type']==='image/png',`Writing figure ${set} available`)
 }
 for(const [id,expected,excluded] of [['cet6-2020-09-2','What is worth doing','Wealth of the mind'],['cet6-2020-09-3','Wealth of the mind','What is worth doing']]){
  const response=await page.request.get(`http://127.0.0.1:8765/api/exams/${id}/preview?parts=writing`)
  const text=JSON.stringify(await response.json())
  check(text.includes(expected)&&!text.includes(excluded),`${id} shared-page boundary is correct`)
 }
 check(errors.length===0,'No browser runtime errors')
 await writeFile(resolve(out,'cet6-browser-verification.json'),JSON.stringify({passed:true,checks,errors},null,2))
 process.stdout.write(`CET6 browser checks passed: ${checks.length}\n`)
}finally{await browser.close()}
