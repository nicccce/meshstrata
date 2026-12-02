import assert from 'node:assert/strict'
import {readFile,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {X509Certificate,createHash} from 'node:crypto'
import {observeNavigation} from './navigation.mjs'
const input=JSON.parse(await readFile(process.argv[2],'utf8'))
const {root,private_root:output,origin}=input
const {chromium}=await import(pathToFileURL(resolve(root,'.local/browser-check/node_modules/playwright/index.mjs')).href)
const cert=new X509Certificate(await readFile(input.web_cert_file))
const spki=createHash('sha256').update(cert.publicKey.export({type:'spki',format:'der'})).digest('base64')
const browser=await chromium.launch({headless:true,executablePath:resolve(root,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),args:['--no-sandbox',`--ignore-certificate-errors-spki-list=${spki}`]})
const cases=[]
try{
 for(const kind of ['new_clean','existing_published_edit_clean','new_name_changed']){
  const context=await browser.newContext({viewport:{width:1280,height:900},locale:'en-US'})
  const page=await context.newPage();page.setDefaultTimeout(12000)
  const observation=observeNavigation(page,origin),nativeDialogs=[]
  page.on('dialog',async d=>{nativeDialogs.push(d.type());await d.accept()})
  let phase='login',failure
  try{
   await page.goto(origin+'/')
   await page.locator('#live-account').fill(input.username);await page.locator('#live-password').fill(input.password)
   await page.getByRole('button',{name:'Sign in',exact:true}).click()
   await page.getByRole('heading',{name:'Overview',exact:true}).waitFor()
   await page.getByRole('link',{name:'Routes',exact:true}).first().click()
   phase='editor_entry'
   if(kind==='existing_published_edit_clean'){
    await page.getByRole('link',{name:'Journey dual REALITY',exact:true}).click()
    await page.getByRole('link',{name:'Edit server draft',exact:true}).click()
   }else await page.getByRole('link',{name:'Create route',exact:true}).click()
   await page.getByRole('heading',{name:'Route draft and publication',exact:true}).waitFor()
   await page.waitForTimeout(300)
   if(kind==='new_name_changed')await page.locator('input[maxlength="128"]').first().fill('Navigation probe memory-only name')
   await observation.snapshot('before_sidebar_subscriptions_click')
   phase='sidebar_subscriptions'
   await page.getByRole('link',{name:'Subscriptions',exact:true}).first().click()
   await observation.snapshot('immediately_after_click')
   await page.waitForTimeout(1500)
   const after=await observation.snapshot('after_1500ms')
   await page.screenshot({path:resolve(output,kind+'.png')})
   const discard=page.getByRole('button',{name:'Discard and leave',exact:true})
   if(await discard.isVisible()){
    await discard.click();await page.waitForTimeout(500);await observation.snapshot('after_explicit_discard')
   }else if(!after.headings.includes('Subscriptions')){
    await page.waitForTimeout(4000);await observation.snapshot('after_5500ms')
   }
  }catch(error){failure={phase,type:error.name}}
  cases.push({kind,failure,nativeDialogs,events:observation.events})
  await context.close()
 }
}finally{
 await browser.close()
 await writeFile(resolve(output,'nav-observation.json'),JSON.stringify({scope:'own copied Controller database, new loopback ports; no Agents, API writes other than auth, router injection, direct route navigation or reload',cases},null,2)+'\n',{mode:0o600})
}
