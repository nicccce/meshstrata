<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { NButton, NCheckbox, NModal, useMessage } from 'naive-ui'
import { useB10Action, useB10Mutation } from '../routes/live'
import LiveFeedback from '../routes/LiveFeedback.vue'
import type { NodeSummary, TaskAcceptedWire } from '../../data/contracts'
import { mutationIntent, newMutation } from '../../data/mutation'
import { resourcePath } from '../../data/paths'
import { taskAccepted } from '../../data/decoder'
import Icon from '../../components/Icon.vue'

const props = defineProps<{ node: NodeSummary; disabled: boolean }>()
const { t } = useI18n(), router = useRouter(), message = useMessage()
const l = (key: string) => t('features.node-detail.retire.' + key)
const purge = ref(false), approved = ref(false), alpine = ref(false)
const confirm = ref(false), typed = ref(''), revision = ref(0)
const action = useB10Action(), mutation = useB10Mutation<TaskAcceptedWire>(action)
const command = computed(() => (alpine.value ? '' : 'sudo ') + '/etc/meshstrata-node/meshstrata-installer uninstall' + (purge.value ? ' --purge' : ''))
const ready = computed(() => !props.disabled && !action.busy.value && !mutation.unknown.value &&
  revision.value === props.node.revision && typed.value === props.node.name)
async function copy(text: string) {
  try { await navigator.clipboard.writeText(text); message.success(l('copied')) }
  catch { message.warning(l('manual')) }
}
function remove() {
  if (!ready.value) return
  const node = props.node
  void mutation.perform(() => mutationIntent(action.context.api!, {
    path: resourcePath('nodes', node.id, 'remove'), method: 'POST', statuses: [202],
    body: newMutation(node.revision), decode: taskAccepted, signal: action.scope.signal,
  }), () => {
    confirm.value = false
    message.success(l('removed'))
    void router.replace({ name: 'nodes' })
  })
}
</script>
<template>
  <details class="panel retire">
    <summary>{{ l('title') }}</summary>
    <h3>{{ l('local') }}</h3>
    <p class="muted">{{ l('preview') }}</p>
    <NCheckbox v-model:checked="alpine" @update:checked="approved=false">{{ l('alpine') }}</NCheckbox>
    <div class="command"><code>{{ command }}</code><NButton @click="copy(command)"><Icon name="copy" /> {{ l('copy') }}</NButton></div>
    <NCheckbox v-model:checked="purge" @update:checked="approved=false">{{ l('purge') }}</NCheckbox>
    <p v-if="purge" class="callout danger">{{ l('loss') }}</p>
    <div class="confirm-row"><NCheckbox v-model:checked="approved">{{ l('inspected') }}</NCheckbox></div>
    <div v-if="approved" class="command">
      <code>{{ command }} --confirm</code>
      <NButton @click="copy(command + ' --confirm')"><Icon name="copy" /> {{ l('copy') }}</NButton>
    </div>
    <h3>{{ l('controller') }}</h3>
    <p class="muted">{{ l('impact') }}</p>
    <NButton type="error" secondary :disabled="disabled || action.busy.value" @click="typed='';revision=node.revision;confirm=true">{{ l('remove') }}</NButton>
    <NModal v-model:show="confirm" preset="card" :title="l('remove')" style="width:min(450px,92vw)" :mask-closable="false" :closable="!action.busy.value" :close-on-esc="!action.busy.value">
      <p>{{ l('impact') }}</p>
      <label>{{ t('features.node-detail.retire.typeName',{ name:node.name }) }}
        <input v-model="typed" autocomplete="off" :disabled="action.busy.value || mutation.unknown.value" />
      </label>
      <LiveFeedback :error="action.error.value" :unknown="mutation.unknown.value" :busy="action.busy.value || disabled" @replay="mutation.replay" />
      <div class="actions">
        <NButton :disabled="action.busy.value" @click="confirm=false">{{ t('common.cancel') }}</NButton>
        <NButton type="error" :disabled="!ready" :loading="action.busy.value" @click="remove">{{ l('remove') }}</NButton>
      </div>
    </NModal>
  </details>
</template>
<style scoped>
.retire{padding-block:12px}
.retire summary{color:var(--color-error);font-weight:600}
.command{margin:12px 0;display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;background:var(--color-surface-subtle);border:1px solid var(--color-border);padding:12px;border-radius:var(--radius-sm)}
.confirm-row{margin-top:8px}
h3{margin:20px 0 8px}
input{display:block;width:100%;margin-top:8px}
.actions{display:flex;justify-content:flex-end;gap:10px;margin-top:16px}
</style>
