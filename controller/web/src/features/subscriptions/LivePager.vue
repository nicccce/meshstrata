<script setup lang="ts">
import { useI18n } from 'vue-i18n'
defineProps<{ page: number; previous: boolean; next: boolean; busy: boolean }>()
defineEmits<{ previous: []; next: []; refresh: [] }>()
const { t } = useI18n(); const l = (key: string) => t(`features.subscriptions.live.${key}`)
</script>
<template><nav class="bar" :aria-label="l('page')"><button :disabled="busy" @click="$emit('refresh')">{{ l('refresh') }}</button><template v-if="previous || next"><button :disabled="busy || !previous" @click="$emit('previous')">{{ l('previous') }}</button><span>{{ l('page') }} {{ page }}</span><button :disabled="busy || !next" @click="$emit('next')">{{ l('next') }}</button></template></nav></template>
