import assert from 'node:assert/strict'
import { resourceResult,resourceNodeID,resourceQueryID } from './resource-fixture.mjs'
import { loadDataModules } from './data-test-loader.mjs'
const modules=await loadDataModules()
try {
 const {decodeNodeResources,createNodeResources,uint64}=await modules.load('data/node-resources'),{createHTTP}=await modules.load('data/http')
 const {boundedResourceQuery}=await modules.load('data/resource-query'),{resourceBytes,resourceNumber}=await modules.load('data/resource-snapshot')
 assert.equal(resourceBytes(null,'en'),undefined);assert.equal(resourceBytes('0','en'),'0 B');assert.equal(resourceBytes('18446744073709551615','en'),'18,446,744,073,709,551,615 B');assert.equal(resourceNumber(null,'en','%'),undefined);assert.equal(resourceNumber(0,'en','%'),'0%');assert.notEqual(resourceNumber(0.000001,'en',' B/s'),'0 B/s')
 assert.equal(await boundedResourceQuery(async()=> 'one sample',new AbortController().signal,1000),'one sample')
 let finish;const cancelled=new AbortController(),old=boundedResourceQuery(()=>new Promise(resolve=>{finish=resolve}),cancelled.signal,1000);cancelled.abort();await assert.rejects(old,e=>e.problem.code==='REQUEST_CANCELLED');finish('late')
 await assert.rejects(boundedResourceQuery(()=>new Promise(()=>{}),new AbortController().signal,10),e=>e.problem.code==='STATUS_QUERY_TIMEOUT')
 let reads=0;const before=new AbortController();before.abort();await assert.rejects(boundedResourceQuery(async()=>{reads++;return'bad'},before.signal,1000),e=>e.problem.code==='REQUEST_CANCELLED');assert.equal(reads,0)
 const id=resourceNodeID(1),requestID=resourceQueryID(1),sample=resourceResult(id,requestID),requests=[]
 const api=createHTTP({csrf:()=> 'csrf-memory',fetcher:async(path,options)=>{requests.push({path,options});return new Response(JSON.stringify(sample),{status:options.method==='POST'?202:200,headers:{'content-type':'application/json'}})}}),service=createNodeResources({api,capabilities:{nodes:true}}),signal=new AbortController().signal
 assert.equal(decodeNodeResources(sample,id,requestID).snapshot.memory.total_bytes,'18446744073709551615')
 for(const value of [0,18446744073709552000,'18446744073709551616','01','-1','1.1',''])assert.throws(()=>uint64(value))
 for(const result of [{...sample,node_id:resourceNodeID(2)},{...sample,query:{...sample.query,id:resourceQueryID(2)}},{...sample,snapshot:null},{...sample,query:{...sample.query,state:'pending'}}])assert.throws(()=>decodeNodeResources(result,id,requestID))
 await service.read(id,signal);await service.query(id,requestID,signal);await service.read(id,signal,requestID);await service.cancel(id,requestID,signal)
 assert.equal(requests[1].path,`/api/v1/nodes/${id}/resources/query`);assert.deepEqual(JSON.parse(requests[1].options.body),{request_id:requestID,window_ms:1000});assert.equal(requests[1].options.headers['X-CSRF-Token'],'csrf-memory');assert.equal(requests[2].path,`/api/v1/nodes/${id}/resources?request_id=${requestID}`);assert.equal(requests[3].options.method,'DELETE');assert.equal(requests[3].path,`/api/v1/nodes/${id}/resources/queries/${requestID}`);assert.equal(requests[3].options.headers['X-CSRF-Token'],'csrf-memory')
 console.log('Resource query state checks passed: uint64 precision, null/zero/tiny-rate distinction, one-shot operation, cancellation and bounded timeout.')
}finally {await modules.cleanup()}
