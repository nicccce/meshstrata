<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { useAppContext } from '../../app/context'
const context = useAppContext()
const Page = defineAsyncComponent(() => context.mode === 'live' ? import('./LiveSubscriptionEditorPage.vue') : import('./DemoSubscriptionEditorPage.vue'))
</script>
<template><Page :key="context.mode === 'live' ? String($route.name) + JSON.stringify($route.params) : undefined" /></template>
