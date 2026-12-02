<script setup lang="ts">
import { onMounted, shallowRef } from 'vue'
import { RouterLink } from 'vue-router'
import { useB11 } from '../../data/b11/ui'
import LiveFrame from '../subscriptions/LiveFrame.vue'
const ui=useB11(),{b,l,date,busy,error,notice}=ui, snapshot=shallowRef<Awaited<ReturnType<typeof b.overview>>>()
async function load(){const value=await ui.run(signal=>b.overview({limit:25},signal));if(value)snapshot.value=value}
onMounted(load)
</script>
<template><LiveFrame :title="l('overview')" :busy="busy" :error="error" :notice="notice"><p>{{ l('scope') }} {{ l('taskHint') }}</p><button :disabled="busy" @click="load">{{ l('snapshot') }}</button><div v-if="snapshot" class="columns"><article class="card"><h2>{{ l('nodes') }}</h2><p>{{ l('items') }}: {{ snapshot[0].items.length }}</p><p>{{ l('online') }}: {{ snapshot[0].items.filter(n=>n.control==='online').length }}</p><RouterLink :to="{name:'nodes'}">{{ l('open') }}</RouterLink></article><article class="card"><h2>{{ l('routes') }}</h2><p>{{ l('items') }}: {{ snapshot[1].items.length }}</p><p>{{ l('published') }}: {{ snapshot[1].items.filter(r=>r.published!==null).length }}</p><RouterLink :to="{name:'routes'}">{{ l('open') }}</RouterLink></article><article class="card"><h2>{{ l('subscriptions') }}</h2><p>{{ l('items') }}: {{ snapshot[2].items.length }}</p><RouterLink :to="{name:'subscriptions'}">{{ l('open') }}</RouterLink></article><article class="card"><h2>{{ l('tasks') }}</h2><p>{{ l('items') }}: {{ snapshot[3].items.length }}</p><RouterLink :to="{name:'activity'}">{{ l('open') }}</RouterLink></article></div><p>{{ l('unavailable') }}</p><p>{{ l('safe') }}</p></LiveFrame></template>
