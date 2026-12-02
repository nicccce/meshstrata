import assert from 'node:assert/strict'
import {readFile,writeFile} from 'node:fs/promises'
import {writeFileSync} from 'node:fs'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {X509Certificate,createHash} from 'node:crypto'
import {observeNavigation} from './navigation.mjs'

const input=JSON.parse(await readFile(process.argv[2],'utf8'))
const {root,private_root:output,origin}=input
const {chromium}=await import(pathToFileURL(resolve(root,'.local/browser-check/node_modules/playwright/index.mjs')).href)
const cert=new X509Certificate(await readFile(input.web_cert_file??resolve(output,'controller-keys/web-cert.pem')))
const spki=createHash('sha256').update(cert.publicKey.export({type:'spki',format:'der'})).digest('base64')
const checks=[],requests=[],pageErrors=[],responses=[],sensitive=[],dialogs=[]
let browser,context,page,navigation,phase='browser_start',failure
const servedAssets=[],pendingAssets=[]
const record=check=>{checks.push(check);writeFileSync(resolve(output,'browser-progress.json'),JSON.stringify({phase,checks}),{mode:0o600});console.log(check)}
const button=name=>page.getByRole('button',{name,exact:true})
async function action(name,path,method='POST'){
 const response=page.waitForResponse(r=>new URL(r.url()).pathname===path&&r.request().method()===method,{timeout:45000})
 await button(name).click()
 const r=await response
 assert.ok(r.ok(),`UI request returned ${r.status()}`)
 return r.status()===204?undefined:r.json()
}
async function screenshot(name){await page.screenshot({path:resolve(output,name+'.png'),fullPage:true})}
try{
 browser=await chromium.launch({headless:true,executablePath:resolve(root,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),args:['--no-sandbox',`--ignore-certificate-errors-spki-list=${spki}`]})
 context=await browser.newContext({viewport:{width:1280,height:900},locale:'en-US',permissions:['clipboard-read','clipboard-write'],timezoneId:'Asia/Shanghai'})
 page=await context.newPage();page.setDefaultTimeout(20000)
 navigation=observeNavigation(page,origin)
 page.on('dialog',async dialog=>{dialogs.push(dialog.type());await dialog.accept()})
 page.on('pageerror',()=>pageErrors.push('pageerror'))
 page.on('request',r=>{
  const u=new URL(r.url());if(u.origin===origin&&u.pathname.startsWith('/api/v1/')) requests.push({method:r.method(),path:u.pathname.replace(/\/(?:node|route|policy|target|task|sub|profile)_[a-f0-9]+/g,'/:id')})
 })
 page.on('response',async r=>{
  const path=new URL(r.url()).pathname
  if(path.startsWith('/assets/')){
   const pending=(async()=>{
    const digest=createHash('sha256').update(await r.body()).digest('hex')
    servedAssets.push({path,status:r.status(),sha256:digest,matches_announced:input.frontend_asset_sha256?.[path.slice(1)]===digest})
   })().catch(()=>servedAssets.push({path,status:r.status(),body_unavailable:true}))
   pendingAssets.push(pending);return
  }
  if(path==='/api/v1/auth/session'){try{const value=await r.json();if(value.csrf_token)sensitive.push(value.csrf_token)}catch{};return}
  if(!path.startsWith('/api/v1/')||path.includes('/auth/')||path.endsWith('/download-link'))return
  try {responses.push({path,status:r.status(),body:await r.json()})}catch{}
 })
 phase='ui_login'
 await page.goto(origin+'/#/login')
 await page.locator('#live-account').fill(input.username)
 await page.locator('#live-password').fill(input.password)
 await action('Sign in','/api/v1/auth/login')
 await page.getByRole('heading',{name:'Overview',exact:true}).waitFor()
 assert.equal(await page.locator('#live-password').count(),0)
 record('ui_normal_live_login_session_capabilities')
 await screenshot('01-overview')
 phase='ui_route_entry'
 await page.getByRole('link',{name:'Routes',exact:true}).first().click()
 let publishedPin
 if(input.resume_route){
  const routeRead=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/routes/${input.resume_route.id}`&&r.request().method()==='GET')
  await page.getByRole('link',{name:'Journey dual REALITY',exact:true}).click()
  const existing=await (await routeRead).json()
  assert.deepEqual(existing.published,input.resume_route)
  publishedPin=existing.published
  await page.getByRole('link',{name:'Edit server draft',exact:true}).click()
  await page.getByRole('heading',{name:'Route draft and publication',exact:true}).waitFor()
  record('ui_existing_published_route_readback_reuses_run5_two_node_publication')
 }else{
 await page.getByRole('link',{name:'Create route',exact:true}).click()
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
 }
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
 const copied=await page.evaluate(()=>navigator.clipboard.readText())
 assert.equal(copied,link.download_url);assert.equal(new URL(copied).origin,origin);assert.equal(new URL(copied).protocol,'https:')
 assert.ok(!(await page.locator('body').innerText()).includes(copied))
 const storage=await page.evaluate(()=>JSON.stringify({local:{...localStorage},session:{...sessionStorage}}))
 assert.ok(!storage.includes(copied));assert.ok(!storage.includes(input.password));assert.ok(!storage.includes(new URL(copied).pathname.split('/').at(-1)))
 await writeFile(resolve(output,'copied-url.txt'),copied,{mode:0o600})
 record('ui_real_clipboard_https_url_matches_copy_response_no_page_or_storage_retention')
 assert.equal(pageErrors.length,0)
 await Promise.all(pendingAssets)
 assert.ok(servedAssets.every(a=>a.status===200&&a.matches_announced),'served browser assets differ from announced frontend')
 record('production_browser_no_page_errors')
 await screenshot('04-copied-url-cleared')
}catch(error){
 failure={first_step:phase,error_type:error.name,expected:'complete operation using production UI',actual:'browser step failed; private diagnostic retained'}
 await writeFile(resolve(output,'browser-private-error.txt'),String(error.stack),{mode:0o600})
 if(navigation)await navigation.snapshot('failure').catch(()=>{})
 if(page) await screenshot('failed-step').catch(()=>{})
 process.exitCode=1
}finally{
 if(context)for(const cookie of await context.cookies())sensitive.push(cookie.value)
 await writeFile(resolve(output,'browser-secrets.json'),JSON.stringify({secrets_base64:sensitive.map(v=>Buffer.from(v).toString('base64'))}),{mode:0o600})
 await Promise.all(pendingAssets)
 await writeFile(resolve(output,'navigation-observation.json'),JSON.stringify({events:navigation?.events??[]},null,2)+'\n',{mode:0o600})
 await writeFile(resolve(output,'browser-result.json'),JSON.stringify({result:failure?'fail':'pass',failure,checks,requests,pageErrors,dialogs,servedAssets,tls:'exact locally generated leaf SPKI trusted in isolated Chromium; HTTPS download validates generated Controller CA; no blanket TLS ignore'},null,2)+'\n',{mode:0o600})
 await browser?.close()
}
