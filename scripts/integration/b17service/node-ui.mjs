import assert from 'node:assert/strict'
import {readFile,writeFile,mkdir,chmod} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {X509Certificate,createHash} from 'node:crypto'
const input=JSON.parse(await readFile(process.argv[2],'utf8'));const{root,output,origin}=input
const labels=(await import('data:text/javascript,'+encodeURIComponent(await readFile(resolve(root,'controller/web/src/features/nodes/locales/en.ts'),'utf8')))).default.live
const{chromium}=await import(pathToFileURL(resolve(root,'.local/browser-check/node_modules/playwright/index.mjs')).href)
const cert=new X509Certificate(await readFile(input.web_cert_file));const spki=createHash('sha256').update(cert.publicKey.export({type:'spki',format:'der'})).digest('base64')
const sensitive=[input.password],checks=[],assets=[],pending=[],pageErrors=[];let browser,page,phase='normal_https_ui_login',failure
const record=s=>{checks.push(s);console.log(s)}
try{
 await mkdir(resolve(output,'downloads'),{mode:0o700});browser=await chromium.launch({headless:true,executablePath:resolve(root,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),downloadsPath:resolve(output,'downloads'),args:['--no-sandbox',`--ignore-certificate-errors-spki-list=${spki}`]})
 const context=await browser.newContext({viewport:{width:1280,height:900},locale:'en-US',acceptDownloads:true,permissions:['clipboard-read','clipboard-write']});page=await context.newPage();page.setDefaultTimeout(30000)
 const button=name=>page.getByRole('button',{name,exact:true}),field=key=>page.getByLabel(labels[key],{exact:true})
 async function action(name,path){const p=page.waitForResponse(r=>new URL(r.url()).pathname===path&&r.request().method()==='POST');await button(name).click();const r=await p;assert.ok(r.ok(),'UI action failed status '+r.status());return r.status()===204?null:r.json()}
 page.on('pageerror',()=>pageErrors.push('pageerror'));page.on('dialog',d=>d.accept());page.on('response',r=>{const path=new URL(r.url()).pathname;if(path.startsWith('/assets/'))pending.push((async()=>{const digest=createHash('sha256').update(await r.body()).digest('hex');assets.push({path,status:r.status(),sha256:digest,matches_candidate:input.frontend_asset_sha256[path.slice(1)]===digest})})())})
 await page.goto(origin+'/');await page.locator('#live-account').fill('admin');await page.locator('#live-password').fill(input.password);await action('Sign in','/api/v1/auth/login');await page.getByRole('heading',{name:'Overview',exact:true}).waitFor();record('installed_Controller_service_normal_real_UI_https_login')
 phase='ui_issue_current_plan_and_restricted_download'
 await page.getByRole('link',{name:'Nodes',exact:true}).first().click();await page.getByRole('link',{name:labels.add,exact:true}).click();await field('name').fill('B17 BOTH '+input.platform);await field('controlAddress').fill('127.0.0.1');await field('address').fill('127.0.0.1')
 const material=await action(labels.create,'/api/v1/nodes');sensitive.push(material.token);await page.getByRole('heading',{name:'B17 BOTH '+input.platform,exact:true}).waitFor();await button(labels.generate).waitFor();await field('system').selectOption(input.platform==='ubuntu'?'systemd':'openrc')
 for(const[key,value]of Object.entries({listen:'127.0.0.1',advertised:'127.0.0.1',first:String(input.pool),last:String(input.pool+3),requested:'0',destination:input.destination,names:'test.local',bootstrap:'127.0.0.1',resolvers:'127.0.0.1',canary:'127.0.0.1',canaryPort:String(input.canary)}))await field(key).fill(value)
 await page.getByLabel(new RegExp(labels.approveChoices)).check();const plan=await action(labels.generate,`/api/v1/nodes/${material.node_id}/setup-plan`)
 const fingerprint=createHash('sha256').update(new X509Certificate(material.ca_pem).raw).digest('hex');assert.equal(fingerprint,material.ca_fingerprint)
 for(const[key,value]of Object.entries({controller:input.node_origin,trustKey:'/candidate/review-key.pub',trustHash:input.product_key_sha256,installerHash:input.installer_sha256,caFile:'/secure/node-control-ca.pem',caFingerprint:fingerprint,apiEndpoint:new URL(origin).host,protectEndpoints:new URL(input.node_origin).host,inputFile:'/secure/node-setup.input'}))await field(key).fill(value)
 await field('approveTrust').check();await field('approveInput').check();const download=page.waitForEvent('download');await button(labels.downloadInput).click();const path=resolve(output,'node-setup.input');await(await download).saveAs(path);await chmod(path,0o600)
 const generated=JSON.parse(await readFile(path,'utf8'));assert.deepEqual(generated.plan,plan);assert.equal(generated.enrollment_token,material.token)
 await writeFile(resolve(output,'node-control-ca.pem'),material.ca_pem,{mode:0o600});await writeFile(resolve(output,'node-data.json'),JSON.stringify({node_id:material.node_id,revision:material.revision,plan,ca_fingerprint:fingerprint,input_sha256:createHash('sha256').update(await readFile(path)).digest('hex')}),{mode:0o600});record('real_UI_created_node_explicit_plan_trust_approval_downloaded_unchanged_private_input')
 assert.ok(!(await page.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}))).includes(material.token));await Promise.all(pending);assert.equal(pageErrors.length,0);assert.ok(assets.every(a=>a.status===200&&a.matches_candidate));record('actual_served_node_UI_assets_match_fixed_B16_candidate_no_pageerror')
 for(const c of await context.cookies())sensitive.push(c.value)
}catch(error){failure={first_step:phase,type:error.name};process.exitCode=1;let raw=String(error.stack);for(const s of sensitive.filter(Boolean))raw=raw.replaceAll(s,'[redacted]');await writeFile(resolve(output,'private-error.txt'),raw,{mode:0o600});await page?.screenshot({path:resolve(output,'failure.png'),fullPage:true}).catch(()=>{})}
finally{await Promise.all(pending).catch(()=>{});await writeFile(resolve(output,'secrets.json'),JSON.stringify({values:sensitive.filter(Boolean).map(s=>Buffer.from(s).toString('base64'))}),{mode:0o600});await writeFile(resolve(output,'result.json'),JSON.stringify({result:failure?'fail':'pass',failure,checks,assets,pageErrors},null,2),{mode:0o600});await browser?.close()}
