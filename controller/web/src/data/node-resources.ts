import type { LiveServices } from './context';
import { requireCapability } from './context';
import * as d from './decoder';
import { argument, invalid } from './errors';
import { resourcePath } from './paths';
import type { ResourceSnapshot, ResourceMetric } from './resource-snapshot';
export interface ResourceQuery {
    id: string;
    state: 'pending' | 'completed' | 'cancelled' | 'timed_out' | 'disconnected' | 'failed';
    window_ms: number;
    requested_at: string;
    deadline: string;
    completed_at?: string | null;
    error_code?: string;
}
export interface NodeResources {
    contract: 'meshstrata.node.resources.v1';
    node_id: string;
    connection: 'online' | 'offline';
    capability: 'supported' | 'unsupported' | 'offline';
    query: ResourceQuery | null;
    snapshot: ResourceSnapshot | null;
}
const metric = {
    state: d.enumOf(['available', 'partial', 'unavailable']), reason: d.optional(d.pattern(/^[a-z_]{1,64}$/))
} satisfies {
    [K in keyof ResourceMetric]: d.Decode<ResourceMetric[K]>;
};
const real = (min: number, max = Number.MAX_VALUE): d.Decode<number> => v => typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max ? v : invalid();
const percent = d.nullable(real(0, 100)), rate = d.nullable(real(0));
export const uint64: d.Decode<string | null> = v => v === null ? null : typeof v === 'string' && /^(?:0|[1-9][0-9]{0,19})$/.test(v) && BigInt(v) <= 18446744073709551615n ? v : invalid();
export const decodeResourceSnapshot = d.object<ResourceSnapshot>({
    ...metric, contract: d.enumOf(['meshstrata.resources.v1']), started_at: d.timestamp, finished_at: d.timestamp,
    interval: d.object({
        started_at: d.timestamp, ended_at: d.timestamp, elapsed_ms: real(Number.MIN_VALUE, 10000)
    }),
    scope: d.object({
        cpu: d.enumOf(['procfs_visible_all_cpus_not_cgroup_quota']), memory: d.enumOf(['procfs_visible_system_not_process_rss']), disk: d.enumOf(['filesystem_containing_agent_state_dir']), network: d.enumOf(['current_network_namespace_interfaces_not_subscription_usage'])
    }),
    cpu: d.object({
        ...metric, usage_percent: percent, logical_cpus: d.nullable(d.integer(1, 1048576))
    }),
    memory: d.object({
        ...metric, measured_at: d.timestamp, total_bytes: uint64, available_bytes: uint64, used_bytes: uint64, used_percent: percent
    }),
    disk: d.object({
        ...metric, measured_at: d.timestamp, total_bytes: uint64, available_bytes: uint64, used_bytes: uint64, used_percent: percent
    }),
    network: d.object({
        ...metric, interfaces: d.array(d.object({
            ...metric, name: d.pattern(/^[\x21-\x2e\x30-\x7e]{1,64}$/), index: d.integer(1, 2147483647), rx_bytes_per_second: rate, tx_bytes_per_second: rate
        }), 128)
    }),
});
const queryID = d.pattern(/^resq_[0-9a-f]{32}$/);
const decode = d.object<NodeResources>({
    contract: d.enumOf(['meshstrata.node.resources.v1']), node_id: d.id, connection: d.enumOf(['online', 'offline']), capability: d.enumOf(['supported', 'unsupported', 'offline']), query: d.nullable(d.object({
        ...{
            id: queryID, state: d.enumOf(['pending', 'completed', 'cancelled', 'timed_out', 'disconnected', 'failed']), window_ms: d.integer(250, 5000), requested_at: d.timestamp, deadline: d.timestamp
        }, completed_at: d.optional(d.nullable(d.timestamp)), error_code: d.optional(d.pattern(/^[A-Z][A-Z0-9_]{0,63}$/))
    })), snapshot: d.nullable(decodeResourceSnapshot)
});
export function decodeNodeResources(value: unknown, nodeID: string, requestID?: string): NodeResources {
    const v = decode(value);
    if (v.node_id !== nodeID || (requestID && v.query?.id !== requestID) || (!v.query && v.snapshot) || ((v.query?.state === 'completed') !== !!v.snapshot) || (v.query?.state === 'completed' && !v.query.completed_at))
        return invalid();
    return v;
}
export function newResourceRequestID() {
    return 'resq_' + crypto.randomUUID().replaceAll('-', '');
}
export function createNodeResources(s: LiveServices) {
    const path = (id: string, requestID?: string) => {
        requireCapability(s, 'nodes');
        if (requestID)
            queryID(requestID);
        return resourcePath('nodes', id, 'resources');
    };
    return {
        read: (id: string, signal: AbortSignal, requestID?: string) => s.api.request({
            method: 'GET', path: path(id, requestID) + (requestID ? '?request_id=' + requestID : ''), signal, decode: v => decodeNodeResources(v, id, requestID)
        }),
        query: (id: string, requestID: string, signal: AbortSignal) => s.api.request({
            method: 'POST', path: path(id, requestID) + '/query', signal, body: {
                request_id: requestID, window_ms: 1000
            }, statuses: [202], decode: v => decodeNodeResources(v, id, requestID)
        }),
        cancel: (id: string, requestID: string, signal: AbortSignal) => {
            if (!requestID)
                return argument();
            return s.api.request({
                method: 'DELETE', path: path(id, requestID) + '/queries/' + requestID, signal, decode: v => decodeNodeResources(v, id, requestID)
            });
        },
    };
}
