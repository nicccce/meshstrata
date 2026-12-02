<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { useAppContext } from '../../app/context'
const context = useAppContext()
const Demo = defineAsyncComponent(() => import('./DemoLoginPage.vue'))
const Live = defineAsyncComponent(() => import('./LiveLoginPage.vue'))
</script>
<template><Demo v-if="context.mode === 'demo'" /><Live v-else /></template>
