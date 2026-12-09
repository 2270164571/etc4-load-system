import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const modulePath=process.env.PLAYWRIGHT_MODULE||'C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs'
const {chromium}=await import(pathToFileURL(modulePath).href)
const out=resolve('output/workbench-qa');await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1366,height:768}})
const checks=[],errors=[],geometry=[]
let exportRequests=0
page.on('pageerror',error=>errors.push(error.message))
page.on('request',request=>{if(request.method()==='POST'&&request.url().endsWith('/api/exports'))exportRequests++})
const assert=(value,message)=>{if(!value)throw new Error(message)}
const record=(value,message)=>{assert(value,message);checks.push(message)}

async function checkFrame(label){
 const value=await page.evaluate(()=>{
  const footer=document.querySelector('.page-actionbar').getBoundingClientRect()
  const region=document.querySelector('.content-preview')
  return {width:innerWidth,height:innerHeight,scrollHeight:document.documentElement.scrollHeight,scrollWidth:document.documentElement.scrollWidth,footerBottom:footer.bottom,contentWidth:region.clientWidth,contentScrollWidth:region.scrollWidth}
 })
 geometry.push({label,...value})
 record(value.scrollHeight<=value.height&&value.scrollWidth<=value.width&&value.footerBottom<=value.height&&value.contentScrollWidth<=value.contentWidth,label+': no page overflow; actions stay visible')
}
async function checkQuestions(label){
 const hearing=page.locator('.question-preview-table[data-question="1"]')
 const rows=hearing.locator('tr')
 record(await rows.count()===4&&await rows.first().locator('td').count()===2,label+': hearing uses two columns and four rows')
 record((await rows.first().locator('td').first().innerText())==='1.'&&(await rows.first().locator('td').last().innerText()).startsWith('A)'),label+': question number and A share the first row')
 const aligned=await hearing.evaluate(element=>{
  const number=element.querySelector('.question-number').getBoundingClientRect()
  const cells=[...element.querySelectorAll('.question-content')]
  const positions=cells.map(cell=>cell.getBoundingClientRect())
  return Math.abs(number.top-positions[0].top)<1&&positions.every(rect=>Math.abs(rect.left-positions[0].left)<1)&&cells.every(cell=>getComputedStyle(cell).textAlign==='left')
 })
 record(aligned,label+': ABCD left align; number and A align vertically')
 const reading=page.locator('.question-preview-table[data-question="46"]')
 record(await reading.locator('tr').count()===5&&!(await reading.locator('tr').first().locator('td').last().innerText()).startsWith('A)'),label+': reading keeps its stem above ABCD')
 const bank=page.locator('.word-bank-preview')
 record(await bank.locator('tr').count()===5&&await bank.locator('tr').first().locator('td').count()===3,label+': 15 options use five rows and three columns')
 const firstRow=await bank.locator('tr').first().locator('td').allTextContents()
 record(firstRow.every((text,index)=>text.startsWith(String.fromCharCode(65+index)+')')),label+': bank keeps row-wise A/B/C order')
 record(await page.locator('.statements-preview tr').count()===10&&await page.locator('.statements-preview tr').first().locator('td').count()===2,label+': matching statements keep number and content columns')
}
try{
 await page.goto('http://127.0.0.1:8765/',{waitUntil:'networkidle'})
 await page.getByRole('button',{name:'查看 2024.12 四级 · 第 1 套',exact:true}).click()
 await page.locator('.preview-paper').waitFor()
 await page.getByRole('checkbox',{name:/^作文/}).uncheck()
 await page.getByRole('checkbox',{name:/^听力/}).check()
 await page.getByLabel('选词填空',{exact:true}).check()
 await page.getByLabel('段落匹配',{exact:true}).check()
 await page.waitForFunction(()=>document.querySelectorAll('.question-preview-table').length===35&&document.querySelector('.word-bank-preview')&&document.querySelector('.statements-preview'))
 await checkQuestions('CET4 2024.12 set 1')
 record(await page.locator('.preview-blank').count()===10,'fill-in blank numbers render with underlines')
 record(await page.locator('.part-header-preview').count()===2&&await page.locator('.part-header-preview').first().locator('td').count()===3,'selected parts keep prefix, title and time columns')
 await checkFrame('1366x768 content')
 await page.locator('.question-preview-table[data-question="1"]').scrollIntoViewIfNeeded()
 await page.screenshot({path:resolve(out,'content-preview-listening-1366.png')})
 await page.locator('.word-bank-preview').scrollIntoViewIfNeeded()
 await page.screenshot({path:resolve(out,'content-preview-word-bank-1366.png')})
 await page.getByRole('checkbox',{name:/^听力/}).uncheck()
 await page.waitForFunction(()=>document.querySelectorAll('.question-preview-table').length===10&&!document.querySelector('.question-preview-table[data-question="1"]'))
 record(await page.locator('.question-preview-table').count()===10,'unselected listening disappears while reading remains')
 await page.getByRole('checkbox',{name:/^听力/}).check()
 await page.waitForFunction(()=>document.querySelector('.question-preview-table[data-question="1"]'))
 await page.setViewportSize({width:390,height:844})
 await page.getByRole('button',{name:'查看预览',exact:true}).click()
 await checkQuestions('390px mobile')
 await checkFrame('390x844 content')
 await page.locator('.question-preview-table[data-question="1"]').scrollIntoViewIfNeeded()
 record(await page.locator('.question-preview-table[data-question="1"] .question-content').last().evaluate(element=>element.clientHeight>45),'long options wrap inside the content column')
 await page.screenshot({path:resolve(out,'content-preview-listening-mobile.png')})
 await page.locator('.word-bank-preview').scrollIntoViewIfNeeded()
 await page.screenshot({path:resolve(out,'content-preview-word-bank-mobile.png')})

 // These are browser-only fixtures; production exam files are never changed.
 let fixtureCount=12
 await page.route('**/api/exams/*/preview?**',async route=>{
  const response=await route.fetch(),preview=await response.json()
  for(const block of preview.layout_blocks){
   if(block.kind==='word_bank')block.items=block.items.slice(0,fixtureCount)
  }
  await route.fulfill({response,json:preview})
 })
 await page.getByLabel('预览试卷',{exact:true}).selectOption('cet4-2024-12-2')
 await page.waitForFunction(()=>document.querySelectorAll('.word-bank-preview tr').length===4)
 record(await page.locator('.word-bank-preview td').count()===12,'12-option fixture uses four rows and three columns')
 fixtureCount=14
 await page.getByLabel('预览试卷',{exact:true}).selectOption('cet4-2024-12-1')
 await page.waitForFunction(()=>document.querySelectorAll('.word-bank-preview tr').length===5&&document.querySelector('.word-bank-preview tr:last-child td:last-child')?.textContent==='')
 record(await page.locator('.word-bank-preview td').count()===15,'14-option fixture keeps a blank last cell without adding an option')
 await page.unroute('**/api/exams/*/preview?**')
 await page.setViewportSize({width:1920,height:1080})
 await page.getByRole('link',{name:'返回选择',exact:true}).click()
 await page.getByRole('button',{name:/六级.*58/}).click()
 await page.getByRole('button',{name:'查看 2025.06 六级 · 第 1 套',exact:true}).click()
 await page.waitForFunction(()=>document.querySelector('.preview-paper h3')?.textContent.includes('2025.06 六级')&&document.querySelectorAll('.question-preview-table').length===35)
 await checkQuestions('CET6 2025.06 set 1')
 await checkFrame('1920x1080 CET6 content')
 const region=page.locator('.content-preview')
 await region.evaluate(element=>{element.scrollTop=0})
 await region.hover();await page.mouse.wheel(0,500)
 await page.waitForFunction(()=>document.querySelector('.content-preview').scrollTop>0)
 record(await region.evaluate(element=>element.scrollHeight>element.clientHeight),'long previews scroll inside their own panel')
 record(exportRequests===0,'content preview performs no Word/PDF export')
 record(!errors.length,'no browser JavaScript errors')
 const result={passed:true,checks,browser_errors:errors,geometry,actual_papers:['cet4-2024-12-1','cet6-2025-06-1'],browser_only_fixtures:[12,14],export_requests:exportRequests}
 await writeFile(resolve(out,'content-preview-results.json'),JSON.stringify(result,null,2))
 console.log(JSON.stringify(result))
}catch(error){
 await page.screenshot({path:resolve(out,'content-preview-failure.png')})
 await writeFile(resolve(out,'content-preview-failure.json'),JSON.stringify({checks,errors,geometry,error:String(error)},null,2))
 throw error
}finally{await browser.close()}
