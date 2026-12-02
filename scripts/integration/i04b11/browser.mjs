import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { mkdir, writeFile } from 'node:fs/promises'
const root=resolve(process.argv[2]),output=resolve(process.argv[3]),workspace=resolve(process.argv[4])
const {createServer}=await import(pathToFileURL(resolve(root,'controller/web/node_modules/vite/dist/node/index.js')).href)
const {chromium}=await import(pathToFileURL(resolve(workspace,'.local/browser-check/node_modules/playwright/index.mjs')).href)
await mkdir(output,{recursive:true,mode:0o700})
const web=resolve(root,'controller/web'),nodeModules=resolve(web,'node_modules')
const server=await createServer({configFile:false,root:web,cacheDir:resolve(root,'.local/b11-browser-cache'),plugins:[{name:'b11-fixture-entry',configureServer(server){server.middlewares.use((req,res,next)=>{if(req.url?.split('?')[0]==='/'){res.setHeader('Content-Type','text/html');res.end(`<html><head><meta name="viewport" content="width=device-width, initial-scale=1"><style>body{margin:0;background:#101b2d;color:#eee;font-family:sans-serif}fieldset{border:0;padding:0;min-width:0}</style></head><body><div id="app"></div><script type="module" src="/@fs/${root}/scripts/integration/i04b11/harness.ts"></script></body></html>`)}else next()})}}, (await import(pathToFileURL(resolve(nodeModules,'@vitejs/plugin-vue/dist/index.mjs')).href)).default()],resolve:{alias:{vue:resolve(nodeModules,'vue/dist/vue.runtime.esm-bundler.js'),'vue-router':resolve(nodeModules,'vue-router/dist/vue-router.mjs')},dedupe:['vue','vue-router','vue-i18n']},server:{host:'127.0.0.1',port:0,strictPort:true,fs:{allow:[root]},watch:{ignored:['**/.git/**','**/.local/**']}},optimizeDeps:{noDiscovery:true,include:['vue','vue-router','vue-i18n']},logLevel:'error'})

