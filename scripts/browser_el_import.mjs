import {mkdir, writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
const {chromium} = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE || 'C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const base = process.env.EL_QA_URL || 'http://127.0.0.1:8773'
const out = resolve('output/workbench-qa/el-import')
await mkdir(out, {recursive:true})
const browser = await chromium.launch({headless:true, executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
const page = await browser.newPage({viewport:{width:1366,height:900}})
const checks = [], errors = [], geometry = []
page.on('pageerror', error => errors.push(error.message))
function check(value, message) { if (!value) throw new Error(message); checks.push(message) }
async function current() { return page.evaluate(async () => (await (await fetch('/api/el/imports/' + sessionStorage.getItem('el-task'))).json())) }
async function settled() {
  await page.waitForFunction(async () => {
    const id = sessionStorage.getItem('el-task')
    if (!id) return false
    const task = await (await fetch('/api/el/imports/' + id)).json()
    return !['preparing','importing'].includes(task.status)
  }, {}, {timeout:20000})
  await page.waitForFunction(() => !document.querySelector('.el-task-status progress'), {}, {timeout:10000})
}
try {
  await page.goto(base, {waitUntil:'networkidle'})
  await page.getByRole('checkbox', {name:'选择 2025.06 四级 · 第 1 套', exact:true}).check()
  await page.getByRole('button', {name:'下一步：配置与导出'}).click()
  await page.getByRole('button', {name:'导入到 EL', exact:true}).click()
  await page.locator('.el-dialog[open]').waitFor()
  check(await page.locator('.el-preparation input[type=checkbox]').count() === 4, 'Only three reading parts plus the answer preparation option are offered')
  await page.getByRole('button', {name:'准备 1 套文章', exact:true}).click()
  await settled()
  let task = await current()
  check(task.items.length === 4 && task.items.every(i=>i.status === 'READY'), 'A complete paper prepares four independent articles including C without questions')
  check((await page.locator('.el-prose').innerText()) === 'Students study every day and work carefully.', 'Word-bank choices fill the article before preview')
  check((await page.locator('.el-answer-source').innerText()).includes('AI 参考答案'), 'Generated answer source is visible')
  await page.locator('.el-article-row').nth(1).click()
  check((await page.locator('.el-prose').innerText()).includes('Teachers receive training.') && !(await page.locator('.el-prose').innerText()).includes('[A]'), 'Matching exports the article without paragraph labels')
  await page.getByLabel('EL 网关地址', {exact:true}).fill(base + '/mock-el')
  await page.getByLabel('EL 账号', {exact:true}).fill('qa-user')
  await page.getByLabel('EL 密码', {exact:true}).fill('bad-password')
  await page.getByRole('button', {name:'登录 EL', exact:true}).click()
  await page.locator('.el-error').waitFor()
  check((await page.locator('.el-error').innerText()).includes('账号密码错误'), 'Gateway login error is actionable')
  await page.getByLabel('EL 密码', {exact:true}).fill('qa-password')
  await page.getByRole('button', {name:'登录 EL', exact:true}).click()
  await page.locator('.el-connected').waitFor()
  check((await page.locator('.el-connected').innerText()).includes('个人文章'), 'Login displays the account destination')
  await page.getByRole('button', {name:'导入 4 篇文章', exact:true}).click()
  await settled()
  task = await current()
  check(task.items.filter(i=>i.status === 'CREATED').length === 3 && task.items.filter(i=>i.status === 'FAILED').length === 1, 'Partial failure retains successful article results')
  await page.getByRole('button', {name:'继续 / 重试 1 篇', exact:true}).click()
  await settled()
  task = await current()
  check(task.items.every(i=>i.status === 'CREATED'), 'Failed article can be retried independently')
  let protocol = await (await page.request.get(base + '/qa/state')).json()
  check(protocol.batches.map(b=>b.length).join(',') === '4,1', 'Retry sends only the failed article over actual HTTP')
  check(protocol.batches[0].every(i=>typeof i.article.examTags === 'string' && !i.article.originalText.includes('__') && !('questions' in i.article)), 'Gateway receives pure prose and correctly encoded tag fields')
  await page.getByRole('button', {name:'准备 1 套文章', exact:true}).click()
  await settled()
  await page.getByRole('button', {name:'导入 4 篇文章', exact:true}).click()
  await settled()
  task = await current()
  check(task.items.every(i=>i.status === 'SKIPPED_DUPLICATE'), 'A second import displays duplicates separately')
  check((await page.locator('.el-article-preview').innerText()).includes('不代表该文章已归当前账号所有'), 'Duplicate ownership is explained accurately')
  for (const viewport of [{width:1366,height:900}, {width:375,height:812}, {width:812,height:375}]) {
    await page.setViewportSize(viewport)
    await page.locator('.el-article-row').nth(3).click()
    await page.locator('.el-article-preview').scrollIntoViewIfNeeded()
    const frame = await page.locator('.el-dialog').evaluate(el=>{
      const box=el.getBoundingClientRect(), footer=el.querySelector('.el-footer').getBoundingClientRect()
      return {left:box.left,right:box.right,bottom:box.bottom,width:innerWidth,height:innerHeight,
        footerTop:footer.top,footerBottom:footer.bottom,scroll:el.scrollWidth,client:el.clientWidth}
    })
    geometry.push({viewport,frame})
    check(frame.left>=0 && frame.right<=frame.width+1 && frame.bottom<=frame.height+1 && frame.scroll<=frame.client+1, `Dialog fits ${viewport.width}×${viewport.height} without horizontal scrolling`)
    check(frame.footerTop>=0 && frame.footerBottom<=frame.height+1, `Import controls remain visible at ${viewport.width}×${viewport.height}`)
    await page.screenshot({path:resolve(out, `el-import-${viewport.width}.png`)})
  }
  await page.keyboard.press('Escape')
  check(await page.locator('.el-dialog').count() === 0, 'Escape dismisses the protected dialog')
  await page.reload({waitUntil:'networkidle'})
  await page.getByRole('button', {name:'导入到 EL', exact:true}).click()
  await page.locator('.el-connected').waitFor()
  await page.locator('.el-article-row').first().waitFor()
  check((await current()).id === task.id, 'Reload restores the latest task and memory-backed login')
  check(!(await page.locator('.el-dialog').innerText()).includes('qa-access'), 'EL tokens are absent from rendered UI')
  await page.getByRole('button', {name:'切换账号', exact:true}).click()
  await page.locator('.el-login').waitFor()
  check(await page.getByLabel('EL 密码', {exact:true}).inputValue() === '', 'Logout clears the account form password')
  check(errors.length === 0, 'No browser runtime errors')
  await writeFile(resolve(out,'browser-report.json'), JSON.stringify({checks,errors,geometry},null,2))
  console.log(JSON.stringify({passed:checks.length,errors,screenshots:[1366,375,812].map(w=>`el-import-${w}.png`)}))
} finally { await browser.close() }
