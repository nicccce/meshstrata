<script setup lang="ts">
const paths = {
  overview: 'M3 3h7v9H3z M14 3h7v5h-7z M3 16h7v5H3z M14 12h7v9h-7z',
  nodes: 'M3 3h18v7H3z M3 14h18v7H3z M7 6.5h.1 M7 17.5h.1 M14 6.5h3 M14 17.5h3',
  routes: 'M7 6h10a3 3 0 0 1 0 6H7a3 3 0 0 0 0 6h9 M14 15l3 3-3 3 M7 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  subscriptions: 'M5 17a2 2 0 1 0 0 4 2 2 0 0 0 0-4 M4 11a9 9 0 0 1 9 9 M4 4a16 16 0 0 1 16 16',
  'rule-profiles': 'M5 3h10l4 4v14H5z M14 3v5h5 M9 12h6 M9 16h4',
  activity: 'M2 12h5l3-9 4 18 3-9h5',
  settings: 'M3 6h4m4 0h10M3 17h10m4 0h4M7 4h4v4H7zM13 15h4v4h-4z',
  login: 'M10 4H4v16h6 M8 12h13l-4-4m4 4-4 4',
  language: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M2 12h20 M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
  refresh: 'M20 11a8 8 0 1 0-2 7 M20 4v7h-7',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  menu: 'M3 6h18M3 12h18M3 18h18',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21a8 7 0 0 1 16 0',
  lock: 'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  check: 'M4 12l5 5L20 6',
  plus: 'M5 12h14M12 5v14',
  copy: 'M8 8h12v13H8z M4 16V3h12',
  download: 'M12 3v12m0 0-4-4m4 4 4-4 M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7Z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z',
  info: 'M12 22a10 10 0 1 1 0-20 10 10 0 0 1 0 20Z M12 16v-4 M12 8h.01',
  alert: 'M12 9v4 M12 17h.01 M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z',
}
defineProps<{ name: keyof typeof paths; size?: number }>()
</script>
<template>
  <svg :width="size ?? 18" :height="size ?? 18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.75">
    <path :d="paths[name]" />
  </svg>
</template>
