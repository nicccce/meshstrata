import type { LiveServices } from './context'
import { requireCapability } from './context'
import * as d from './decoder'
import { decodeNodeMetadata, type NodeMetadata } from './node-metadata'
import { invalid } from './errors'
import { newMutation } from './mutation'
import { resourcePath } from './paths'
export interface LocationSettings { revision: number; enabled: boolean; configured: boolean; provider: 'ipinfo_core'; updated_at: string }
export interface NodeLocation { node_id: string; ip: string; address_source: 'none'|'control_address'|'observed_source_ip'; source: 'none'|'manual'|'ipinfo'; state: 'not_checked'|'queued'|'pending'|'located'|'failed'|'stale'|'manual'|'disabled'|'no_public_ip'; error_code: string; checked_at: string; expires_at: string; metadata: NodeMetadata }
const settings = d.object<LocationSettings>({revision:d.revision,enabled:d.bool,configured:d.bool,provider:d.enumOf(['ipinfo_core']),updated_at:d.timestamp})
const location = d.object<NodeLocation>({node_id:d.id,ip:d.string,address_source:d.enumOf(['none','control_address','observed_source_ip']),source:d.enumOf(['none','manual','ipinfo']),state:d.enumOf(['not_checked','queued','pending','located','failed','stale','manual','disabled','no_public_ip']),error_code:d.pattern(/^(?:[A-Z][A-Z0-9_]{0,63})?$/),checked_at:d.string,expires_at:d.string,metadata:decodeNodeMetadata})
export function createLocation(s: LiveServices) {
 const request = <T>(input: Parameters<typeof s.api.request<T>>[0]) => { requireCapability(s,'nodes');return s.api.request<T>(input) }
 return {
  settings: (signal:AbortSignal) => request({method:'GET',path:'/api/v1/settings/location',signal,decode:settings}),
  // Sensitive input is sent once, never retained in an immutable replay/draft.
  saveSettings: (revision:number,enabled:boolean,token:string|undefined,signal:AbortSignal) => request({method:'PUT',path:'/api/v1/settings/location',signal,body:{expected_revision:revision,enabled,...(token?{token}:{})},decode:settings}),
  read: (id:string,signal:AbortSignal) => request({method:'GET',path:resourcePath('nodes',id,'location'),signal,decode:value=>{const v=location(value);return v.node_id===id&&v.metadata.node_id===id?v:invalid()}}),
  update: (v:NodeLocation,signal:AbortSignal) => request({method:'POST',path:resourcePath('nodes',v.node_id,'location'),signal,body:{...newMutation(v.metadata.revision),ip:v.ip},decode:value=>{const result=location(value);return result.node_id===v.node_id&&result.metadata.node_id===v.node_id?result:invalid()}}),
  batch: (values:NodeLocation[],signal:AbortSignal) => request({method:'POST',path:'/api/v1/nodes/location-batch',signal,body:{nodes:values.map(v=>({node_id:v.node_id,...newMutation(v.metadata.revision),ip:v.ip}))},decode:d.object({items:d.array(d.object<{node_id:string;location?:NodeLocation;error?:{code:string}}>({node_id:d.id,location:d.optional(location),error:d.optional(d.object({code:d.string}))}),50)})}),
 }
}
