import assert from 'node:assert/strict'
import { writeFile } from 'node:fs/promises'
import { loadDataModules } from '../../../controller/web/scripts/data-test-loader.mjs'
const modules = await loadDataModules()
let context, phase='input'
const capturedSecrets=new Set()
const chunks=[];for await (const chunk of process.stdin) chunks.push(chunk)
const input=JSON.parse(Buffer.concat(chunks).toString())
try {
  const { createLiveContext }=await modules.load('data/context')
  const Q=await modules.load('data/quick-setup'),D=await modules.load('data/decoder')
  const { newMutation }=await modules.load('data/mutation')
  let cookie='',dropPlan=false
  const browserFetch=async(path,options)=>{
    const headers={...options.headers,Origin:input.origin,...(cookie?{Cookie:cookie}:{})}
    const response=await fetch(new URL(path,input.origin),{...options,headers})
    const set=response.headers.get('set-cookie');if(set){cookie=set.split(';')[0];capturedSecrets.add(cookie.slice(cookie.indexOf('=')+1))}
    try {const body=await response.clone().json();for(const key of ['csrf_token','token'])if(typeof body[key]==='string')capturedSecrets.add(body[key])}catch{}
    if(dropPlan && path.endsWith('/setup-plan')){dropPlan=false;await response.arrayBuffer();throw Error('lost response fixture')}
    return response
  }
  const signal=new AbortController().signal
  context=createLiveContext({fetcher:browserFetch})
  await context.session.login(input.username,input.password,signal);await context.refreshCapabilities(signal)
  const setup=Q.createQuickSetup(context.services())
  phase='discover';assert.equal(Q.quickSetupAvailable,false);assert.equal((await setup.discover(signal)).setup.api_installed,true);assert.equal(context.capabilities.nodeSetup,false)
  for(const info of input.nodes){
    phase='ready';const status=await setup.status(info.id,signal);assert.equal(status.state,'ready');assert.deepEqual(status.prepared.hop.node_config,status.prepared.hop.socket)
    const redacted=Q.decodeSetupStatus({...status,enrollment_token:'fixture-secret',private_key:'fixture-secret'});assert.ok(!JSON.stringify(redacted).includes('fixture-secret'))
    assert.throws(()=>Q.decodeSetupStatus({...status,state:'unrecognized'}));assert.throws(()=>Q.decodeSetupStatus({...status,prepared:null}));assert.throws(()=>Q.decodeSetupStatus({...status,node_revision:status.node_revision+1}))
    phase='apply-replay';const m=info.apply;const replay=await setup.applyIntent(info.id,m.plan,m.report,m,signal).execute(signal);assert.equal(replay.state,'observing');assert.equal((await setup.status(info.id,signal)).state,'ready')
    await assert.rejects(setup.applyIntent(info.id,m.plan,m.report,newMutation(m.expected_revision),signal).execute(signal),e=>e.status===409)
  }
  phase='create';const created=await context.api.request({method:'POST',path:'/api/v1/nodes',signal,body:{...newMutation(0),name:'setup adapter',connection_mode:'direct',role:'node',control_address:'127.0.0.1',proxy_address:'127.0.0.1'},decode:D.object({node_id:D.id,revision:D.revision})})
  phase='plan-replay';const node=await context.read.node(created.node_id,signal),intent=setup.planIntent(created.node_id,input.choices,newMutation(node.revision),signal)
  dropPlan=true;await assert.rejects(intent.execute(signal),e=>e.problem.code==='OUTCOME_UNKNOWN');const planned=await intent.execute(signal);assert.equal((await setup.status(node.id,signal)).plan.id,planned.plan.id)
  await assert.rejects(setup.planIntent(node.id,input.choices,newMutation(node.revision+1),signal).execute(signal),e=>e.status===409)
  console.log('Q1-A actual shared adapter: v1/v2 discovery, ready/SocketPin decoder, exact plan+apply replay, CAS409, safe DTO passed')
} catch {console.error(`Q1-A adapter failed in ${phase}; raw diagnostics suppressed`);process.exitCode=1}
finally {context?.dispose();if(input.password)capturedSecrets.add(input.password);await writeFile(input.secret_file,JSON.stringify({secrets_base64:[...capturedSecrets].filter(Boolean).map(v=>Buffer.from(v).toString('base64'))}),{mode:0o600,flag:'wx'});input.password='';await modules.cleanup()}
