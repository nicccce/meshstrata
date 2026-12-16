import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { loadModules } from './loader.mjs'
const root=resolve(process.argv[2]??'.'),modules=await loadModules(root)
let phase='modules'
try{
const {createB11,taskActionAllowed}=await modules.load('data/b11/index'),S=await modules.load('data/b11/state'),{createHTTP}=await modules.load('data/http'),D=await modules.load('data/decoder'),{APIError}=await modules.load('data/errors')
const id=(prefix,n=1)=>`${prefix}_${String(n).padStart(32,'0')}`,pin=(prefix,n=1,rev=1)=>({id:id(prefix,n),revision:rev,digest:'a'.repeat(64)}),signal=new AbortController().signal
const sub={id:id('sub'),name:'Laptop',revision:3,updated_at:'2026-01-01T00:00:00Z',expires_at:'2030-01-01T00:00:00Z',revoked_at:null,profile:pin('profile'),entries:[],sync:'pending',preferences:{mode:'',ipv6:false,business_udp:false,all_routes_group:true,group_by_exit:false,selections:[],dns:{bootstrap:[],proxy_servers:[],business:[]}},desired_revision:3,confirmed_revision:null,operations:[{entry_id:id('entry'),generation:1,state:'failed',cleanup:'pending',task_id:id('task'),cleanup_task_id:id('task',2)}]}
const requests=[];let responder=()=>new Response(JSON.stringify({pin:pin('profile')}),{status:202,headers:{'Content-Type':'application/json'}})
const api=createHTTP({csrf:()=>'current-csrf',fetcher:async(path,options)=>{requests.push({path,options});return responder(path,options)}})
const {createSharedRead}=await modules.load('data/read'),services={api,read:createSharedRead(api),session:{},capabilities:{catalog:true,subscriptions:true,routes:true,tasks:true,nodes:true}},b=createB11(services)
phase='default-real-post-pin'
assert.throws(()=>b.defaultProfileIntent('default',false),e=>e.problem.code==='CONFIRMATION_REQUIRED');assert.equal(requests.length,0)
const response=await b.defaultProfileIntent('default',true).execute(signal);assert.deepEqual(response.pin,pin('profile'));assert.ok(Object.isFrozen(response.pin))
const body=JSON.parse(requests.at(-1).options.body);assert.equal(body.source,'MATCH,All-Proxies');assert.deepEqual(body.sets,[]);assert.equal(body.expected_revision,0);assert.equal(requests.at(-1).path,'/api/v1/rule-profiles');assert.equal(requests.at(-1).options.method,'POST');assert.equal(requests.at(-1).options.headers['X-CSRF-Token'],'current-csrf')
phase='subscription-pin-preferences'
responder=()=>new Response(JSON.stringify(sub),{status:202,headers:{'Content-Type':'application/json'}})
const write=b.subscriptionIntent({revision:0,name:'Laptop',expires_at:sub.expires_at,profile:response.pin,routes:[pin('route')],preferences:sub.preferences})
await write.execute(signal);const saved=JSON.parse(requests.at(-1).options.body);assert.deepEqual(saved.profile,response.pin);assert.equal(saved.preferences.all_routes_group,true);assert.deepEqual(saved.routes,[pin('route')]);assert.equal(saved.preferences.mode,'')
phase='lost-delete-exact-replay'
let lost=true;responder=()=>{if(lost){lost=false;throw Error('lost')}return new Response(JSON.stringify({...sub,revoked_at:'2026-01-01T00:00:00Z'}),{status:202,headers:{'Content-Type':'application/json'}})}
const deletion=b.deleteIntent(sub);await assert.rejects(deletion.execute(signal),e=>e.problem.code==='OUTCOME_UNKNOWN');const original=requests.at(-1)
const deleted=await deletion.execute(signal);assert.equal(requests.at(-1).path,original.path);assert.equal(requests.at(-1).options.method,'DELETE');assert.equal(requests.at(-1).options.body,original.options.body);assert.equal(S.authorization(deleted),'revoked');assert.equal(S.authorization({...sub,expires_at:'2020-01-01T00:00:00Z'}),'expired');assert.deepEqual(S.operationTasks(sub),[id('task'),id('task',2)]);assert.equal(sub.operations[0].cleanup,'pending')
responder=()=>new Response(JSON.stringify({error:{code:'NOT_FOUND'}}),{status:404,headers:{'Content-Type':'application/json'}});await assert.rejects(b.deleteIntent(sub).execute(signal),e=>e.status===404)
phase='copy-trust-cleanup'
const token='x'.repeat(43),origin='https://manage.example',link=`${origin}/subscriptions/v1/config/${token}`
responder=()=>new Response(JSON.stringify({download_url:link}),{status:200,headers:{'Content-Type':'application/json'}})
await assert.rejects(b.copyLink(id('sub'),'http://manage.example',signal));const copied=await b.copyLink(id('sub'),origin,signal);assert.equal(copied.download_url,link);assert.equal(requests.at(-1).options.method,'POST');assert.ok(requests.at(-1).path.endsWith('/download-link'));assert.equal(requests.at(-1).options.headers['X-CSRF-Token'],'current-csrf')
responder=()=>new Response(JSON.stringify({download_url:link.replace(origin,'https://other.example')}),{status:200,headers:{'Content-Type':'application/json'}});await assert.rejects(b.copyLink(id('sub'),origin,signal),e=>e.problem.code==='INVALID_API_RESPONSE')
const life=new AbortController(),lease=S.createLinkLease(life.signal)
assert.equal(await lease.copy(async()=>copied,async()=>{}),'copied');assert.equal(lease.value,'')
assert.equal(await lease.copy(async()=>copied,async()=>{throw Error()}),'manual');assert.equal(lease.value,link);assert.ok(!JSON.stringify(lease).includes(token));lease.clear();assert.equal(lease.value,'')
let release;const waiting=lease.copy(()=>new Promise(r=>{release=r}),async()=>{throw Error()});life.abort();release(copied);assert.equal(await waiting,'cancelled');assert.equal(lease.value,'');lease.dispose()
phase='diagnostic-and-cas'
responder=()=>new Response(JSON.stringify({error:{code:'INVALID_ARGUMENT'},issues:[{path:'/source',line:3,column:8,code:'NOT_IMPLEMENTED'}]}),{status:400,headers:{'Content-Type':'application/json'}});await assert.rejects(b.profileIntent({revision:0,name:'bad',source:'bad',sets:[]}).execute(signal),e=>e.issues[0].line===3 && e.issues[0].column===8)
responder=()=>new Response(JSON.stringify({error:{code:'REVISION_CONFLICT',current_revision:4}}),{status:409,headers:{'Content-Type':'application/json'}});const conflict=b.profileIntent({id:id('profile'),revision:1,name:'keep',source:'MATCH,All-Proxies',sets:[]});await assert.rejects(conflict.execute(signal),e=>e.status===409 && e.problem.current_revision===4);assert.equal(conflict.body.source,'MATCH,All-Proxies');assert.equal(conflict.body.expected_revision,1)
phase='task-state-scope'
const task={id:id('task'),revision:1,kind:'publish',subject:{id:id('route'),revision:1},state:'failed',deadline:'2030-01-01T00:00:00Z',created_at:'2026-01-01T00:00:00Z',nodes:[{node_id:id('node'),target_revision:1,target_digest:'a'.repeat(64),applied:true,verification:'failed',rollback:'pending',cleanup:'pending',confirmed_at:null}]}
assert.equal(taskActionAllowed(task,'retry'),true);assert.equal(taskActionAllowed({...task,kind:'cleanup'},'retry'),false);assert.equal(taskActionAllowed({...task,state:'running'},'cancel'),true);assert.equal(taskActionAllowed({...task,state:'succeeded'},'cancel'),false)
assert.equal(D.task(task).nodes[0].applied,true);assert.equal(D.task(task).nodes[0].verification,'failed')
let polled=0;const tracked=await S.followTask(async()=>({...task,state:++polled===1?'running':'succeeded'}),signal,3000);assert.equal(polled,2);assert.equal(tracked.state,'succeeded')
const stopped=new AbortController();const follow=S.followTask(()=>new Promise(()=>{}),stopped.signal,1000);stopped.abort();await assert.rejects(follow,e=>e.failure==='cancelled')
const stale=b.resetTokenIntent(sub);api.invalidate();await assert.rejects(stale.execute(signal),e=>e.problem.code==='SESSION_CHANGED')
phase='live-import-closure'
const labels = new Map()
async function labelsFor(source) {
  // Live widgets also use the usage, log and dashboard dictionaries.
  const [, feature = 'subscriptions', scope = 'live'] = source.match(/const l = .*?t\(['"`]?features\.([\w-]+)\.(\w+)\./) ?? []
  if (!labels.has(feature)) {
    const content = await readFile(resolve(root,`controller/web/src/features/${feature}/locales/en.ts`),'utf8')
    labels.set(feature, (await import('data:text/javascript,'+encodeURIComponent(content))).default)
  }
  return labels.get(feature)[scope]
}
const entries={'subscriptions':['SubscriptionsPage','SubscriptionDetailPage','SubscriptionEditorPage'],'rule-profiles':['RuleProfilesPage','RuleProfileEditorPage'],'activity':['ActivityPage','ReleaseDetailPage'],'overview':['OverviewPage']}
const visited=new Set();async function walk(file){if(visited.has(file))return;visited.add(file);const raw=await readFile(file,'utf8'),liveLabels=await labelsFor(raw);for(const m of raw.matchAll(/\bl\(['"]([^'"]+)['"]\)/g))assert.equal(typeof liveLabels[m[1]],'string',m[1]);assert.ok(!/demo\/|seeds|useSimulatedTask|Workspace|localStorage|console\.|fetch\(/.test(raw),file);for(const m of raw.matchAll(/from ['"](\.[^'"]+)['"]/g)){const spec=m[1];if(spec.includes('/data/')||spec.includes('/composables/')||spec.includes('/app/'))continue;const path=resolve(file,'..',spec.endsWith('.vue')?spec:spec+'.ts');await walk(path)}}
for(const [feature,names]of Object.entries(entries))for(const name of names){const wrapper=await readFile(resolve(root,`controller/web/src/features/${feature}/${name}.vue`),'utf8');assert.ok(wrapper.includes("context.mode === 'live' ? import('./Live"));await walk(resolve(root,`controller/web/src/features/${feature}/Live${name}.vue`))}
console.log('B11 private checks passed: real default POST/Pin, published Pin config, exact DELETE replay/404, expiry/revocation vs pending cleanup, trusted-origin Copy URL leases, source diagnostics/CAS, task eligibility/cancellation/session generation, live dependency closure.')
}catch{console.error(`B11 private checks failed in ${phase}; raw values suppressed.`);process.exitCode=1}finally{await modules.cleanup()}
