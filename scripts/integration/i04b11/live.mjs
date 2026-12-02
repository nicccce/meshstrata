import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { loadModules } from './loader.mjs'
const chunks=[];for await(const c of process.stdin)chunks.push(c)
const input=JSON.parse(Buffer.concat(chunks).toString());chunks.length=0
const modules=await loadModules(resolve(process.argv[2]));let context,phase='login'
try{
 const {createLiveContext}=await modules.load('data/context'),{createB11}=await modules.load('data/b11/index')
 let cookie='',loseProfile=false,lastBody=''
 const browserFetch=async(path,options)=>{
   assert.ok(path.startsWith('/api/v1/'));assert.equal(options.headers.Origin,undefined);assert.equal(options.headers.Cookie,undefined)
   const resp=await fetch(new URL(path,input.origin),{...options,headers:{...options.headers,Origin:input.origin,...(cookie?{Cookie:cookie}:{})}})
   const setCookie=resp.headers.get('set-cookie');if(setCookie)cookie=setCookie.split(';')[0]
   if(options.method==='PATCH'&&path.includes('/rule-profiles/')&&loseProfile){loseProfile=false;lastBody=options.body;await resp.arrayBuffer();throw Error('lost response')}
   if(lastBody&&options.method==='PATCH'&&path.includes('/rule-profiles/')){assert.equal(options.body,lastBody);lastBody=''}
   return resp
 }
 const signal=new AbortController().signal
 context=createLiveContext({fetcher:browserFetch});await context.session.login(input.username,input.password,signal);await context.refreshCapabilities(signal)
 const b=createB11(context.services())
 phase='default-profile'
 assert.throws(()=>b.defaultProfileIntent('Default',false));const first=await b.defaultProfileIntent('Default',true).execute(signal)
 const firstRead=await b.catalog('rule-profiles',first.pin.id,signal);assert.deepEqual(firstRead.pin,first.pin);assert.equal(firstRead.source,'MATCH,All-Proxies')
 phase='domain-set-roundtrip'
 const ds=await b.domainSetIntent({revision:0,name:'Service domains',domains:['example.test']}).execute(signal)
 const dsRead=await b.catalog('domain-sets',ds.pin.id,signal);assert.deepEqual(dsRead.domains,['example.test'])
 const ds2=await b.domainSetIntent({id:ds.pin.id,revision:ds.pin.revision,name:'Updated domains',domains:['example.test','www.example.test']}).execute(signal)
 assert.equal(ds2.pin.revision,ds.pin.revision+1);assert.deepEqual((await b.catalog('domain-sets',ds.pin.id,signal)).domains,['example.test','www.example.test'])
 phase='rule-source-roundtrip'
 const source='# retained source\nrules:\n  - RULE-SET,'+ds2.pin.id+',All-Proxies\n  - DOMAIN-SUFFIX,example.test,All-Proxies\n  - MATCH,All-Proxies\n'
 const profile=await b.profileIntent({revision:0,name:'Rules',source,sets:[ds2.pin]}).execute(signal)
 const profileRead=await b.catalog('rule-profiles',profile.pin.id,signal);assert.equal(profileRead.source,source);assert.deepEqual(profileRead.sets,[ds2.pin]);assert.deepEqual(profileRead.pin,profile.pin)
 phase='lost-edit-exact-replay'
 loseProfile=true
 const changedSource='# changed\n'+source,edit=b.profileIntent({id:profile.pin.id,revision:profile.pin.revision,name:'Rules edited',source:changedSource,sets:[ds2.pin]})
 await assert.rejects(edit.execute(signal),e=>e.problem.code==='OUTCOME_UNKNOWN');const changed=await edit.execute(signal);assert.equal(changed.pin.revision,profile.pin.revision+1)
 assert.equal((await b.catalog('rule-profiles',profile.pin.id,signal)).source,changedSource)
 phase='cas-and-diagnostics'
 await assert.rejects(b.profileIntent({id:profile.pin.id,revision:profile.pin.revision,name:'Stale input retained',source,sets:[ds2.pin]}).execute(signal),e=>e.status===409&&e.problem.current_revision===changed.pin.revision)
 await assert.rejects(b.profileIntent({revision:0,name:'Invalid',source:'# ok\nPROCESS-NAME,app,REJECT\nMATCH,All-Proxies',sets:[]}).execute(signal),e=>e.status===400&&e.issues.some(v=>v.line===2&&v.column===1))
 assert.equal((await b.catalog('rule-profiles',profile.pin.id,signal)).source,changedSource)
 phase='references-archive'
 const references=await b.references('domain-sets',ds.pin.id,{limit:1},signal);assert.ok(references.items.includes(profile.pin.id));await assert.rejects(b.archiveIntent('domain-sets',{...dsRead,pin:ds2.pin}).execute(signal),e=>e.status===409)
 const fresh=await b.catalog('rule-profiles',profile.pin.id,signal);const archived=await b.archiveIntent('rule-profiles',fresh).execute(signal);assert.equal(archived.archived,true);assert.equal(archived.cleanup,'not_required')
 const listed=await b.profiles({limit:1},signal);assert.ok(listed.items.length<=1);assert.equal(listed.items[0].pin.id,first.pin.id)
 phase='no-published-routes'
 const routes=await b.routes({limit:25},signal);assert.equal(routes.items.length,0)
 await b.tasks({limit:25},signal);await context.session.logout(signal)
 console.log('B11 ordinary P1 Controller binary + trusted HTTPS + SQLite passed: confirmed default POST/Pin; DomainSet create/edit/read; raw rule source + full set Pin roundtrip; lost edit exact replay; CAS409; line2/column1 errors; references/in-use archive; archive/read lists. Zero routes: subscription multi-node closure deferred, not fabricated.')
}catch{console.error(`B11 ordinary live check failed in ${phase}; raw transport values suppressed.`);process.exitCode=1}finally{context?.dispose();input.password='';await modules.cleanup()}
