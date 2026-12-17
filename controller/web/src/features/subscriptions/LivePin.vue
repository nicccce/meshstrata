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
      r{{ pin.revision }} · {{ pin.id.slice(-6) }} {{ open ? '−' : '+' }}
      <span class="sr-only">{{ t('features.subscriptions.formHelp.details') }}</span>
    </button>
    <code v-if="open">{{ pin.id }} / r{{ pin.revision }} / {{ pin.digest }}</code>
  </span>
</template>
<style scoped>
.pin button {
  background: #f3f1f8; color: #5c5970; padding: 2px 8px; border: 1px solid #e4e1ef;
  min-height: 24px; border-radius: 6px; font: 12px/1.4 ui-monospace, monospace;
}
.pin button:hover { border-color: var(--color-primary); color: var(--color-primary); background: var(--tint); }
code { display: block; margin: 6px 0; color: var(--color-muted); font-size: 12px; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
</style>
