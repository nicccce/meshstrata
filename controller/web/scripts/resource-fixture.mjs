// Synthetic HTTP contract fixtures only; never counted as an Agent measurement.
export const resourceNodeID=n=>'node_'+String(n).padStart(32,'0')
export const resourceQueryID=n=>'resq_'+String(n).padStart(32,'0')
export function resourceSnapshot(partial=false){const at='2026-12-05T12:00:01Z',available={state:'available'};return {
 contract:'meshstrata.resources.v1',state:partial?'partial':'available',started_at:'2026-12-05T12:00:00Z',finished_at:at,
 interval:{started_at:'2026-12-05T12:00:00Z',ended_at:at,elapsed_ms:1000.25},
 scope:{cpu:'procfs_visible_all_cpus_not_cgroup_quota',memory:'procfs_visible_system_not_process_rss',disk:'filesystem_containing_agent_state_dir',network:'current_network_namespace_interfaces_not_subscription_usage'},
 cpu:{state:partial?'unavailable':'available',...(partial?{reason:'counter_reset'}:{}),usage_percent:partial?null:0,logical_cpus:partial?null:2},
 memory:{...available,measured_at:at,total_bytes:'18446744073709551615',available_bytes:'18446744073709551615',used_bytes:'0',used_percent:0},
 disk:{...available,measured_at:at,total_bytes:'100000000000',available_bytes:'40000000000',used_bytes:'60000000000',used_percent:60},
 network:{state:partial?'partial':'available',interfaces:[{state:partial?'partial':'available',...(partial?{reason:'counter_reset'}:{}),name:'eth0',index:2,rx_bytes_per_second:partial?null:0,tx_bytes_per_second:partial?null:0.000001},...(partial?[{state:'available',name:'lo',index:1,rx_bytes_per_second:0,tx_bytes_per_second:0}]:[])]},
}}
export function resourceResult(nodeID,requestID,state='completed',partial=false){return {contract:'meshstrata.node.resources.v1',node_id:nodeID,connection:'online',capability:'supported',query:requestID?{id:requestID,state,window_ms:1000,requested_at:'2026-12-05T12:00:00Z',deadline:'2026-12-05T12:00:10Z',...(state==='completed'?{completed_at:partial?'2026-12-05T12:00:02Z':'2026-12-05T12:00:01Z'}:{})}:null,snapshot:state==='completed'&&requestID?resourceSnapshot(partial):null}}
