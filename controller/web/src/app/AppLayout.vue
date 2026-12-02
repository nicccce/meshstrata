<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { appContext, contextEpoch } from './context'
import LiveLayout from './LiveLayout.vue'
const DemoLayout = defineAsyncComponent(() => import('./DemoLayout.vue'))
</script>
<template><DemoLayout v-if="appContext.mode === 'demo'" :key="contextEpoch" /><LiveLayout v-else :key="contextEpoch" /></template>
