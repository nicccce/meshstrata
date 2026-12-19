import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'
const modules=await loadDataModules()
try {
 const { createNodeMetadata,metadataValues,validNodeDisplayName }=await modules.load('data/node-metadata'),{createHTTP}=await modules.load('data/http')
 const id='node_'+'1'.repeat(32),signal=new AbortController().signal,body={node_id:id,revision:2,node_revision:9,country:'中国',city:'上海',manual_location:true,regulation:'strong_regulation',tags:['生产'],updated_at:'2026-12-05T00:00:00Z'}
 let lost=true;const requests=[];const api=createHTTP({csrf:()=> 'current-csrf',fetcher:async(path,request)=>{requests.push({path,request});if(lost){lost=false;throw Error('lost')}return new Response(JSON.stringify(body),{headers:{'content-type':'application/json'}})}})
 const service=createNodeMetadata({api,capabilities:{nodes:true}}),intent=service.save(id,1,{country:' 中国 ',city:'上海',regulation:'strong_regulation',tags:['生产']})
 await assert.rejects(intent.execute(signal),e=>e.problem.code==='OUTCOME_UNKNOWN');await intent.execute(signal);assert.equal(requests[0].request.body,requests[1].request.body);assert.equal(requests[0].request.headers['X-CSRF-Token'],'current-csrf');assert.equal(JSON.parse(requests[0].request.body).expected_revision,1);assert.ok(!requests[0].request.body.includes('node_revision'))
 body.revision=3
 const renameIntent=service.rename(id,2,'  香港-01  ')
 await renameIntent.execute(signal)
 assert.deepEqual(Object.keys(JSON.parse(requests.at(-1).request.body)).sort(),['expected_revision','idempotency_key','name'])
 assert.equal(JSON.parse(requests.at(-1).request.body).name,'香港-01')
 assert.ok(validNodeDisplayName('edge-01'))
 assert.ok(!validNodeDisplayName('   ') && !validNodeDisplayName('a\nb') && !validNodeDisplayName('测'.repeat(43)))
 assert.throws(()=>service.rename(id,3,'   '))
 assert.deepEqual(metadataValues({country:'',city:'',regulation:'unknown',tags:[]}).tags,[])
 for (const values of [{country:'a'.repeat(81),city:'',regulation:'unknown',tags:[]},{country:'',city:'bad\ncity',regulation:'unknown',tags:[]},{country:'',city:'',regulation:'unknown',tags:['same','same']}]) assert.throws(()=>metadataValues(values))
 api.invalidate();await assert.rejects(intent.execute(signal),e=>e.problem.code==='SESSION_CHANGED')
 console.log('B13 metadata data checks passed: independent CAS, CSRF, immutable exact replay, session guard, limits and explicit clearing.')
}finally{await modules.cleanup()}
