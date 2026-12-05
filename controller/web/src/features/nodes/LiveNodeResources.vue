<script setup lang="ts">
import { computed, ref, shallowRef, watch, onBeforeUnmount } from 'vue';
import { useI18n } from 'vue-i18n';
import { createNodeResources, newResourceRequestID, type NodeResources } from '../../data/node-resources';
import { boundedResourceQuery } from '../../data/resource-query';
import { pollUntil } from '../../data/operations';
import { APIError } from '../../data/errors';
import { useB10Action } from '../routes/live';
import ResourceSnapshot from './ResourceSnapshot.vue';
const props = defineProps<{
    nodeId: string;
}>(), { t } = useI18n(), a = useB10Action(), l = (key: string) => t(`features.nodes.resources.${key}`);
const service = createNodeResources({
    api: a.context.api!, read: a.context.read!, session: a.context.session!, get capabilities() {
        return a.context.capabilities;
    }
});
let generation = 0;
const current = shallowRef<NodeResources>(), lastSuccess = shallowRef<NodeResources>(), pending = shallowRef<{
    nodeID: string;
    id: string;
    owned: boolean;
}>(), notice = ref('');
const queryBusy = computed(() => a.busy.value && !!pending.value), eligible = computed(() => current.value?.capability === 'supported' && current.value.connection === 'online' && !pending.value && !a.busy.value);
const errorLabel = computed(() => {
    const code = a.error.value?.problem.code;
    if (code === 'RESOURCE_OFFLINE')
        return l('offline');
    if (code === 'RESOURCE_UNSUPPORTED' || a.error.value?.status === 501)
        return l('unsupported');
    if (code === 'RESOURCE_BUSY')
        return l('busy');
    if (code === 'RESOURCE_RATE_LIMIT')
        return l('rateLimited');
    if (code === 'RESOURCE_CAPACITY')
        return l('capacity');
    if (code === 'RESOURCE_QUERY_STALE')
        return l('stale');
    if (code === 'STATUS_QUERY_TIMEOUT' || code === 'POLL_EXPIRED')
        return l('timeout');
    if (a.error.value?.status === 404)
        return l('apiUnavailable');
    return l('failed');
});
function accept(value: NodeResources) {
    current.value = value;
    if (value.query?.state === 'completed' && value.snapshot?.state !== 'unavailable')
        lastSuccess.value = value;
    if (value.query?.state === 'pending') {
        if (!pending.value)
            pending.value = {
                nodeID: value.node_id, id: value.query.id, owned: false
            };
    }
    else
        pending.value = undefined;
}
async function follow(value: NodeResources, signal: AbortSignal) {
    if (value.query?.state !== 'pending')
        return value;
    return pollUntil({
        signal, budgetMs: 12000, intervalMs: 500, maxAttempts: 25, query: s => service.read(value.node_id, s, value.query!.id), done: v => v.query?.state !== 'pending'
    });
}
function release(target: {
    nodeID: string;
    id: string;
} | undefined) {
    if (!target || a.context.api!.signal.aborted)
        return;
    void boundedResourceQuery(signal => service.cancel(target.nodeID, target.id, signal), a.context.api!.signal, 3000).catch(() => {
    });
}
function load(followPending = false) {
    if (a.busy.value)
        return;
    generation++;
    notice.value = '';
    const id = props.nodeId;
    void a.run(signal => boundedResourceQuery(async (s) => {
        const value = await service.read(id, s, pending.value?.id);
        return followPending ? follow(value, s) : value;
    }, signal, 15000), accept).then(() => {
        if (a.error.value?.problem.code === 'RESOURCE_QUERY_STALE')
            pending.value = undefined;
    });
}
async function query() {
    if (!eligible.value)
        return;
    generation++;
    notice.value = '';
    const target = {
        nodeID: props.nodeId, id: newResourceRequestID(), owned: true
    };
    pending.value = target;
    current.value = {
        ...current.value!, query: null, snapshot: null
    };
    await a.run(signal => boundedResourceQuery(async (s) => {
        let value: NodeResources;
        try {
            value = await service.query(target.nodeID, target.id, s);
        }
        catch (error) {
            if (!(error instanceof APIError && error.problem.code === 'OUTCOME_UNKNOWN'))
                throw error;
            value = await service.read(target.nodeID, s, target.id);
        }
        if (!s.aborted && pending.value?.id === target.id)
            current.value = value;
        return follow(value, s);
    }, signal, 15000), accept);
    if (a.error.value) {
        if (current.value && a.error.value.problem.code === 'RESOURCE_OFFLINE')
            current.value = {
                ...current.value, connection: 'offline', capability: 'offline'
            };
        if (current.value && a.error.value.problem.code === 'RESOURCE_UNSUPPORTED')
            current.value = {
                ...current.value, capability: 'unsupported'
            };
        if (['RESOURCE_OFFLINE', 'RESOURCE_UNSUPPORTED', 'RESOURCE_QUERY_STALE', 'RESOURCE_BUSY', 'FORBIDDEN', 'UNAUTHENTICATED'].includes(a.error.value.problem.code) || a.error.value.status === 404)
            pending.value = undefined;
        else if (pending.value) {
            release(target);
            pending.value = undefined;
        }
    }
}
async function cancel() {
    const epoch = ++generation, target = pending.value;
    pending.value = undefined;
    a.cancel();
    notice.value = l('cancelled');
    if (!target)
        return;
    try {
        const result = await boundedResourceQuery(signal => service.cancel(target.nodeID, target.id, signal), a.context.api!.signal, 3000);
        if (epoch === generation && props.nodeId === target.nodeID && !pending.value) {
            accept(result);
            notice.value = result.query?.state === 'cancelled' ? l('serverCancelled') : l('cancelResult');
        }
    }
    catch {
        if (epoch === generation && props.nodeId === target.nodeID && !pending.value) {
            pending.value = target;
            notice.value = l('cancelUnconfirmed');
        }
    }
}
watch(() => props.nodeId, () => {
    const old = pending.value;
    if (old?.owned)
        release(old);
    a.cancel();
    pending.value = undefined;
    current.value = undefined;
    lastSuccess.value = undefined;
    notice.value = '';
    load();
}, {
    immediate: true
});
onBeforeUnmount(() => {
    generation++;
    if (pending.value?.owned)
        release(pending.value);
    a.cancel();
});
</script>
<template><section class="panel node-resources" :aria-label="l('title')"><h2>{{ l('title') }}</h2><p>{{ l('help') }}</p>
<div class="actions"><button :disabled="!eligible" @click="query">{{ l('query') }}</button><button v-if="pending||queryBusy" @click="cancel">{{ l('cancel') }}</button><button :disabled="a.busy.value" @click="load(true)">{{ l('read') }}</button></div>
<p v-if="queryBusy" role="status">{{ l('inProgress') }}</p><p v-if="notice" role="status">{{ notice }}</p><p v-if="a.error.value" role="alert">{{ errorLabel }} <strong>{{ a.error.value.status||'' }} {{ a.error.value.problem.code }}</strong><span v-if="a.error.value.retryAfterMs"> · {{ l('retryAfter') }} {{ a.error.value.retryAfterMs/1000 }} s</span></p>
<p v-if="current?.capability==='offline'">{{ l('offline') }}</p><p v-else-if="current?.capability==='unsupported'">{{ l('unsupported') }}</p>
<p v-if="current?.query">{{ l('currentQuery') }}: {{ l('queryStates.'+current.query.state) }} · {{ current.query.requested_at }}<br>{{ l('requestedWindow') }}: {{ current.query.window_ms }} ms <span v-if="current.query.error_code">· {{ current.query.error_code }}</span></p>
<p v-if="current?.query?.state==='timed_out'" role="alert">{{ l('timeout') }}</p><p v-if="current?.query?.state==='disconnected'" role="alert">{{ l('offline') }}</p><p v-if="current?.query?.state==='failed'" role="alert">{{ l('failed') }}</p>
<p v-if="lastSuccess?.query?.completed_at">{{ l('lastSuccess') }}: {{ lastSuccess.query.completed_at }}</p><p v-else>{{ l('empty') }}</p>
<ResourceSnapshot v-if="current?.snapshot&&current.snapshot.state==='unavailable'" :snapshot="current.snapshot" />
<template v-if="lastSuccess?.snapshot"><h3 v-if="current?.snapshot!==lastSuccess.snapshot">{{ l('retained') }}</h3><ResourceSnapshot :snapshot="lastSuccess.snapshot" /></template>
</section></template>
<style scoped>.node-resources{min-width:0}.actions{display:flex;gap:10px;flex-wrap:wrap}button{min-height:44px;padding:8px 12px;font:inherit}p{line-height:1.7;overflow-wrap:anywhere}</style>
