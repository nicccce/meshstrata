<script setup lang="ts">
import { useId } from 'vue'
defineProps<{ title: string; hint: string; testId: string }>()
const enabled = defineModel<boolean>({ required: true })
const description = useId()
</script>

<template>
  <div class="traffic-choice" :class="{ active: enabled }">
    <label class="switch-line">
      <span>
        <strong>{{ title }}</strong>
        <span :id="description" class="explanation">{{ hint }}</span>
      </span>
      <input v-model="enabled" type="checkbox" role="switch" :aria-label="title"
        :aria-describedby="description" :data-testid="testId" />
    </label>
    <div v-if="$slots.default" class="follow-up"><slot /></div>
  </div>
</template>

<style scoped>
.traffic-choice { border: 1px solid var(--color-border); border-radius: 12px; background: #fafafd; }
.traffic-choice.active { background: #fcf8fd; border-color: #dfc9e6; }
.traffic-choice label.switch-line { display: flex; justify-content: space-between; align-items: center; gap: 16px; cursor: pointer; margin: 0; padding: 14px 16px; }
.explanation { display: block; margin-top: 3px; color: var(--color-muted); font-size: 13px; line-height: 1.55; }
.switch-line input[type=checkbox] {
  appearance: none; margin: 0; border: 0; padding: 3px; background: #858397; width: 40px; height: 24px;
  border-radius: 99px; flex: 0 0 40px; transition: background-color .16s;
}
.switch-line input::after { display: block; content: ''; width: 18px; height: 18px; border-radius: 50%; background: white; box-shadow: 0 1px 3px #201e2d30; }
.switch-line input[type=checkbox]:checked { background: var(--color-primary); }
.switch-line input:checked::after { transform: translateX(16px); }
.switch-line input[type=checkbox]:focus-visible { outline: 2px solid var(--primary-hover); outline-offset: 3px; }
.switch-line input[type=checkbox]:disabled { opacity: .65; cursor: not-allowed; }
.follow-up { margin: 0 16px; padding: 11px 0; border-top: 1px solid #e6dcea; font-size: 13px; }
@media (forced-colors: active) {
  .switch-line input[type=checkbox] { appearance: auto; }
  .switch-line input::after { display: none; }
}
</style>
