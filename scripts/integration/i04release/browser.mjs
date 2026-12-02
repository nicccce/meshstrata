import assert from 'node:assert/strict'
import {readFile,writeFile,mkdir,chmod,rename,copyFile} from 'node:fs/promises'
import {writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {X509Certificate,createHash} from 'node:crypto'
import {observeNavigation} from '../i04journey/navigation.mjs'
const input=JSON.parse(await readFile(process.argv[2],'utf8'))
const {root,output,origin}=input
const labels=(await import('data:text/javascript,'+encodeURIComponent(await readFile(resolve(root,'controller/web/src/features/nodes/locales/en.ts'),'utf8')))).default.live
const {chromium}=await import(pathToFileURL(resolve(root,'.local/browser-check/node_modules/playwright/index.mjs')).href)
const cert=new X509Certificate(await readFile(input.web_cert_file))
const spki=createHash('sha256').update(cert.publicKey.export({type:'spki',format:'der'})).digest('base64')
const checks=[],pageErrors=[],responses=[],requests=[],sensitive=[input.password],servedAssets=[],pendingAssets=[],operations=[],timings={}
const readyNodes={};let browser,context,page,navigation,phase='launch',failure
const started=performance.now()
const record=value=>{checks.push(value);writeFileSync(resolve(output,'progress.json'),JSON.stringify({phase,checks}),{mode:0o600});console.log(value)}
const button=name=>page.getByRole('button',{name,exact:true})
const b9button=key=>button(labels[key]),field=key=>page.getByLabel(labels[key],{exact:true})
async function action(name,path,method='POST'){
 const pending=page.waitForResponse(r=>new URL(r.url()).pathname===path&&r.request().method()===method,{timeout:60000})
 await button(name).click();const r=await pending;assert.ok(r.ok(),`UI request status ${r.status()}`)
 return r.status()===204?undefined:r.json()
}
async function screenshot(name){await page.screenshot({path:resolve(output,name+'.png'),fullPage:true})}
async function atomic(path,value){await writeFile(path+'.tmp',JSON.stringify(value),{mode:0o600});await rename(path+'.tmp',path)}
async function waitInstallation(name){
 const deadline=performance.now()+180000
 while(performance.now()<deadline){
  try{const result=JSON.parse(await readFile(resolve(output,'install-result-'+name+'.json'),'utf8'));assert.equal(result.result,'pass','exact page installation command failed');return result.proof}catch(error){if(!['ENOENT'].includes(error.code)&&error.name!=='SyntaxError')throw error}
  await page.waitForTimeout(200)
 }
 throw new Error('local installer handoff budget expired')
}
function instrument(){
 const prototype=Object.getPrototypeOf(page.locator('body'));let depth=0
 for(const method of ['click','fill','check','uncheck','selectOption']){
  const original=prototype[method]
  prototype[method]=async function(...args){
   const outer=depth++===0;let metadata={label:'unavailable'},success=false
   try{
    if(outer)metadata=await this.evaluate(e=>({label:(e.getAttribute('aria-label')||e.labels?.[0]?.textContent||e.textContent||e.id||e.tagName).trim().slice(0,160),type:e.getAttribute('type')}))
    const result=await original.apply(this,args);success=true;return result
   }finally{
    depth--
    if(outer){const entry={method,phase,...metadata,success};if(method==='fill'||method==='selectOption')entry.entered=metadata.type==='password'||args[0]===input.password?'[secret omitted]':args[0];operations.push(entry)}
   }
  }
 }
}
const sharedLabels=(await import('data:text/javascript,'+encodeURIComponent(await readFile(resolve(root,'controller/web/src/features/routes/locales/en.ts'),'utf8')))).default.live
const subs={};let seq=0
async function bridge(step,data={}){
 const index=++seq;await atomic(resolve(output,`request-${index}.json`),{step,...data})
 const deadline=performance.now()+180000
 while(performance.now()<deadline){
  try{const r=JSON.parse(await readFile(resolve(output,`response-${index}.json`),'utf8'));assert.equal(r.result,'pass','native assertion failed at '+step);return r}catch(e){if(e.code!=='ENOENT'&&e.name!=='SyntaxError')throw e}
  await page.waitForTimeout(150)
 }throw new Error('native bridge bounded wait '+step)
}
async function probe(platform){
 phase='ui_invalid_range_recovery_'+platform
 await page.getByRole('link',{name:'Nodes',exact:true}).first().click()
 await page.getByRole('link',{name:labels.add,exact:true}).click()
 const name='Release delta '+platform
 await field('name').fill(name);await field('controlAddress').fill('127.0.0.1');await field('address').fill('127.0.0.1')
 const material=await action(labels.create,'/api/v1/nodes');sensitive.push(material.token)
 await page.getByRole('heading',{name,exact:true}).waitFor();await b9button('generate').waitFor()
 await field('system').selectOption(platform==='alpine'?'openrc':'systemd')
 for(const [key,value]of Object.entries({listen:'127.0.0.1',advertised:'127.0.0.1',first:'24000',last:'24003',requested:'0',destination:input.reality_destination,names:'test.local',bootstrap:'127.0.0.1',resolvers:'127.0.0.1',canary:'127.0.0.1',canaryPort:String(input.canary_port)}))await field(key).fill(value)
 const before={hash:new URL(page.url()).hash,heading:await page.locator('h1').innerText()}
 await field('first').fill('24004');await field('last').fill('24003');await page.waitForTimeout(300)
 assert.equal(await page.locator('h1').innerText(),before.heading);assert.equal(new URL(page.url()).hash,before.hash)
 assert.equal(await field('first').inputValue(),'24004');assert.equal(await field('last').inputValue(),'24003')
 await field('first').fill('24000');await field('last').fill('24003')
 assert.equal(await page.locator('h1').innerText(),before.heading);assert.equal(await field('destination').inputValue(),input.reality_destination)
 await page.getByLabel(new RegExp(labels.approveChoices)).check()
 const plan=await action(labels.generate,`/api/v1/nodes/${material.node_id}/setup-plan`)
 assert.equal(plan.choices.pool_first,24000);assert.equal(plan.choices.pool_last,24003)
 const fingerprint=createHash('sha256').update(new X509Certificate(material.ca_pem).raw).digest('hex');assert.equal(fingerprint,material.ca_fingerprint)
 for(const [key,value]of Object.entries({controller:input.node_origin,trustKey:'/trusted/release.pub',trustHash:input.key_sha256,installerHash:input.installer_sha256,caFile:'/trusted/controller-ca.pem',caFingerprint:fingerprint,apiEndpoint:new URL(origin).host,protectEndpoints:'127.0.0.1:1999',inputFile:'/secure/node-setup.input'}))await field(key).fill(value)
 await field('approveTrust').check();const displayed=await field('command').inputValue();await b9button('copyCommand').click()
 const copied=await page.evaluate(()=>navigator.clipboard.readText());assert.equal(copied,displayed);assert.ok(copied.includes('--installer-sha256')&&copied.includes(input.installer_sha256));assert.ok(!copied.includes(material.token))
 await field('approveInput').check();const pending=page.waitForEvent('download');await b9button('downloadInput').click();const file=resolve(output,platform+'-node-setup.input');await(await pending).saveAs(file);await chmod(file,0o600)
 const raw=JSON.parse(await readFile(file,'utf8'));assert.deepEqual(raw.plan,plan);assert.equal(raw.enrollment_token,material.token)
 await writeFile(resolve(output,platform+'-command.txt'),copied,{mode:0o600})
 await bridge('frozen_input_gate',{platform,input_file:file,command_file:resolve(output,platform+'-command.txt')})
 record(platform+'_real_https_invalid_range_retains_form_recovered_plan_exact_copy_and_frozen_input_gate')
 await screenshot('delta-'+platform)
}
async function createSubscription(name){
 phase='ui_create_subscription_'+name
 await page.getByRole('link',{name:'Subscriptions',exact:true}).first().click()
 await page.getByRole('heading',{name:'Subscriptions',exact:true}).waitFor()
 await page.getByRole('link',{name:'Create',exact:true}).click()
 await page.locator('input[maxlength="100"]').fill('Release subscription '+name)
 const expiry=new Date(Date.now()+2*3600000);await page.locator('input[type=datetime-local]').fill(new Date(expiry.getTime()+8*3600000).toISOString().slice(0,16))
 await page.getByRole('checkbox',{name:/Journey dual REALITY/}).check()
 if(name==='A'){
  await page.getByRole('checkbox',{name:/I confirm a new safe default profile/}).check();await action('Create confirmed default profile','/api/v1/rule-profiles')
 }else await page.getByRole('button',{name:/^Select /}).last().click()
 await page.getByLabel('Bootstrap resolvers',{exact:true}).fill('192.0.2.53');await page.getByLabel('Proxy server resolvers',{exact:true}).fill('192.0.2.53');await page.getByLabel('Business resolvers',{exact:true}).fill('https://192.0.2.53/dns-query')
 await button('Review exact input').click();const sub=await action('Save and validate','/api/v1/subscriptions');await page.getByRole('heading',{name:sub.name,exact:true}).waitFor()
 let current
 for(let i=0;i<70;i++){
  current=await action('Read',`/api/v1/subscriptions/${sub.id}`,'GET');if(current.sync==='confirmed')break
  assert.notEqual(current.sync,'failed');await page.waitForTimeout(750)
 }
 assert.equal(current.sync,'confirmed');assert.equal(current.entries.length,1);assert.ok(Date.parse(current.expires_at)>Date.now()+3600000)
 const p=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/subscriptions/${sub.id}/download-link`&&r.request().method()==='POST');await button('Copy URL').click();const response=await(await p).json()
 await page.getByText('URL copied and cleared from this page. The clipboard holds the capability.',{exact:true}).waitFor()
 const copied=await page.evaluate(()=>navigator.clipboard.readText());sensitive.push(copied);assert.equal(copied,response.download_url);assert.equal(new URL(copied).origin,origin);assert.equal(new URL(copied).protocol,'https:')
 assert.ok(!(await page.locator('body').innerText()).includes(copied));assert.ok(!(await page.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}))).includes(copied))
 await writeFile(resolve(output,'url-'+name+'.txt'),copied,{mode:0o600});subs[name]=current
 await atomic(resolve(output,'sub-'+name+'.json'),current)
 record(name+'_ui_created_valid_distinct_subscription_shared_published_route_confirmed_and_explicit_https_clipboard')
}
async function revoke(name){
 phase='ui_revoke_'+name
 await page.getByRole('link',{name:'Subscriptions',exact:true}).first().click();await page.getByRole('link',{name:subs[name].name,exact:true}).click()
 await button('Revoke and delete subscription').click();await page.getByLabel('Confirm the reviewed action and impact.',{exact:true}).check()
 const deleted=await action('Confirm action',`/api/v1/subscriptions/${subs[name].id}`,'DELETE');assert.ok(deleted.revoked_at||deleted.revision>subs[name].revision)
 await bridge('revoke_'+name,{id:subs[name].id});await action('Read',`/api/v1/subscriptions/${subs[name].id}`,'GET')
 await screenshot('revoked-'+name);record(name+'_explicit_ui_delete_real_cleanup_receipt_download_and_forwarding_denied')
}
try{
 await mkdir(resolve(output,'downloads'),{mode:0o700})
 browser=await chromium.launch({headless:true,executablePath:resolve(root,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),downloadsPath:resolve(output,'downloads'),args:['--no-sandbox',`--ignore-certificate-errors-spki-list=${spki}`]})
 context=await browser.newContext({viewport:{width:1280,height:900},locale:'en-US',timezoneId:'Asia/Shanghai',acceptDownloads:true,permissions:['clipboard-read','clipboard-write']})
 page=await context.newPage();page.setDefaultTimeout(30000);instrument();navigation=observeNavigation(page,origin)
 page.on('dialog',async d=>d.accept());page.on('pageerror',()=>pageErrors.push('pageerror'))
 page.on('response',async r=>{const path=new URL(r.url()).pathname
  if(path.startsWith('/assets/')){pendingAssets.push((async()=>{const digest=createHash('sha256').update(await r.body()).digest('hex');servedAssets.push({path,status:r.status(),sha256:digest,matches_announced:input.frontend_asset_sha256[path.slice(1)]===digest})})().catch(()=>servedAssets.push({path,status:r.status(),body_unavailable:true})));return}
  if(path==='/api/v1/auth/session'){try{const v=await r.json();if(v.csrf_token)sensitive.push(v.csrf_token)}catch{};return}
  if(path.startsWith('/api/v1/')&&!path.includes('/auth/'))requests.push({method:r.request().method(),path:path.replace(/\/(?:node|route|sub|profile|task|policy|target)_[a-f0-9]+/g,'/:id'),status:r.status()})
 })
 phase='normal_https_login';await page.goto(origin+'/');await page.locator('#live-account').fill(input.username);await page.locator('#live-password').fill(input.password);await action('Sign in','/api/v1/auth/login');await page.getByRole('heading',{name:'Overview',exact:true}).waitFor();record('final_candidate_normal_https_login')
 if(input.resume_journey){
  for(const name of ['A','B']){subs[name]=JSON.parse(await readFile(resolve(input.resume_journey,'browser/sub-'+name+'.json'),'utf8'));await copyFile(resolve(input.resume_journey,'browser/url-'+name+'.txt'),resolve(output,'url-'+name+'.txt'));await copyFile(resolve(input.resume_journey,'browser/sub-'+name+'.json'),resolve(output,'sub-'+name+'.json'))}
  record('resume_prior_final_candidate_ui_delta_create_copy_and_baseline_prefix_evidence_retained')
 }else{await probe('ubuntu');await probe('alpine');await createSubscription('A');await createSubscription('B')}
 assert.notEqual(subs.A.id,subs.B.id);assert.notEqual(subs.A.entries[0].identity_id,subs.B.entries[0].identity_id);assert.notEqual(subs.A.entries[0].port,subs.B.entries[0].port);assert.deepEqual(subs.A.entries[0].route,subs.B.entries[0].route)
 await bridge(input.resume_journey?'resume_baseline':'native_baseline',{subscriptions:{A:subs.A.id,B:subs.B.id},route:subs.A.entries[0].route})
 if(input.resume_journey){phase='resume_actual_prior_ui_revoke_A';await bridge('revoke_A',{id:subs.A.id});record('prior_actual_ui_A_delete_read_current_cleanup_native_denial_and_B_survival')}else await revoke('A');await revoke('B')
 phase='ui_archive_last_publication_reference'
 await page.getByRole('link',{name:'Routes',exact:true}).first().click();await page.getByRole('link',{name:'Journey dual REALITY',exact:true}).click()
 await button(sharedLabels.references).click();await page.getByLabel(sharedLabels.archiveConfirm,{exact:true}).check()
 const archived=await action(sharedLabels.archive,`/api/v1/routes/${subs.A.entries[0].route.id}`,'DELETE');assert.equal(archived.archived,true);assert.equal(archived.cleanup,'pending')
 await bridge('archive_last_reference',{route:subs.A.entries[0].route})
 record('ui_route_archive_last_reference_actual_worker_cleanup_receipt_internal_ports_released')
 phase='normal_restart_no_resurrection';await bridge('restart_no_resurrection');record('same_candidate_normal_controller_and_both_service_restart_no_authorization_or_listener_resurrection')
 await Promise.all(pendingAssets);assert.equal(pageErrors.length,0);assert.ok(servedAssets.every(a=>a.status===200&&a.matches_announced));record('all_actual_served_assets_match_final_candidate_no_pageerror')
}catch(error){
 failure={first_step:phase,type:error.name};process.exitCode=1
 let value=String(error.stack);for(const secret of sensitive.filter(Boolean))value=value.replaceAll(secret,'[redacted]');value=value.replace(/https?:\/\/[^\s"'<>]+/g,'[URL redacted]');await writeFile(resolve(output,'private-error.txt'),value,{mode:0o600})
 if(page)await screenshot('failed-step').catch(()=>{});if(navigation)await navigation.snapshot('first_failure').catch(()=>{})
}finally{
 if(context)for(const cookie of await context.cookies())sensitive.push(cookie.value)
 await Promise.all(pendingAssets);await writeFile(resolve(output,'browser-secrets.json'),JSON.stringify({secrets_base64:sensitive.filter(Boolean).map(v=>Buffer.from(v).toString('base64'))}),{mode:0o600})
 await writeFile(resolve(output,'navigation.json'),JSON.stringify(navigation?.events??[],null,2),{mode:0o600})
 const counts={};for(const op of operations.filter(o=>o.success))counts[op.method]=(counts[op.method]??0)+1
 await writeFile(resolve(output,'browser-result.json'),JSON.stringify({result:failure?'fail':'pass',failure,checks,full_ui_seconds:Math.round((performance.now()-started)/10)/100,operations,operation_counts:counts,operation_definition:'successful top-level Playwright click/fill/check/selectOption calls; excludes native bridge, no human-speed claim',requests,pageErrors,servedAssets},null,2),{mode:0o600});await browser?.close()
}
