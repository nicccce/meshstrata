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
async function node(name,next){
 const begin=performance.now();phase='ui_create_'+name
 await page.getByRole('link',{name:'Nodes',exact:true}).first().click()
 await page.getByRole('link',{name:labels.add,exact:true}).click()
 await field('name').fill('Install journey '+name)
 await field('controlAddress').fill('127.0.0.1');await field('address').fill('127.0.0.1')
 const material=await action(labels.create,'/api/v1/nodes');sensitive.push(material.token)
 const path='/api/v1/nodes/'+material.node_id
 await page.getByRole('heading',{name:'Install journey '+name,exact:true}).waitFor()
 await b9button('generate').waitFor()
 await page.getByLabel(labels.system).selectOption(name==='alpine'?'openrc':'systemd')
 phase='ui_plan_'+name
 for(const [key,value] of Object.entries({listen:'127.0.0.1',advertised:'127.0.0.1',first:String(input.pools[name]),last:String(input.pools[name]+3),requested:'0',destination:input.reality_destination,names:'test.local',bootstrap:'127.0.0.1',resolvers:'127.0.0.1',canary:'127.0.0.1',canaryPort:String(input.canary_port)}))await field(key).fill(value)
 if(next){await b9button('loadNext').click();await field('nextNodes').selectOption([next.id])}
 await page.getByLabel(new RegExp(labels.approveChoices)).check()
 const plan=await action(labels.generate,path+'/setup-plan')
 assert.deepEqual(plan.choices.allowed_next_nodes,next?[next.id]:[])
 const fingerprint=createHash('sha256').update(new X509Certificate(material.ca_pem).raw).digest('hex')
 assert.equal(fingerprint,material.ca_fingerprint)
 phase='ui_public_command_and_sensitive_download_'+name
 for(const [key,value] of Object.entries({controller:input.node_origin,trustKey:'/trusted/release.pub',trustHash:input.key_sha256,installerHash:input.installer_sha256,caFile:'/trusted/controller-ca.pem',caFingerprint:fingerprint,apiEndpoint:new URL(origin).host,protectEndpoints:'127.0.0.1:1999',inputFile:'/secure/node-setup.input'}))await field(key).fill(value)
 await field('approveTrust').check();const publicCommand=await field('command').inputValue()
 assert.ok(!publicCommand.includes(material.token));assert.ok(publicCommand.includes(input.installer_sha256),'page command missing independently approved installer hash')
 await b9button('copyCommand').click()
 const copied=await page.evaluate(()=>navigator.clipboard.readText());assert.equal(copied,publicCommand,'installation clipboard differs')
 await field('approveInput').check()
 const pending=page.waitForEvent('download');await b9button('downloadInput').click();const download=await pending
 const privateInput=resolve(output,name+'-node-setup.input');await download.saveAs(privateInput);await chmod(privateInput,0o600)
 const generated=JSON.parse(await readFile(privateInput,'utf8'))
 assert.deepEqual(generated.plan,plan);assert.equal(generated.enrollment_token,material.token,'download token mismatch')
 const commandFile=resolve(output,name+'-command.txt'),caFile=resolve(output,name+'-controller-ca.pem')
 await writeFile(commandFile,copied,{mode:0o600});await writeFile(caFile,material.ca_pem,{mode:0o600})
 assert.ok(!(await page.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}))).includes(material.token))
 await atomic(resolve(output,'install-request-'+name+'.json'),{platform:name,node_id:material.node_id,output_dir:input.output_dir,input_file:privateInput,command_file:commandFile,ca_file:caFile,ca_fingerprint:fingerprint})
 record(name+'_ui_created_plan_copied_exact_hash_pinned_command_and_downloaded_input')
 phase='wait_real_install_'+name
 const installed=await waitInstallation(name)
 phase='ui_report_apply_observe_'+name
 await b9button('refresh').click()
 const reportHeading=page.getByRole('heading',{name:labels.status+': '+labels.states.reported,exact:true})
 await reportHeading.waitFor()
 const reported=responses.filter(r=>r.path===path+'/setup'&&r.body.state==='reported').at(-1)?.body
 assert.ok(reported?.report&&reported.plan);assert.equal(reported.prepared,null)
 assert.deepEqual(reported.report,installed.installed.receipt.report)
 await field('approveReport').check()
 const applied=await action(labels.apply,path+'/setup-apply');assert.equal(applied.state,'observing')
 await b9button('observe').click()
 await page.getByRole('link',{name:labels.openRoute,exact:true}).waitFor({timeout:70000})
 const ready=responses.filter(r=>r.path===path+'/setup'&&r.body.state==='ready').at(-1)?.body
 assert.ok(ready?.prepared?.preparation.observation.current)
 assert.equal(ready.node_revision,applied.node_revision)
 timings[name]={add_node_to_ready_seconds:Math.round((performance.now()-begin)/10)/100,installer_seconds:installed.installer_seconds,measurement:'automated UI operations, includes actual PTY installer and explicit report/apply/observe; excludes root/package preparation'}
 const value={id:material.node_id,hop:ready.prepared.hop};readyNodes[name]=value
 await atomic(resolve(output,'ready-'+name+'.json'),value)
 record(name+'_real_report_explicit_ui_apply_observe_current_ready')
 await screenshot('ready-'+name)
 return value
}
async function recoverNode(name){
 phase='ui_recover_'+name;const begin=performance.now()
 await page.getByRole('link',{name:'Nodes',exact:true}).first().click()
 await page.getByRole('link',{name:'Install journey '+name,exact:true}).click()
 await b9button('refresh').waitFor()
 if(name==='ubuntu'){
  const oldRequest=JSON.parse(await readFile(resolve(input.resume_source,'browser/install-request-ubuntu.json'),'utf8'))
  const newRequest={...oldRequest,output_dir:input.output_dir}
  for(const [key,suffix] of [['command_file','command.txt'],['input_file','node-setup.input'],['ca_file','controller-ca.pem']]){
   const destination=resolve(output,'ubuntu-'+suffix);await copyFile(oldRequest[key],destination);await chmod(destination,0o600);newRequest[key]=destination
  }
  const retained=JSON.parse(await readFile(newRequest.input_file,'utf8'));sensitive.push(retained.enrollment_token)
  await atomic(resolve(output,'install-request-ubuntu.json'),newRequest)
  const proof=await waitInstallation('ubuntu')
  await b9button('refresh').click()
  await page.getByRole('heading',{name:labels.status+': '+labels.states.reported,exact:true}).waitFor()
  const reported=responses.filter(r=>r.path.endsWith('/setup')&&r.body.node_id===oldRequest.node_id&&r.body.state==='reported').at(-1)?.body
  assert.deepEqual(reported.report,proof.installed.receipt.report)
  await field('approveReport').check()
  const applied=await action(labels.apply,`/api/v1/nodes/${oldRequest.node_id}/setup-apply`);assert.equal(applied.state,'observing')
 }
 await b9button('observe').click()
 await page.getByRole('link',{name:labels.openRoute,exact:true}).waitFor({timeout:70000})
 const values=responses.filter(r=>r.path.endsWith('/setup')&&r.body.state==='ready')
 const ready=values.at(-1)?.body;assert.ok(ready?.prepared?.preparation.observation.current)
 const value={id:ready.node_id,hop:ready.prepared.hop};readyNodes[name]=value
 timings[name]={recovery_to_current_ready_seconds:Math.round((performance.now()-begin)/10)/100,measurement:'directed fixture retry; original add-to-ready Ubuntu time not reliably reconstructable; prior successful Alpine timing retained separately'}
 record(name+'_real_ui_report_apply_observe_after_own_fixture_recovery')
 return value
}
try{
 await mkdir(resolve(output,'downloads'),{mode:0o700})
 browser=await chromium.launch({headless:true,executablePath:resolve(root,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),downloadsPath:resolve(output,'downloads'),args:['--no-sandbox',`--ignore-certificate-errors-spki-list=${spki}`]})
 context=await browser.newContext({viewport:{width:1280,height:900},locale:'en-US',timezoneId:'Asia/Shanghai',acceptDownloads:true,permissions:['clipboard-read','clipboard-write']})
 page=await context.newPage();page.setDefaultTimeout(30000);instrument();navigation=observeNavigation(page,origin)
 page.on('dialog',async d=>d.accept());page.on('pageerror',()=>pageErrors.push('pageerror'))
 page.on('request',r=>{const u=new URL(r.url());if(u.pathname.startsWith('/api/v1/'))requests.push({method:r.method(),path:u.pathname.replace(/\/(?:node|route|sub|profile|task|policy|target)_[a-f0-9]+/g,'/:id')})})
 page.on('response',async r=>{
  const path=new URL(r.url()).pathname
  if(path.startsWith('/assets/')){pendingAssets.push((async()=>{const digest=createHash('sha256').update(await r.body()).digest('hex');servedAssets.push({path,status:r.status(),sha256:digest,matches_announced:input.frontend_asset_sha256[path.slice(1)]===digest})})().catch(()=>servedAssets.push({path,status:r.status(),body_unavailable:true})));return}
  if(path==='/api/v1/auth/session'){try{const v=await r.json();if(v.csrf_token)sensitive.push(v.csrf_token)}catch{};return}
  if(!path.startsWith('/api/v1/')||path.includes('/auth/')||path.endsWith('/download-link')||(path==='/api/v1/nodes'&&r.request().method()==='POST'))return
  try{responses.push({path,status:r.status(),body:await r.json()})}catch{}
 })
 phase='normal_live_login'
 await page.goto(origin+'/')
 await page.locator('#live-account').fill(input.username);await page.locator('#live-password').fill(input.password)
 await action('Sign in','/api/v1/auth/login')
 await page.getByRole('heading',{name:'Overview',exact:true}).waitFor();record('normal_embedded_ui_login')
 let exit,ingress
 if(input.resume_source){ingress=await recoverNode('ubuntu');exit=await recoverNode('alpine')}
 else{exit=await node('alpine');ingress=await node('ubuntu',exit)}
 input.nodes=[ingress,exit]
 await page.getByRole('link',{name:labels.openRoute,exact:true}).click()
 await businessJourney()
 await Promise.all(pendingAssets)
 assert.equal(pageErrors.length,0)
 assert.ok(servedAssets.every(a=>a.status===200&&a.matches_announced),'served assets mismatch stable candidate')
 record('fresh_two_node_ui_business_journey_all_assets_match')
}catch(error){
 failure={first_step:phase,type:error.name};process.exitCode=1
 let value=String(error.stack)
 for(const secret of sensitive.filter(Boolean))value=value.replaceAll(secret,'[redacted]')
 value=value.replace(/https?:\/\/[^\s"'<>]+/g,'[URL redacted]')
 await writeFile(resolve(output,'private-error.txt'),value,{mode:0o600})
 if(page)await screenshot('failed-step').catch(()=>{})
 if(navigation)await navigation.snapshot('first_failure').catch(()=>{})
}finally{
 if(context)for(const cookie of await context.cookies())sensitive.push(cookie.value)
 await Promise.all(pendingAssets)
 await writeFile(resolve(output,'browser-secrets.json'),JSON.stringify({secrets_base64:sensitive.filter(Boolean).map(v=>Buffer.from(v).toString('base64'))}),{mode:0o600})
 await writeFile(resolve(output,'navigation.json'),JSON.stringify(navigation?.events??[],null,2),{mode:0o600})
 const counts={};for(const op of operations.filter(o=>o.success))counts[op.method]=(counts[op.method]??0)+1
 await writeFile(resolve(output,'browser-result.json'),JSON.stringify({result:failure?'fail':'pass',failure,checks,timings,full_ui_seconds:Math.round((performance.now()-started)/10)/100,operations,operation_counts:counts,operation_definition:'successful top-level Playwright click/fill/check/selectOption calls, including explicit UI refreshes; no human-speed claim',requests,pageErrors,servedAssets},null,2),{mode:0o600})
 await browser?.close()
}

async function businessJourney(){
 let publishedPin
 await page.getByRole('heading',{name:'Route draft and publication',exact:true}).waitFor()
 await page.locator('input[maxlength="128"]').first().fill('Journey dual REALITY')
 await button('Read node directory').click()
 const hops=page.locator('article.panel').filter({has:page.getByRole('heading',{name:/^Fixed hop/})})
 assert.equal(await hops.count(),2)
 for(let i=0;i<2;i++){
  phase=`ui_select_ready_node${i}`
  const hop=hops.nth(i),node=input.nodes[i]
  await hop.getByLabel('Select node from this page').selectOption(node.id)
  const response=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/nodes/${node.id}/setup`&&r.request().method()==='GET')
  await hop.getByRole('button',{name:'Load current ready public material',exact:true}).click()
  const actual=await (await response).json();assert.equal(actual.state,'ready')
  assert.deepEqual(actual.prepared.hop.node_config,node.hop.node_config)
  assert.equal(await hop.getByLabel('REALITY public key from authenticated public record',{exact:true}).inputValue(),node.hop.endpoint.reality_public_key)
  assert.equal(await hop.getByLabel('REALITY public key from authenticated public record',{exact:true}).getAttribute('readonly'),'')
  await hop.getByLabel('Advertised / proxy host',{exact:true}).fill('test.local')
  await hop.getByRole('checkbox').check()
 }
 record('ui_two_current_ready_nodes_selected_ingress_then_exit_public_pins')
 record('ui_explicit_controlled_test_local_destination_confirmation')
 phase='ui_node_default_policy'
 const egress=page.locator('section.egress')
 await egress.getByLabel('Name',{exact:true}).fill('Journey Node Default')
 await action('Create target','/api/v1/egress-targets')
 await action('Save single MATCH policy','/api/v1/egress-policies')
 await button('Accept this policy Pin for the route').click()
 record('ui_node_default_target_and_exact_dns_match_policy')
 phase='ui_save_validate_publish'
 const saved=await action('Save server draft','/api/v1/routes')
 assert.equal(saved.hops.length,2)
 assert.deepEqual(saved.hops.map(h=>h.node_id),input.nodes.map(n=>n.id))
 assert.equal(saved.egress_is_default,true)
 let review
 for(let attempt=0;attempt<12;attempt++){
  review=await action('Validate and review saved draft',`/api/v1/routes/${saved.pin.id}/validate`)
  if(review.blocking.length===0)break
  assert.ok(review.blocking.every(i=>i.path==='/egress/evidence'&&['NOT_FOUND','TASK_EXPIRED'].includes(i.code)))
  await page.waitForTimeout(1000)
 }
 assert.equal(review.blocking.length,0)
 const task=await action('Explicitly publish reviewed Pin',`/api/v1/routes/${saved.pin.id}/publish`)
 await button('Follow for up to 60 seconds').click()
 await page.getByText('State: Task succeeded',{exact:true}).waitFor({timeout:75000})
 const done=responses.filter(r=>r.path===`/api/v1/tasks/${task.task_id}`&&r.body.state==='succeeded').at(-1)?.body
 assert.ok(done);assert.equal(done.nodes.length,2)
 assert.ok(done.nodes.every(n=>n.applied&&n.verification==='verified'))
 let published
 for(let attempt=0;attempt<20;attempt++){
  published=await action('Re-read confirmed published revision',`/api/v1/routes/${saved.pin.id}`,'GET')
  if(published.published)break
  await page.waitForTimeout(250)
 }
 assert.equal(published.published.id,saved.pin.id)
 assert.equal(published.published.revision,saved.pin.revision)
 publishedPin=published.published
 record('ui_route_draft_validation_publication_two_nodes_applied_verified')
 await screenshot('02-published-route')
 phase='ui_subscription_entry'
 await navigation.snapshot('before_sidebar_subscriptions_click')
 await page.getByRole('link',{name:'Subscriptions',exact:true}).first().click()
 await navigation.snapshot('immediately_after_sidebar_click')
 const subscriptionsHeading=page.getByRole('heading',{name:'Subscriptions',exact:true})
 const discard=button('Discard and leave')
 await Promise.race([subscriptionsHeading.waitFor(),discard.waitFor()])
 if(await discard.isVisible()){await discard.click();record('ui_explicit_saved_route_leave_confirmation')}
 await subscriptionsHeading.waitFor()
 await navigation.snapshot('subscription_page_after_sidebar_click')
 await page.getByRole('link',{name:'Create',exact:true}).click()
 await page.locator('input[maxlength="100"]').fill('Journey UI subscription')
 const expiry=new Date(Date.now()+3600000)
 // Browser is configured for Asia/Shanghai. datetime-local is explicitly entered.
 const local=new Date(expiry.getTime()+8*3600000).toISOString().slice(0,16)
 await page.locator('input[type=datetime-local]').fill(local)
 await page.getByRole('checkbox',{name:/Journey dual REALITY/}).check()
 await page.getByRole('checkbox',{name:/I confirm a new safe default profile/}).check()
 await action('Create confirmed default profile','/api/v1/rule-profiles')
 await page.getByLabel('Bootstrap resolvers',{exact:true}).fill('192.0.2.53')
 await page.getByLabel('Proxy server resolvers',{exact:true}).fill('192.0.2.53')
 await page.getByLabel('Business resolvers',{exact:true}).fill('https://192.0.2.53/dns-query')
 await button('Review exact input').click()
 const sub=await action('Save and validate','/api/v1/subscriptions')
 await page.getByRole('heading',{name:'Journey UI subscription',exact:true}).waitFor()
 let confirmed
 for(let attempt=0;attempt<45;attempt++){
  const response=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/subscriptions/${sub.id}`&&r.request().method()==='GET')
  await button('Read').click()
  confirmed=await (await response).json()
  if(confirmed.sync==='confirmed')break
  assert.notEqual(confirmed.sync,'failed')
  await page.waitForTimeout(1000)
 }
 assert.equal(confirmed.sync,'confirmed');assert.equal(confirmed.entries.length,1)
 assert.deepEqual(confirmed.entries[0].route,publishedPin)
 record('ui_confirmed_default_rule_profile_and_subscription_create_confirmed')
 await screenshot('03-confirmed-subscription')
 phase='ui_copy_https_url'
 const linkResponse=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/subscriptions/${sub.id}/download-link`&&r.request().method()==='POST')
 await button('Copy URL').click()
 const link=await (await linkResponse).json()
 await page.getByText('URL copied and cleared from this page. The clipboard holds the capability.',{exact:true}).waitFor()
 const copied=await page.evaluate(()=>navigator.clipboard.readText());sensitive.push(copied)
 assert.equal(copied,link.download_url);assert.equal(new URL(copied).origin,origin);assert.equal(new URL(copied).protocol,'https:')
 assert.ok(!(await page.locator('body').innerText()).includes(copied))
 const storage=await page.evaluate(()=>JSON.stringify({local:{...localStorage},session:{...sessionStorage}}))
 assert.ok(!storage.includes(copied));assert.ok(!storage.includes(input.password));assert.ok(!storage.includes(new URL(copied).pathname.split('/').at(-1)))
 await writeFile(resolve(output,'copied-url.txt'),copied,{mode:0o600})
 record('ui_real_clipboard_https_url_matches_copy_response_no_page_or_storage_retention')

}
