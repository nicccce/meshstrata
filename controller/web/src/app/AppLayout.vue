<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { appContext, contextEpoch } from './context'
import LiveUnavailable from '../components/LiveUnavailable.vue'
const DemoLayout = defineAsyncComponent(() => import('./DemoLayout.vue'))
</script>
<template><DemoLayout v-if="appContext.mode === 'demo'" :key="contextEpoch" /><LiveUnavailable v-else :key="contextEpoch" /></template>
