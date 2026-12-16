<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { appContext } from './context'
import { livePageAvailable } from './access'
import { pageLocation } from './router'
import Icon from '../components/Icon.vue'
import Brand from '../components/Brand.vue'
defineEmits<{ navigate: [] }>()
const { t } = useI18n(), route = useRoute()
const sections = [
  { title: 'network', links: ['overview', 'nodes', 'routes'] },
  { title: 'clientConfig', links: ['subscriptions', 'rule-profiles'] },
  { title: 'system', links: ['activity', 'settings', 'login'] },
] as const
const groups = computed(() => sections.map(group => ({
  title: group.title, links: group.links.filter(name => appContext.value.mode === 'demo' ||
    livePageAvailable(appContext.value, name)),
})).filter(group => group.links.length))
</script>
<template>
  <div class="nav-content">
    <RouterLink class="brand" :to="pageLocation('overview')" @click="$emit('navigate')"><Brand /></RouterLink>
    <nav :aria-label="t('app.navigation')">
      <template v-for="group in groups" :key="group.title">
        <p class="nav-group">{{ t('nav.' + group.title) }}</p>
        <RouterLink v-for="item in group.links" :key="item" :to="pageLocation(item)"
          :class="['nav-item', { active: route.meta.parent === item }]"
          :aria-current="route.meta.parent === item ? 'page' : undefined" @click="$emit('navigate')">
          <Icon :name="item" />{{ t('nav.' + item) }}
        </RouterLink>
      </template>
    </nav>
  </div>
</template>
