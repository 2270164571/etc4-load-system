// UI integration checks. All mutations are intercepted in memory; live exam data is untouched.
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base=process.env.ADMIN_QA_URL||'http://127.0.0.1:8765',key='cet4-2025-12-1',out=resolve('output/admin-carousel-qa')
await mkdir(out,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page=await browser.newPage({viewport:{width:1440,height:1000}}),checks=[],errors=[],requests=[]
page.on('pageerror',error=>errors.push(error.message))
page.on('dialog',dialog=>dialog.accept())
function check(condition,message){if(!condition)throw new Error(message);checks.push(message)}
const response=await page.request.get(`${base}/api/admin/exams/${key}`)
if(!response.ok())throw new Error('Cannot read the live exam fixture')
let record=await response.json(),runs=[],finishTasks=false,structureReads=0,delaySave=false,failPreviewOnce=false
let extractionTasks=[],finishExtraction=false,failSubmitOnce=false
record.candidate=null
record.draft.writing.directions='Protect the environrnent. He bought a loaf of bred.'
record.draft.listening.section_a.directions='The students are inthe classroom.'
record.issues=[
  {id:'writing-issue',part:'writing',path:'writing.directions',message:'测试：作文结构字段需要核对',severity:'warning',decision:null},
  {id:'listening-issue',part:'listening',path:'listening.section_a.directions',message:'测试：听力结构字段需要核对',severity:'error',decision:null}
]
function finding(id,part,path,text,original,suggestion,kind='confusion'){
  const start=text.indexOf(original)
  return {id,part,path,start,end:start+original.length,original,suggestions:[suggestion],kind,
    reason:'测试疑点，请对照原卷确认。',origin:kind==='semantic'?'context':'local',text,role:'directions',
    field_hash:'fixture-hash',stale:false,source:{page:1,method:'text_match'},decision:null}
}
function makeFindings(parts){
  return [finding('writing-word','writing','writing.directions',record.draft.writing.directions,'environrnent','environment'),
    finding('writing-semantic','writing','writing.directions',record.draft.writing.directions,'bred','bread','semantic'),
    finding('listening-word','listening','listening.section_a.directions',record.draft.listening.section_a.directions,'inthe','in the','join')]
    .filter(value=>parts.includes(value.part))
}
async function fulfill(route,value,status=200){await route.fulfill({status,json:value})}
await page.route('**/api/admin/**',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname,method=request.method()
  if(path==='/api/admin/tasks'&&method==='GET'){
    if(finishExtraction)extractionTasks=extractionTasks.map(task=>{
      if(task.status!=='queued')return task
      const data=structuredClone(record.draft);data.writing.directions=`Candidate extracted with ${task.strategy}.`
      record.candidate={id:task.id,data,created_at:new Date().toISOString(),metadata:record.metadata,base_revision:record.revision};record.revision++
      return {...task,status:'completed',stage:'候选结果已生成',finished_at:new Date().toISOString()}
    })
    return fulfill(route,extractionTasks)
  }
  if(path===`/api/admin/exams/${key}`&&method==='GET'){structureReads++;return fulfill(route,record)}
  if(path===`/api/admin/exams/${key}/preview`&&method==='GET'){
    requests.push({kind:'preview',revision:record.revision})
    if(failPreviewOnce){failPreviewOnce=false;return fulfill(route,{detail:'测试：预览暂时不可用'},422)}
    return fulfill(route,{title:record.metadata.title,layout_blocks:[{kind:'paragraph',text:record.draft.writing.directions}],blocks:[],parts:{},omissions:[],provenance:[]})
  }
  if(path===`/api/admin/exams/${key}/draft`&&method==='PUT'){
    const data=request.postDataJSON();requests.push({kind:'save',data})
    if(delaySave)await new Promise(resolve=>setTimeout(resolve,250))
    record={...record,draft:data.data,reviewed_parts:data.reviewed_parts,omission_specs:data.omission_specs,decisions:data.decisions,revision:record.revision+1}
    return fulfill(route,record)
  }
  if(path===`/api/admin/exams/${key}/proofreading`&&method==='GET'){
    if(finishTasks)runs=runs.map(run=>run.status==='queued'?{...run,status:'completed',checked:run.total,local_checked:run.total,stage:'检查完成，请对照原卷逐项核对',findings:makeFindings(run.parts)}:run)
    return fulfill(route,{items:runs})
  }
  if(path===`/api/admin/exams/${key}/proofreading`&&method==='POST'){
    const data=request.postDataJSON();requests.push({kind:'start',data});finishTasks=false
    const run={id:`run-${requests.length}`,exam_id:key,base_revision:data.revision,parts:data.parts,mode:data.mode,version:'qa',provider:'ollama',model:'qa-model',status:'queued',stage:'等待文字与语义检查',created_at:new Date().toISOString(),finished_at:null,total:20,checked:0,local_checked:0,error:null,warnings:[],findings:[]}
    runs=[run,...runs];return fulfill(route,run,202)
  }
  if(path===`/api/admin/exams/${key}/extract`&&method==='POST'){
    const data=request.postDataJSON();requests.push({kind:'extract',data})
    if(failSubmitOnce){failSubmitOnce=false;return fulfill(route,{detail:'测试：提取暂时不可用'},422)}
    finishExtraction=false
    const task={id:`extract-${requests.length}`,exam_id:key,title:record.metadata.title,status:'queued',stage:'等待提取',strategy:data.strategy,created_at:new Date().toISOString(),error:null}
    extractionTasks=[task,...extractionTasks];return fulfill(route,task,202)
  }
  if(path===`/api/admin/exams/${key}/adopt`&&method==='POST'){
    const data=request.postDataJSON();requests.push({kind:'adopt',data})
    for(const part of data.parts){if(part.startsWith('reading_'))record.draft.reading[`section_${part.at(-1)}`]=structuredClone(record.candidate.data.reading[`section_${part.at(-1)}`]);else record.draft[part]=structuredClone(record.candidate.data[part])}
    record.revision++;record.reviewed_parts=record.reviewed_parts.filter(part=>!data.parts.includes(part));return fulfill(route,record)
  }
  if(path.includes('/findings/')&&method==='POST'){
    const data=request.postDataJSON(),id=path.split('/').at(-2),runId=path.split('/')[6],run=runs.find(value=>value.id===runId),item=run.findings.find(value=>value.id===id)
    requests.push({kind:'decision',data})
    item.decision={...data,created_at:new Date().toISOString(),draft_revision:record.revision,before:item.text,after:item.text}
    return fulfill(route,{detail:record,run})
  }
  if(method!=='GET'){errors.push(`Unexpected mutation blocked: ${method} ${path}`);return fulfill(route,{detail:'Unexpected test mutation'},409)}
  return route.continue()
})
const dot=name=>page.getByRole('tab',{name,exact:true})
async function selected(name){await page.waitForFunction(name=>[...document.querySelectorAll('.admin-carousel-dots button')].some(button=>button.getAttribute('aria-label')===name&&button.getAttribute('aria-selected')==='true'),name)}
async function finish(){finishTasks=true;await page.waitForFunction(()=>document.querySelectorAll('.proof-finding').length>0,{},{timeout:6000})}
async function geometry(label){
  const value=await page.evaluate(()=>({width:innerWidth,height:innerHeight,scrollWidth:document.documentElement.scrollWidth,scrollHeight:document.documentElement.scrollHeight,footer:document.querySelector('.admin-editor-footer')?.getBoundingClientRect().bottom,dots:document.querySelector('.admin-carousel-pagination')?.getBoundingClientRect().bottom}))
  check(value.scrollWidth<=value.width+1&&value.scrollHeight<=value.height+1&&value.footer<=value.height+1&&value.dots<=value.height+1,`${label}: page, footer and dots remain inside viewport`)
}
try{
  await page.goto(`${base}/#/admin`,{waitUntil:'networkidle'})
  await page.locator(`[data-admin-exam="${key}"]`).getByRole('button',{name:/校对/}).click()
  await selected('正文')
  check(await page.locator('.admin-carousel-dots button').count()===3,'Exactly three bottom dots')
  check((await page.locator('.admin-heading-checks').innerText()).replace(/\s+/g,' ').trim()==='重新提取 全文检查 结构检查 归档试卷','Reextract, whole-exam checks and archive appear in the requested order')
  check(await page.locator('#admin-review-slide-1').evaluate(element=>element.inert),'Hidden results are inert')
  const field=page.getByLabel('作文 Markdown 正文',{exact:true}),initialText=await field.inputValue()
  await dot('文字检查结果').click();await selected('文字检查结果')
  check(await page.getByText('该模块还没有文字检查记录',{exact:true}).isVisible(),'Unexamined module has an empty result state')
  await dot('结构检查结果').click();await selected('结构检查结果')
  check((await page.locator('.admin-structure-panel').innerText()).includes('作文结构字段')&&!(await page.locator('.admin-structure-panel').innerText()).includes('听力结构字段'),'Structure results show only current part')
  await page.getByRole('button',{name:'定位到正文',exact:true}).click();await selected('正文')
  check(await field.evaluate(element=>element===document.activeElement),'Structure issue opens and focuses the correct original field')
  await page.getByRole('button',{name:'文字检查',exact:true}).click()
  let dialog=page.getByRole('dialog',{name:'确认文字检查',exact:true})
  await dialog.waitFor();check((await dialog.innerText()).includes('作文')&&(await dialog.innerText()).includes('文字与语义'),'Part confirmation explains scope and both checks')
  await page.screenshot({path:resolve(out,'part-confirmation-1440.png')})
  await dialog.getByRole('button',{name:'取消',exact:true}).click();await dialog.waitFor({state:'hidden'})
  check(requests.filter(value=>value.kind==='start').length===0,'Cancel does not start a task')
  await page.getByRole('button',{name:'文字检查',exact:true}).click()
  await page.getByRole('button',{name:'确认并开始检查',exact:true}).click();await selected('文字检查结果')
  await page.waitForFunction(()=>document.querySelector('.proof-progress')?.textContent.includes('等待文字与语义检查'))
  check(JSON.stringify(requests.at(-1).data.parts)==='["writing"]'&&requests.at(-1).data.mode==='context','Part confirmation starts exactly its part with character and semantic checks')
  check(await page.getByRole('button',{name:'文字检查',exact:true}).isDisabled(),'Duplicate text task disabled while running')
  await finish()
  check(await page.locator('.proof-finding').count()===2,'Current part shows both character and semantic findings')
  await page.locator('.proof-finding').first().getByRole('button',{name:'编辑原文',exact:true}).click();await selected('正文')
  check(await field.evaluate(element=>element.value.slice(element.selectionStart,element.selectionEnd))==='environrnent','Edit Original returns to text and selects the exact suspicious word')
  check(await field.inputValue()===initialText,'Check and slide navigation preserve text')
  await field.fill(initialText+' Preserve this manual edit.')
  delaySave=true
  await page.getByRole('button',{name:'全文检查',exact:true}).click()
  dialog=page.getByRole('dialog',{name:'确认全文检查',exact:true})
  await dialog.waitFor();check((await dialog.innerText()).includes('整份试卷'),'Whole-exam confirmation explains scope')
  await page.screenshot({path:resolve(out,'full-confirmation-1440.png')})
  await dialog.getByRole('button',{name:'确认并开始检查',exact:true}).click();await selected('文字检查结果')
  await page.waitForFunction(()=>document.querySelector('.proof-progress')?.textContent.includes('等待文字与语义检查'))
  const whole=requests.filter(value=>value.kind==='start').at(-1)
  check(whole.data.parts.length===6&&whole.data.mode==='context','Full check submits all six parts with semantic mode')
  check(requests.findIndex(value=>value.kind==='save')<requests.indexOf(whole)&&record.draft.writing.directions.endsWith(' Preserve this manual edit.'),'Manual text saved before full check starts')
  await finish()
  check(await page.locator('.proof-finding').count()===2,'Whole-exam findings are filtered to writing')
  await page.locator('.admin-part-nav>button').filter({hasText:'听力'}).click()
  check(await page.locator('.proof-finding').count()===1&&(await page.locator('.proof-replacement').innerText()).includes('inthe'),'Changing part filters full-exam findings to listening')
  check(await page.getByLabel('文字检查记录').locator('option').count()===1,'Listening history excludes writing-only tasks')
  await dot('结构检查结果').click();await selected('结构检查结果')
  check((await page.locator('.admin-structure-panel').innerText()).includes('听力结构字段')&&!(await page.locator('.admin-structure-panel').innerText()).includes('作文结构字段'),'Structure results also follow the selected module')
  const readsBefore=structureReads
  await page.getByRole('button',{name:'结构检查',exact:true}).click()
  await page.waitForFunction(()=>document.querySelector('.admin-inline-notice')?.textContent.includes('整份试卷结构检查完成'))
  check(structureReads>readsBefore,'Structure button calls the server to evaluate the whole current draft')
  await page.locator('.admin-part-nav>button').filter({hasText:'翻译'}).click()
  await dot('文字检查结果').click();await selected('文字检查结果')
  check(await page.getByText('该模块未发现文字疑点',{exact:true}).isVisible()&&await page.locator('.proof-finding').count()===0,'No findings in a covered module has an explicit clean state')
  await page.locator('.admin-part-nav>button').filter({hasText:'作文'}).click()
  await page.locator('.proof-finding').first().getByRole('button',{name:'暂待核对',exact:true}).click()
  dialog=page.getByRole('dialog',{name:'核对文字疑点',exact:true});await dialog.waitFor()
  await dialog.getByLabel('核对说明').fill('测试：暂待原卷核对')
  await dialog.getByRole('button',{name:'确认处理',exact:true}).click();await dialog.waitFor({state:'hidden'})
  check(requests.some(value=>value.kind==='decision'&&value.data.status==='deferred'),'Existing decision dialog works inside the carousel')
  await dot('正文').click();await selected('正文')
  await field.waitFor();check((await field.inputValue()).endsWith(' Preserve this manual edit.'),'Draft survives complete checking and handling flow')
  await page.locator('.admin-part-nav>button').filter({hasText:'仔细阅读'}).click()
  await page.locator('.markdown-input').evaluate(element=>element.scrollTop=320)
  const originalScroll=await page.locator('.markdown-input').evaluate(element=>element.scrollTop)
  await dot('文字检查结果').click();await dot('正文').click();await selected('正文')
  check(originalScroll>0&&await page.locator('.markdown-input').evaluate(element=>element.scrollTop)===originalScroll,'Changing slides preserves the original editing scroll position')
  await page.locator('.admin-part-nav>button').filter({hasText:'作文'}).click()
  await page.locator('#admin-review-dot-0').focus();await page.keyboard.press('ArrowRight');await selected('文字检查结果')
  check(await page.locator('#admin-review-dot-1').evaluate(element=>document.activeElement===element),'Dots support keyboard navigation')
  await page.locator('.admin-source-column .pdf-page img').first().waitFor({timeout:20000})
  check(await page.locator('.admin-editor-toolbar').getByRole('tab',{name:'草稿预览',exact:true}).count()===0&&await page.locator('.admin-source-column').getByRole('tab',{name:'草稿预览',exact:true}).count()===1,'Draft preview switch moved from left toolbar to right column')
  await dot('正文').click();await selected('正文')
  await page.getByLabel('PDF 缩放',{exact:true}).selectOption('125')
  await page.locator('.admin-source-column .pdf-scroll').evaluate(element=>{element.scrollTop=350;element.dataset.qaRetained='true'})
  await field.fill((await field.inputValue())+' Preview snapshot edit.')
  await page.getByRole('tab',{name:'草稿预览',exact:true}).click()
  await page.waitForFunction(()=>document.querySelector('.admin-draft-preview .preview-paper')?.textContent.includes('Preview snapshot edit.'))
  check(await field.isVisible()&&await page.locator('.admin-part-nav').isVisible(),'Right draft preview leaves module navigation and original editor available')
  check(await page.locator('#admin-source-pdf').isHidden()&&await page.locator('#admin-source-draft').isVisible(),'Right area switches from PDF to draft preview')
  const previewRequest=requests.filter(value=>value.kind==='preview').at(-1),lastSave=requests.filter(value=>value.kind==='save').at(-1)
  check(requests.indexOf(lastSave)<requests.indexOf(previewRequest),'Opening preview saves current edits before requesting the draft')
  await field.fill((await field.inputValue())+' Preview live edit.')
  await page.waitForFunction(()=>document.querySelector('.admin-draft-preview .preview-paper')?.textContent.includes('Preview live edit.'))
  check(true,'Saving edits automatically updates the visible right preview')
  await page.locator('.admin-source-column').getByRole('tab',{name:'原始 PDF',exact:true}).click()
  check(await page.locator('.admin-source-column .pdf-scroll').evaluate(element=>element.dataset.qaRetained==='true'&&element.scrollTop===350)&&await page.getByLabel('PDF 缩放',{exact:true}).inputValue()==='125','PDF stays mounted and retains scroll and zoom after switching')
  await page.getByRole('tab',{name:'草稿预览',exact:true}).click();await page.getByRole('button',{name:'刷新预览',exact:true}).waitFor()
  failPreviewOnce=true
  await page.getByRole('button',{name:'刷新预览',exact:true}).click()
  await page.locator('.admin-draft-preview').getByRole('alert').waitFor()
  check((await page.locator('.admin-draft-preview').getByRole('alert').innerText()).includes('预览暂时不可用'),'Draft preview failures display an actionable error')
  await page.locator('.admin-draft-preview').getByRole('button',{name:'重试',exact:true}).click()
  await page.waitForFunction(()=>!document.querySelector('.admin-draft-preview [role="alert"]'))
  check((await page.locator('.admin-draft-preview .preview-paper').innerText()).includes('Preview live edit.'),'Retry restores the current draft preview')
  await page.screenshot({path:resolve(out,'right-draft-preview-1440.png')})
  await page.getByRole('tab',{name:'来源与证据',exact:true}).click()
  check(await page.getByRole('tab',{name:'草稿预览',exact:true}).getAttribute('aria-selected')==='true'&&await page.locator('#admin-source-draft').isVisible(),'Right preview selection is independent of left functional tabs')
  await page.getByRole('tab',{name:'试卷校对',exact:true}).click();await selected('正文')
  await dot('文字检查结果').click();await selected('文字检查结果')
  await page.locator('.proof-finding').first().getByRole('button',{name:/对照原卷/}).click()
  check(await page.getByRole('tab',{name:'原始 PDF',exact:true}).getAttribute('aria-selected')==='true','Locating source evidence switches the right preview back to PDF')
  await page.getByLabel('PDF 缩放',{exact:true}).selectOption('fit')
  await page.setViewportSize({width:390,height:1000})
  await page.getByRole('button',{name:'返回编辑内容',exact:true}).click()
  await page.getByRole('button',{name:'查看原始 PDF',exact:true}).click()
  await page.getByRole('tab',{name:'草稿预览',exact:true}).click()
  await page.locator('.admin-draft-preview .preview-paper').waitFor()
  check(await page.locator('#admin-source-draft').isVisible()&&await page.locator('.admin-main-column').isHidden(),'Narrow screen can switch the source area to draft preview')
  await geometry('390px right draft preview')
  await page.screenshot({path:resolve(out,'right-draft-preview-390.png')})
  await page.getByRole('button',{name:'返回编辑内容',exact:true}).click()
  check(await page.getByRole('button',{name:'查看草稿预览',exact:true}).isVisible(),'Narrow screen remembers draft selection when returning to editor')
  await page.setViewportSize({width:1440,height:1000})
  await page.getByRole('tab',{name:'原始 PDF',exact:true}).click()
  for(const width of [1440,1024,390]){
    await page.setViewportSize({width,height:1000})
    for(const name of ['正文','文字检查结果','结构检查结果']){
      await dot(name).click();await selected(name)
      await page.locator('.admin-carousel-slide').evaluateAll(elements=>elements.forEach(element=>element.scrollTop=0))
      await page.waitForTimeout(300)
      await geometry(`${width}px ${name}`)
      await page.screenshot({path:resolve(out,`carousel-${width}-${['正文','文字检查结果','结构检查结果'].indexOf(name)}.png`)})
    }
  }
  await page.setViewportSize({width:1440,height:1000})
  await dot('正文').click();await selected('正文')
  check(await page.getByRole('tab',{name:'识别比较',exact:true}).count()===0,'Old extraction comparison tab removed')
  const publishedSnapshot=JSON.stringify(record.published),extractCount=requests.filter(value=>value.kind==='extract').length
  await page.getByRole('button',{name:'重新提取',exact:true}).click()
  let extractionDialog=page.getByRole('dialog',{name:'重新提取',exact:true});await extractionDialog.waitFor()
  check(await extractionDialog.getByRole('radio').count()===3,'Extraction modal exposes automatic, PDF-text and OCR modes')
  await page.screenshot({path:resolve(out,'reextract-modes-1440.png')})
  await page.setViewportSize({width:390,height:1000});await page.screenshot({path:resolve(out,'reextract-modes-390.png')})
  await extractionDialog.getByRole('button',{name:'取消',exact:true}).click();await extractionDialog.waitFor({state:'hidden'})
  check(requests.filter(value=>value.kind==='extract').length===extractCount,'Canceling extraction modal starts no task')
  await page.setViewportSize({width:1440,height:1000})
  for(const strategy of ['auto','pymupdf','marker']){
    await field.fill((await field.inputValue())+` Before ${strategy} extraction.`)
    const expectedDraft=(await field.inputValue()).split('## 作答要求\n\n').at(-1).trim()
    await page.getByRole('button',{name:'重新提取',exact:true}).click();await extractionDialog.waitFor()
    await extractionDialog.locator(`input[value="${strategy}"]`).check()
    if(strategy==='marker'){
      failSubmitOnce=true
      await extractionDialog.getByRole('button',{name:'确认并开始提取',exact:true}).click()
      await extractionDialog.getByRole('alert').waitFor()
      check((await extractionDialog.getByRole('alert').innerText()).includes('提取暂时不可用'),'Extraction submission failure stays in modal with an actionable error')
    }
    await extractionDialog.getByRole('button',{name:'确认并开始提取',exact:true}).click()
    await extractionDialog.getByRole('button',{name:'提取进行中…',exact:true}).waitFor()
    check(requests.filter(value=>value.kind==='extract').at(-1).data.strategy===strategy,`${strategy}: selected mode submitted to extraction API`)
    const extractRequest=requests.filter(value=>value.kind==='extract').at(-1),savedRequest=requests.filter(value=>value.kind==='save').at(-1)
    check(requests.indexOf(savedRequest)<requests.indexOf(extractRequest)&&record.draft.writing.directions===expectedDraft,`${strategy}: current manual draft saved before task submission`)
    check(await extractionDialog.getByRole('button',{name:'提取进行中…',exact:true}).isDisabled(),`${strategy}: running task prevents duplicate extraction`)
    if(strategy==='auto'){
      await extractionDialog.getByRole('button',{name:'关闭重新提取窗口',exact:true}).click()
      await page.getByRole('button',{name:'重新提取',exact:true}).click();await extractionDialog.waitFor()
      check(await extractionDialog.getByRole('button',{name:'提取进行中…',exact:true}).isDisabled(),'Running task stays accessible after closing and reopening its modal')
    }
    finishExtraction=true
    await page.waitForFunction(strategy=>document.querySelector('.admin-reextract-candidate')?.textContent.includes(`Candidate extracted with ${strategy}.`),strategy,{timeout:8000})
    check(record.draft.writing.directions===expectedDraft&&JSON.stringify(record.published)===publishedSnapshot,`${strategy}: generated candidate preserves current draft and published version`)
    if(strategy!=='marker'){await extractionDialog.getByRole('button',{name:'关闭重新提取窗口',exact:true}).click();await extractionDialog.waitFor({state:'hidden'})}
  }
  check(await extractionDialog.getByRole('button',{name:'采用所选板块',exact:true}).isDisabled(),'Candidate adoption requires explicit part selection')
  await page.screenshot({path:resolve(out,'reextract-candidate-1440.png')})
  await page.setViewportSize({width:390,height:1000});await page.screenshot({path:resolve(out,'reextract-candidate-390.png')})
  check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Mobile extraction comparison introduces no document overflow')
  const listeningBefore=JSON.stringify(record.draft.listening)
  await extractionDialog.locator('.candidate-part-choices').getByLabel('作文',{exact:true}).check()
  await extractionDialog.getByRole('button',{name:'采用所选板块',exact:true}).click()
  await page.waitForFunction(()=>document.querySelector('.admin-inline-notice')?.textContent.includes('所选板块已更新为候选内容'))
  check(JSON.stringify(requests.filter(value=>value.kind==='adopt').at(-1).data.parts)==='["writing"]'&&record.draft.writing.directions==='Candidate extracted with marker.'&&JSON.stringify(record.draft.listening)===listeningBefore,'Adoption writes only the explicitly selected candidate part')
  check(JSON.stringify(record.published)===publishedSnapshot,'Adopting candidate changes stays in draft')
  await extractionDialog.getByRole('button',{name:'关闭重新提取窗口',exact:true}).click();await extractionDialog.waitFor({state:'hidden'})
  check(errors.length===0,'No browser errors or unintended live mutations')
  await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:true,checks,errors,requests},null,2),'utf8')
  console.log(`PASS: ${checks.length} admin carousel browser checks`)
}catch(error){await page.screenshot({path:resolve(out,'failure.png')});await writeFile(resolve(out,'browser-report.json'),JSON.stringify({passed:false,checks,errors,error:String(error)},null,2),'utf8');throw error}
finally{await browser.close()}
