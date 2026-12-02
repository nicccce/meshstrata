<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { uiLocale, setUILocale } from '../preferences'
const { t } = useI18n()
</script>
<template><label class="language">{{ t('features.auth.live.language') }} <select :value="uiLocale" @change="setUILocale(($event.target as HTMLSelectElement).value === 'en' ? 'en' : 'zh-CN')"><option value="zh-CN">简体中文</option><option value="en">English</option></select></label></template>
<style scoped>.language{display:flex;align-items:center;gap:8px;flex-wrap:wrap}select{min-height:44px;max-width:100%}</style>
