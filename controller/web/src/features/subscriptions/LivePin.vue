<script setup lang="ts">
import type { PinWire } from '../../data/contracts'
defineProps<{ pin: PinWire }>()
</script>
<template><code>{{ pin.id }} / {{ pin.revision }} / {{ pin.digest }}</code></template>
