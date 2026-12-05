<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { useAppContext } from '../../app/context'
const context = useAppContext()
const Demo = defineAsyncComponent(() => import('./DemoSettingsPage.vue'))
const Live = defineAsyncComponent(() => import('./LiveLocationSettings.vue'))
</script><template><Demo v-if="context.mode === 'demo'" /><Live v-else /></template>
