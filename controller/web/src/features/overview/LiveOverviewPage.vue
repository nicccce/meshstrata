<script setup lang="ts">
import { computed, onMounted, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { useB11 } from '../../data/b11/ui'
import { livePageAvailable } from '../../app/access'
import { entityLocation, pageLocation } from '../../app/router'
import Icon from '../../components/Icon.vue'
import StatusBadge from '../../components/StatusBadge.vue'
import MeshArtwork from '../../components/MeshArtwork.vue'

const ui = useB11(), { b, date, busy, error } = ui
const { t } = useI18n()
const l = (key: string) => t('features.overview.dashboard.'+key)
const snapshot = shallowRef<Awaited<ReturnType<typeof b.overview>>>()
const updated = shallowRef('')
const links = ['nodes','routes','subscriptions','activity'] as const
const steps = ['nodes','routes','subscriptions'] as const
const next = computed(() => {
  if (!snapshot.value) return
  const [nodes,routes,subs] = snapshot.value
  if (!nodes.items.length) return { index: 0, label: 'nodes', to: pageLocation('node-new') }
  if (routes.items.some(r => r.published)) {
    if (!subs.items.length) return { index: 2, label: 'subscriptions', to: pageLocation('subscription-new') }
    return
  }
  if (routes.next_cursor) return
  if (!routes.items.length && !nodes.next_cursor && nodes.items.every(n => n.control !== 'online'))
    return { index: 0, label: 'continue', to: nodes.items.length === 1 ? entityLocation('node',nodes.items[0]!.id) : pageLocation('nodes') }
  return { index: 1, label: 'routes', to: routes.items.length ? pageLocation('routes') : pageLocation('route-new') }
})
async function load() {
  const value = await ui.run(signal => b.overview({limit:25},signal))
  if (value) { snapshot.value = value; updated.value = new Date().toISOString() }
}
onMounted(load)
</script>
<template>
  <div :aria-busy="busy">
    <header>
      <h1>{{ t('nav.overview') }}</h1>
      <small v-if="updated">{{ t('features.overview.dashboard.updated',{ time: date(updated) }) }}</small>
      <button :disabled="busy" @click="load"><Icon name="refresh" :size="16" /> {{ l('refresh') }}</button>
    </header>
    <p v-if="busy && !snapshot" role="status">{{ t('features.routes.live.loading') }}</p>
    <p v-if="error" class="field-error" role="alert">{{ l('refreshError') }}</p>
    <template v-if="snapshot">
      <div class="metrics">
        <RouterLink v-for="(item,i) in links" :key="item" :to="pageLocation(item)" class="panel metric"
          :title="snapshot[i]!.next_cursor ? l('limit') : undefined">
          <span class="badge"><Icon :name="item" :size="21" /></span>
          <span>{{ item === 'activity' ? l('tasks') : t('nav.'+item) }}</span>
          <strong>{{ snapshot[i]!.items.length }}{{ snapshot[i]!.next_cursor ? '+' : '' }}</strong>
        </RouterLink>
      </div>
      <section v-if="next && livePageAvailable(ui.context,next.to.name)" class="panel guide">
        <MeshArtwork class="art" />
        <ol :aria-label="l('start')">
          <li v-for="(step,i) in steps" :key="step" :class="{current: i === next.index}">
            <span><Icon v-if="i < next.index" name="check" :size="15" /><template v-else>{{ i+1 }}</template></span>{{ t('nav.'+step) }}
          </li>
        </ol>
        <h2>{{ l('start') }}</h2><p>{{ l(next.label+'Hint') }}</p>
        <RouterLink :to="next.to" class="primary-link">{{ l(next.label) }} <Icon name="arrow" /></RouterLink>
      </section>
      <div class="system-grid">
        <article class="panel">
          <header><h2>{{ l('latest') }}</h2><RouterLink :to="pageLocation('nodes')">{{ l('all') }}</RouterLink></header>
          <RouterLink v-for="node in snapshot[0].items.slice(0,5)" :key="node.id" class="row" :to="entityLocation('node',node.id)">
            <span>{{ node.name }}<small>{{ node.address || node.controlAddress }}</small></span><StatusBadge :status="node.control" />
          </RouterLink>
          <p v-if="!snapshot[0].items.length" class="empty"><Icon name="nodes" :size="29" />{{ l('noNodes') }}</p>
        </article>
        <article class="panel">
          <header><h2>{{ l('activity') }}</h2><RouterLink :to="pageLocation('activity')">{{ l('all') }}</RouterLink></header>
          <RouterLink v-for="task in snapshot[3].items.slice(0,5)" :key="task.id" class="row" :to="entityLocation('release',task.id)">
            <span>{{ l(task.kind) }}<small>{{ date(task.created_at) }}</small></span><StatusBadge :status="task.state" :label="l(task.state)" />
          </RouterLink>
          <p v-if="!snapshot[3].items.length" class="empty"><Icon name="activity" :size="29" />{{ l('noTasks') }}</p>
        </article>
      </div>
    </template>
  </div>
</template>
<style scoped>
header,.row{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header{margin-bottom:20px}
header :is(h1,h2){margin:0 auto 0 0}
small{display:block;color:var(--color-muted);font-size:12px}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px}
.metric{display:grid;grid-template-columns:auto 1fr;align-items:center;gap:0 16px;color:var(--color-muted);padding:20px}
.badge{grid-row:span 2;display:grid;place-items:center;width:44px;height:44px;border-radius:13px;background:var(--tint);color:var(--color-primary)}
.metric:nth-child(2) .badge{color:#355fbe;background:#edf3ff}
.metric:nth-child(3) .badge{color:#117867;background:#e5f7f2}
.metric:nth-child(4) .badge{color:#ac6016;background:#fff3e6}
.metric strong{font-size:28px;line-height:1.25;color:var(--color-text);font-weight:630;font-variant-numeric:tabular-nums}
.metric:hover{border-color:#cba9d4;box-shadow:0 5px 16px #6608740c}
.guide{isolation:isolate;position:relative;overflow:hidden;background:linear-gradient(104deg,#fbf8ff,#f2e5f8);border-color:#eadff2;padding:26px 30px}
.guide h2{font-size:22px;margin:20px 0 6px}
.guide p{margin:0 0 18px;max-width:60%}
.art{position:absolute;right:0;bottom:-22%;width:44%;height:116%;z-index:-1;color:#aa60bf;mask-image:linear-gradient(to right,transparent,#000)}
ol,li,li span{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--color-muted);padding:0;margin:0}
li span{justify-content:center;background:white;width:24px;height:24px;border:1px solid #e3d8eb;border-radius:50%}
li+li:before{content:'';width:36px;border-top:1px solid #d7c7df}
.current{color:var(--color-primary);font-weight:600}
.current span{background:var(--color-primary);color:white;border:none}
a{text-decoration:none}
.row{justify-content:space-between;border-top:1px solid var(--color-border);padding:12px 0;color:var(--color-text)}
.row:hover{color:var(--color-primary)}
.empty{display:grid;text-align:center;justify-items:center;gap:12px;padding:26px 0;font-size:13px}
.empty svg{color:#a7a2b4}
@media(max-width:1120px){.metrics{grid-template-columns:1fr 1fr;gap:12px;margin-bottom:18px}.metric{margin:0}}
@media(max-width:650px){header small,.art{display:none}.metric{padding:14px;gap:0 9px}.badge{width:31px;height:34px}.metric strong{font-size:23px}.guide{padding:20px}.guide p{max-width:none}li+li:before{width:10px}ol{flex-wrap:wrap}.system-grid{gap:0}}
</style>
