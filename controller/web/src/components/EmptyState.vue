<script setup lang="ts">
import { NButton } from 'naive-ui'
import { useI18n } from 'vue-i18n'
import Icon from './Icon.vue'

defineProps<{ title?: string; description?: string; filtered?: boolean; actionLabel?: string; icon?: 'nodes' | 'routes' | 'subscriptions' | 'rule-profiles' | 'activity' | 'info' }>()
defineEmits<{ action: []; clear: [] }>()
const { t } = useI18n()
</script>
<template>
  <section class="panel state-panel">
    <div class="state-icon"><Icon :name="icon ?? 'info'" :size="24" /></div>
    <h2>{{ title ?? t('common.empty') }}</h2>
    <p v-if="description">{{ description }}</p>
    <NButton v-if="filtered" @click="$emit('clear')">{{ t('common.clear') }}</NButton>
    <NButton v-else-if="actionLabel" type="primary" @click="$emit('action')">{{ actionLabel }}</NButton>
    <slot />
  </section>
</template>
