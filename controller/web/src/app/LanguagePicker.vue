<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { uiLocale, setUILocale } from '../preferences'
import Icon from '../components/Icon.vue'
const { t } = useI18n()
</script>
<template>
  <label class="language">
    <Icon name="language" :size="16" />
    <select :aria-label="t('features.auth.live.language')" :value="uiLocale" @change="setUILocale(($event.target as HTMLSelectElement).value === 'en' ? 'en' : 'zh-CN')">
      <option value="zh-CN">简体中文</option><option value="en">English</option>
    </select>
  </label>
</template>
<style scoped>
.language{margin:0;display:inline-flex;align-items:center;gap:4px;color:var(--color-muted)}
.language select{min-height:36px;padding:0;border:none;background:none;font-size:13px;cursor:pointer;color:inherit}
</style>
