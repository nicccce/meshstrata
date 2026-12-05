import assert from 'node:assert/strict'
import { loadDataModules } from './data-test-loader.mjs'
const modules=await loadDataModules()
try{
 const {createLocation}=await modules.load('data/location'),{createHTTP}=await modules.load('data/http')
 const id='node_'+'1'.repeat(32),signal=new AbortController().signal,stamp='2026-12-05T00:00:00Z'
 const settings={revision:2,enabled:true,configured:true,provider:'ipinfo_core',updated_at:stamp,token:'never-read-back'}
 const metadata={node_id:id,revision:5,node_revision:9,country:'Fixture',city:'City',manual_location:false,regulation:'unknown',tags:[],updated_at:stamp}
 const location={node_id:id,ip:'8.8.8.8',address_source:'control_address',source:'ipinfo',state:'located',error_code:'',checked_at:stamp,expires_at:stamp,metadata}
 const requests=[];let result=settings
 const api=createHTTP({csrf:()=> 'csrf-memory',fetcher:async(path,options)=>{requests.push({path,options});return new Response(JSON.stringify(result),{headers:{'content-type':'application/json'}})}})
 const service=createLocation({api,capabilities:{nodes:true}})
 const read=await service.settings(signal);assert.equal(read.token,undefined)
 const written=await service.saveSettings(1,true,'owned-ephemeral-token',signal);assert.equal(written.token,undefined);assert.equal(requests.at(-1).options.headers['X-CSRF-Token'],'csrf-memory');assert.equal(JSON.parse(requests.at(-1).options.body).token,'owned-ephemeral-token')
 await service.saveSettings(2,false,undefined,signal);assert.equal(Object.hasOwn(JSON.parse(requests.at(-1).options.body),'token'),false)
 result=location;assert.equal((await service.read(id,signal)).metadata.node_revision,9);await service.update(location,signal);const body=JSON.parse(requests.at(-1).options.body);assert.equal(body.expected_revision,5);assert.equal(body.ip,'8.8.8.8');assert.equal(Object.hasOwn(body,'node_revision'),false)
 result={...location,node_id:'node_'+'2'.repeat(32)};await assert.rejects(service.read(id,signal),e=>e.problem.code==='INVALID_API_RESPONSE')
 result={items:[{node_id:id,location}]};await service.batch([location],signal);assert.equal(JSON.parse(requests.at(-1).options.body).nodes.length,1)
 assert.ok(requests.every(r=>!r.path.includes('token')&&!r.path.includes('8.8.8.8')))
 console.log('B13 location data checks passed: secret write-only/retention, CSRF, independent metadata CAS/IP association, bounded batch and controlled paths.')
}finally{await modules.cleanup()}
