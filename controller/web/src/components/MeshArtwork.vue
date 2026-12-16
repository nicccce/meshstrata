<script setup lang="ts">
// A projected grid with two rolling ridges, shared by the sign-in panel and setup guide.
function point(i: number, j: number) {
  const x = i * 19 + j * 6 - 230
  const y = 65 + j * 7 + Math.sin(i / 5 + j / 11) * 51 + Math.cos(i / 10 - j / 6) * 39
  return [x, Math.round(y)]
}
const range = (length: number) => Array.from({length}, (_, i) => i)
const rows = range(40), columns = range(42)
const across = rows.map(j => columns.map(i => point(i,j)).join(' '))
const along = columns.map(i => rows.map(j => point(i,j)).join(' '))
const lights = [[16,6],[23,10],[29,14],[12,21],[16,28],[25,26],[9,32],[31,4]].map(([i,j]) => point(i!,j!))
</script>
<template>
  <svg viewBox="0 0 460 355" preserveAspectRatio="none" aria-hidden="true">
    <g fill="none" stroke="currentColor" stroke-width=".85">
      <polyline v-for="line in across" :key="line" :points="line" opacity=".54" />
      <polyline v-for="line in along" :key="line" :points="line" opacity=".25" />
    </g>
    <g v-for="([x,y], i) in lights" :key="i" :transform="'translate('+x+','+y+')'" fill="currentColor">
      <circle r="10" opacity=".18"/><circle r="3.3" />
    </g>
  </svg>
</template>
