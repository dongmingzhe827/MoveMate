<script setup lang="ts">
const paths = {
  cube: 'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5v4',
  list: 'M9 5h11M9 12h11M9 19h11M3 5l1 1 2-2M3 12l1 1 2-2M3 19l1 1 2-2',
  cost: 'M6 2h12a2 2 0 012 2v16a2 2 0 01-2 2H6a2 2 0 01-2-2V4a2 2 0 012-2zM8 7h8M8 12h.2M12 12h.2M16 12h.2M8 17h.2M12 17h.2M16 17h.2',
  receipt: 'M5 3l3 1.5L12 3l4 1.5L19 3v18l-3-1.5L12 21l-4-1.5L5 21zM9 9h6M9 14h4',
  plus: 'M5 12h14M12 5v14',minus:'M5 12h14',close:'M6 6l12 12M6 18L18 6',
  arrow:'M4 12h16M14 6l6 6-6 6',
  user:'M4 21v-2a6 6 0 016-6h4a6 6 0 016 6v2M12 3a4 4 0 110 8 4 4 0 010-8z',
  truck:'M3 5h12v12H8M4 17H2V5h1M15 9h4l3 4v4h-1M15 17h2M8 17a2 2 0 11-4 0 2 2 0 014 0M21 17a2 2 0 11-4 0 2 2 0 014 0',
  check:'M4 12l5 5 11-11', info:'M12 22a10 10 0 100-20 10 10 0 000 20zM12 11v5M12 7v.5',
  spark:'M10 4l2.5 6.5L19 13l-6.5 2.5L10 22l-2.5-6.5L1 13l6.5-2.5zM19 2v6M16 5h6',
  refresh:'M20 11a8 8 0 00-14-5L3 9M3 3v6h6M4 13a8 8 0 0014 5l3-3M21 21v-6h-6',
  map:'M2 6l7-3 6 3 7-3v15l-7 3-6-3-7 3zM9 3v15M15 6v15',
  trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
}
defineProps<{name:keyof typeof paths}>()
</script>
<template>
  <svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="paths[name]" /></svg>
</template>
