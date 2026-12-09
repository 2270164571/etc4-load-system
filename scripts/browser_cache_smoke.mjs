// Exercise normal refresh with a warm browser cache and changed child modules.
import {createServer} from 'node:http'
import {mkdtemp,mkdir,readFile,writeFile,copyFile,rm} from 'node:fs/promises'
import {resolve,dirname,sep} from 'node:path'
import {pathToFileURL} from 'node:url'
import {execFileSync} from 'node:child_process'
const {chromium}=await import(pathToFileURL('C:/Users/xhx/AppData/Local/ms-playwright-go/1.57.0/package/index.mjs').href)
const root=resolve('.'),tempRoot=resolve(root,'temp'),out=resolve(root,'output/workbench-qa/cache')
const fixture=await mkdtemp(resolve(tempRoot,'frontend-cache-'))
const checks=[],errors=[]
const check=(value,message)=>{if(!value)throw Error(message);checks.push(message)}
const file=async(path,text)=>{const target=resolve(fixture,path);await mkdir(dirname(target),{recursive:true});await writeFile(target,text)}
const build=()=>execFileSync(process.execPath,[resolve(root,'web/scripts/build.mjs'),fixture],{encoding:'utf8'})
const entry=async()=>/src="([^"]+\.js)"/.exec(await readFile(resolve(fixture,'dist/index.html'),'utf8'))[1]
let browser,server
try{
 await mkdir(out,{recursive:true})
 await file('src/main.ts',"import {label} from './label'\nimport './screen.css'\ndocument.querySelector('#app')!.textContent=label\n")
 await file('src/label.ts',"export const label='旧版内容'\n")
 await file('src/screen.css','body{background:rgb(240,240,240)}')
 await file('index.html','<!doctype html><html><body><div id="app"></div><script type="module" src="/src/main.ts"></script></body></html>')
 for(const name of ['vue/dist/vue.runtime.esm-browser.prod.js','vue-router/dist/vue-router.esm-browser.prod.js']){
  const target=resolve(fixture,'node_modules',name)
  await mkdir(dirname(target),{recursive:true})
  await copyFile(resolve(root,'web/node_modules',name),target)
 }
 build()
 const first=await entry()
 server=createServer(async(req,res)=>{
  try{
   const path=new URL(req.url,'http://localhost').pathname
   const target=resolve(fixture,'dist',path==='/'?'index.html':'.'+path)
   if(!target.startsWith(resolve(fixture,'dist')+sep)){res.writeHead(404).end();return}
   const body=await readFile(target)
   res.setHeader('Cache-Control',path==='/'?'no-cache':'public, max-age=31536000, immutable')
   res.setHeader('Content-Type',target.endsWith('.js')?'text/javascript':target.endsWith('.css')?'text/css':'text/html; charset=utf-8')
   res.end(body)
  }catch{res.writeHead(404).end()}
 })
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
 browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
 const page=await browser.newPage()
 page.on('pageerror',error=>errors.push(error.message))
 await page.goto(`http://127.0.0.1:${server.address().port}/`,{waitUntil:'networkidle'})
 check(await page.locator('#app').innerText()==='旧版内容','Browser first loads the old child module')
 build()
 check(await entry()===first,'An unchanged rebuild keeps the same resource version')
 await page.reload({waitUntil:'networkidle'})
 check(await page.locator('#app').innerText()==='旧版内容','Baseline normal refresh works with a warm resource cache')
 await file('src/label.ts',"export const label='新版颜色图例'\n")
 build()
 const second=await entry()
 check(second!==first,'Changing only an imported child versions the unchanged entry')
 await page.reload({waitUntil:'networkidle'})
 check(await page.locator('#app').innerText()==='新版颜色图例','Normal refresh loads the updated child without clearing browser cache')
 await file('src/screen.css','body{background:rgb(229,242,233)}')
 build()
 check(await entry()!==second,'A stylesheet-only change also changes the resource version')
 await page.reload({waitUntil:'networkidle'})
 check(await page.evaluate(()=>getComputedStyle(document.body).backgroundColor)==='rgb(229, 242, 233)','Normal refresh displays updated styles with cached old resources retained')
 check(errors.length===0,'No browser runtime errors during rebuilds and refreshes')
 await writeFile(resolve(out,'browser-verification.json'),JSON.stringify({passed:true,checks,errors},null,2))
 process.stdout.write(`Warm-cache refresh checks passed: ${checks.length}\n`)
}finally{
 if(browser)await browser.close()
 if(server)await new Promise(resolve=>server.close(resolve))
 // Only remove the test fixture verified to be inside this project's temp folder.
 if(!fixture.startsWith(tempRoot+sep)||!fixture.split(sep).at(-1).startsWith('frontend-cache-'))throw Error('Unsafe fixture cleanup path')
 await rm(fixture,{recursive:true,force:true})
}