let browser,phase='server'
const id=(prefix,n=1)=>`${prefix}_${String(n).padStart(32,'0')}`,pin=(prefix,n=1,revision=1)=>({id:id(prefix,n),revision,digest:'a'.repeat(64)}),pageOf=items=>({items,next_cursor:null})
const preferences={mode:'tun',ipv6:false,business_udp:false,all_routes_group:true,group_by_exit:false,selections:[],dns:{bootstrap:[],proxy_servers:[],business:[]}}
const sub={id:id('sub'),name:'Fixture subscription',revision:1,updated_at:'2026-01-01T00:00:00Z',expires_at:'2030-01-01T12:34:56.789Z',revoked_at:null,profile:pin('profile'),sync:'pending',desired_revision:1,confirmed_revision:null,preferences,entries:[{id:id('entry'),identity_id:id('identity'),generation:1,route:pin('route'),name:'Entry',host:'entry.example.test',port:23000,protocol:'vless',expires_at:'2030-01-01T00:00:00Z',revoked_at:null,sync:'pending',cleanup:'pending'}],operations:[{entry_id:id('entry'),generation:1,state:'failed',cleanup:'pending',task_id:id('task'),cleanup_task_id:id('task',2)}]}
const task={id:id('task'),revision:1,kind:'publish',subject:{id:id('route'),revision:1},state:'failed',deadline:'2030-01-01T00:00:00Z',created_at:'2026-01-01T00:00:00Z',nodes:[{node_id:id('node'),target_revision:1,target_digest:'a'.repeat(64),applied:true,verification:'failed',rollback:'pending',cleanup:'pending',confirmed_at:null}]}
const profile={pin:pin('profile'),name:'Fixture profile',source:'MATCH,All-Proxies',sets:[]},route={pin:pin('route'),name:'Fixture route',published:pin('route'),egress:pin('policy'),egress_is_default:true,business_udp:false}
const errors=[],demoRequests=[],visited=[],posts=[]
try{
 await server.listen();const address=server.httpServer.address(),origin=`http://127.0.0.1:${address.port}`
 browser=await chromium.launch({headless:true,executablePath:resolve(workspace,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),args:['--no-sandbox']})
 const context=await browser.newContext({viewport:{width:390,height:844}}),page=await context.newPage()
 page.on('pageerror',()=>errors.push('pageerror'));page.on('request',req=>{if(/\/demo\/(workspace|seeds)|useSimulatedTask/.test(req.url()))demoRequests.push('demo dependency')})
 await page.route('**/api/v1/**',async request=>{
  const req=request.request(),url=new URL(req.url()),path=url.pathname,method=req.method();let body={},status=200
  if(method!=='GET'&&req.postData()){body=JSON.parse(req.postData());posts.push({path,body})}
  let value
  if(path.endsWith('/auth/login')){status=204;value=undefined}
  else if(path.endsWith('/auth/session'))value={username:'fixture_admin',expires_at:'2030-01-01T00:00:00Z',csrf_token:'c'.repeat(43)}
  else if(path.endsWith('/capabilities'))value={contract:'meshstrata.frontend.v1',instance_id:'b11-fixture',api:Object.fromEntries(['auth','nodes','tasks','preparation','routes','catalog','egress','subscriptions'].map(k=>[k,true])),journeys:Object.fromEntries(['node_setup','dual_reality','cleanup_status','bounded_logs'].map(k=>[k,'unavailable']))}
  else if(path==='/api/v1/nodes')value=pageOf([])
  else if(path==='/api/v1/routes')value=pageOf([route])
  else if(path==='/api/v1/subscriptions')value=pageOf([sub])
  else if(path===`/api/v1/subscriptions/${sub.id}`)value=sub
  else if(path.endsWith('/references'))value=pageOf([])
  else if(path==='/api/v1/domain-sets')value=pageOf([])
  else if(path==='/api/v1/tasks')value=pageOf([task])
  else if(path.startsWith('/api/v1/tasks/'))value=task
  else if(path==='/api/v1/rule-profiles'&&method==='GET')value=pageOf([profile])
  else if(path.startsWith('/api/v1/rule-profiles/')&&method==='GET')value=profile
  else if(path.includes('/rule-profiles')&&['POST','PATCH'].includes(method)){
   if(body.source==='INVALID'){status=400;value={error:{code:'INVALID_ARGUMENT'},issues:[{path:'/source',line:2,column:3,code:'NOT_IMPLEMENTED'}]}}
   else if(body.expected_revision===1){status=409;profile.pin={...profile.pin,revision:2};value={error:{code:'REVISION_CONFLICT',current_revision:2}}}
   else {status=202;value={pin:pin('profile',2)};profile.source=body.source}
  }else{status=404;value={error:{code:'NOT_FOUND'}}}
  await request.fulfill({status,contentType:'application/json',...(value===undefined?{}:{body:JSON.stringify(value)})})
 })
 const paths=['/overview','/subscriptions','/subscriptions/new',`/subscriptions/${sub.id}`,`/subscriptions/${sub.id}/edit`,'/profiles','/profiles/new',`/profiles/${profile.pin.id}/edit`,'/activity',`/tasks/${task.id}`]
 phase='bilingual390'
 for(const locale of ['en','zh-CN'])for(const path of paths){phase=`bilingual390-${locale}-${path}-mount`;await page.goto(`${origin}/?case=${visited.length}#${path}`);await page.locator('h1').waitFor();phase=`bilingual390-${locale}-${path}-layout`;await page.locator(locale==='en'?'#english':'#chinese').click();await page.waitForTimeout(150);assert.equal(await page.locator('[aria-busy=true]').count(),0);const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2);assert.equal(overflow,false,`${locale} ${path}`);visited.push({locale,path,width:390});if(path==='/overview'||path===`/tasks/${task.id}`)await page.screenshot({path:resolve(output,`${locale}-${path==='/overview'?'overview':'task'}-390.png`),fullPage:true})}
 phase='edit-exact-expiry'
 await page.goto(`${origin}/?edit=1#/subscriptions/${sub.id}/edit`);await page.locator('h1').waitFor();await page.locator('#english').click();await page.waitForTimeout(200);assert.equal(await page.locator('input[type=datetime-local]').isDisabled(),true);await page.locator('input[maxlength="100"]').fill('Edited name');await page.getByRole('button',{name:'Review exact input',exact:true}).click();await page.getByRole('button',{name:'Save and validate',exact:true}).click();await page.waitForTimeout(200);const configWrite=posts.find(p=>p.path===`/api/v1/subscriptions/${sub.id}`);assert.equal(configWrite.body.expires_at,sub.expires_at)
 phase='rule-error-conflict'
 await page.goto(`${origin}/?form=1#/profiles/${profile.pin.id}/edit`);await page.locator('h1').waitFor();await page.locator('#english').click();await page.locator('textarea').first().fill('INVALID');await page.getByRole('button',{name:'Review exact input',exact:true}).click();await page.getByRole('button',{name:'Save and validate',exact:true}).click();await page.getByRole('alert').waitFor();assert.ok((await page.getByRole('alert').innerText()).includes('2:3'));assert.equal(await page.locator('textarea').first().inputValue(),'INVALID')
 await page.locator('textarea').first().fill('DOMAIN,private.example,All-Proxies\nMATCH,All-Proxies');await page.getByRole('button',{name:'Review exact input',exact:true}).click();await page.getByRole('button',{name:'Save and validate',exact:true}).click();await page.getByRole('alert').waitFor();assert.ok((await page.getByRole('alert').innerText()).includes('REVISION_CONFLICT'));assert.equal(await page.getByRole('button',{name:'Save and validate',exact:true}).count(),0)
 await page.getByRole('button',{name:'Read current server revision (keeps input)',exact:true}).click();await page.getByRole('button',{name:'Use this current revision and review again',exact:true}).waitFor();assert.ok((await page.locator('textarea').first().inputValue()).includes('private.example'));await page.getByRole('button',{name:'Use this current revision and review again',exact:true}).click();assert.equal(await page.getByRole('button',{name:'Save and validate',exact:true}).count(),0)
 const stored=await page.evaluate(()=>JSON.stringify({...localStorage}));assert.ok(!stored.includes('private.example'));assert.ok(!stored.includes('MATCH,'))
 assert.equal(errors.length,0);assert.equal(demoRequests.length,0)
 await writeFile(resolve(output,'result.json'),JSON.stringify({fixture:true,visited,errors,demoRequests,source409Retained:true,diagnosticLineColumn:true,noSourceStorage:true,originalExpiryPrecisionPreserved:true},null,2)+'\n')
 console.log('B11 browser fixture passed: 10 mounted live entry cases × en/zh-CN at 390px; no overflow, no demo module requests, real Vue source diagnostics and CAS input/review invalidation; no rule source storage. Separate from T04 real backend/multi-node acceptance.')
}catch{console.error(`B11 browser fixture failed in ${phase}; raw values suppressed.`);process.exitCode=1}finally{await browser?.close();await server.close()}
