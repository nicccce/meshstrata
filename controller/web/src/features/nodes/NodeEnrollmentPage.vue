<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { useAppContext } from '../../app/context'
const context = useAppContext()
const DemoPage = defineAsyncComponent(() => import('./DemoNodeEnrollmentPage.vue'))
const LivePage = defineAsyncComponent(() => import('./LiveNodeSetupPage.vue'))
</script>
<template><DemoPage v-if="context.mode === 'demo'" /><LivePage v-else /></template>
