<script setup lang="ts">
import { useI18n } from 'vue-i18n'
const { t } = useI18n()
</script>
<template><main class="standalone content" role="status"><h1>{{ t('live.unavailable') }}</h1><p>{{ t('live.boundary') }}</p></main></template>
