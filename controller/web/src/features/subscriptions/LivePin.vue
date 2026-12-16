<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { PinWire } from '../../data/contracts'
defineProps<{ pin: PinWire }>()
const { t } = useI18n()
const open = ref(false)
</script>
<template>
  <span class="pin">
    <button type="button" :aria-expanded="open" @click.prevent.stop="open=!open">
      r{{ pin.revision }} · {{ pin.id.slice(-8) }} {{ open ? '−' : '+' }}
      <span class="sr-only">{{ t('features.subscriptions.formHelp.details') }}</span>
    </button>
    <code v-if="open">{{ pin.id }} / {{ pin.revision }} / {{ pin.digest }}</code>
  </span>
</template>
<style scoped>
.pin button{background:var(--tint);color:var(--color-primary);padding:3px 8px;border:0;min-height:26px;font:12px/1.5 monospace}
code{display:block;margin:6px 0;color:var(--color-muted)}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
</style>
