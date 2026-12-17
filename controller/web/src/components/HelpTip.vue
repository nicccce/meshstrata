<script setup lang="ts">
import { ref } from 'vue'
import { NTooltip } from 'naive-ui'
defineProps<{ text: string }>()
const visible = ref(false)
</script>
<template>
  <NTooltip trigger="manual" :show="visible" placement="top" :style="{ maxWidth: 'min(300px, 82vw)', lineHeight: '1.65' }" @clickoutside="visible=false">
    <template #trigger>
      <button type="button" class="help-tip" :aria-label="text"
        @mouseenter="visible=true" @mouseleave="visible=false"
        @focus="visible=true" @blur="visible=false" @keydown.esc="visible=false"
        @click.prevent.stop="visible=!visible">?</button>
    </template>
    {{ text }}
  </NTooltip>
</template>
<style scoped>
button.help-tip {
  display: inline-grid; place-items: center; vertical-align: middle; margin: 0 4px;
  width: 18px; height: 18px; min-height: 18px; padding: 0; border-radius: 50%;
  background: var(--tint); color: var(--color-primary); border: 1px solid #dfcbe6;
  font: 600 12px/1 system-ui; cursor: help;
}
</style>
