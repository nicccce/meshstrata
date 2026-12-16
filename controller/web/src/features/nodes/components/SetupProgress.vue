<script setup lang="ts">
defineProps<{ label: string; steps: string[]; current: number; complete?: boolean }>()
</script>

<template>
  <ol class="progress-track" :aria-label="label">
    <li v-for="(step,index) in steps" :key="step" :aria-current="current === index ? 'step' : undefined"
      :class="{ current: current === index, complete: current > index || complete }">
      <span class="progress-marker" aria-hidden="true">{{ current > index || complete ? '✓' : index + 1 }}</span>
      <span>{{ step }}</span>
    </li>
  </ol>
</template>

<style scoped>
.progress-track { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 12px; list-style: none; padding: 0; margin: 0; }
.progress-track li { display: flex; align-items: center; gap: 8px; color: var(--color-muted); }
.progress-marker { width: 25px; height: 25px; flex: 0 0 25px; display: grid; place-items: center; border: 1px solid var(--color-border); border-radius: 50%; font-size: .8rem; }
.progress-track .current { font-weight: 650; color: var(--color-primary); }
.current .progress-marker { color: white; background: var(--color-primary); border-color: var(--color-primary); }
.complete .progress-marker { color: var(--color-primary); background: #f6edf7; border-color: #f6edf7; }
@media (max-width: 740px) { .progress-track { grid-template-columns: repeat(2,minmax(0,1fr)); } }
</style>
