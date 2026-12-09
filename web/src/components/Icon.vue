<script setup lang="ts">
defineProps<{
  name:
    | 'book' | 'search' | 'download' | 'refresh' | 'eye' | 'file' | 'arrow' | 'sliders'
    | 'check' | 'close' | 'plus' | 'minus' | 'headphones' | 'play' | 'pause' | 'previous'
    | 'next' | 'rewind' | 'forward' | 'volume' | 'volume-off' | 'repeat'
    | 'sync' | 'alert' | 'info' | 'help' | 'upload' | 'layers' | 'edit' | 'flag' | 'tasks'
}>()
const paths = {
  headphones: 'M3 14v-3a9 9 0 0 1 18 0v3M3 12h4v9H3v-9Zm14 0h4v9h-4v-9Z',
  play: 'm8 4 12 8-12 8V4Z',
  pause: 'M7 4h3v16H7V4Zm7 0h3v16h-3V4Z',
  previous: 'M5 4v16M19 4 7 12l12 8V4Z',
  next: 'M19 4v16M5 4l12 8-12 8V4Z',
  rewind: 'M4 8V3M4 8h5M4 8a9 9 0 1 1-1 8',
  forward: 'M20 8V3M20 8h-5M20 8a9 9 0 1 0 1 8',
  volume: 'M3 9h4l5-5v16l-5-5H3V9Zm13-2a7 7 0 0 1 0 10M16 10a3 3 0 0 1 0 4',
  'volume-off': 'M3 9h4l5-5v16l-5-5H3V9Zm13 0 6 6M22 9l-6 6',
  repeat: 'M20 7H6a3 3 0 0 0-3 3v2M20 7l-3-3M20 7l-3 3M4 17h14a3 3 0 0 0 3-3v-2M4 17l3 3M4 17l3-3',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  book: 'M4 4h6a3 3 0 0 1 3 3v14a4 4 0 0 0-4-2H4V4Zm16 0h-4a3 3 0 0 0-3 3v14a4 4 0 0 1 4-2h3V4Z',
  search: 'm21 21-5-5M10.5 18a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15Z',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  refresh: 'M20 7v5h-5M4 17v-5h5M6 6a8 8 0 0 1 13 2M5 16a8 8 0 0 0 13 2',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z',
  file: 'M14 2H5v20h14V7l-5-5Zm0 0v6h5M8 12h8M8 16h8',
  arrow: 'M5 12h14m-5-5 5 5-5 5',
  sliders: 'M4 6h16M4 12h16M4 18h16M8 3v6M16 9v6M10 15v6',
  check: 'm5 12 4 4L19 6',
  close: 'm6 6 12 12M18 6 6 18',
  sync: 'M21 12a9 9 0 0 0-15.5-6.3L3 8m0-5v5h5M3 12a9 9 0 0 0 15.5 6.3L21 16m0 5v-5h-5',
  alert: 'M12 3 2.5 19.5h19L12 3Zm0 6v5m0 3.5h.01',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-9v4m0-7.5h.01',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9.5 9.5a2.5 2.5 0 0 1 4.9.7c0 1.6-2.4 2.1-2.4 3.5m0 3h.01',
  upload: 'M12 15V3m-5 5 5-5 5 5M4 16v5h16v-5',
  layers: 'M12 3 2 8l10 5 10-5-10-5ZM2 13l10 5 10-5M2 18l10 5 10-5',
  edit: 'M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4 11.5-11.5Z',
  flag: 'M5 3v18M5 4h11l-2 4.5 2 4.5H5',
  tasks: 'M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2M9 5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2M9 5a2 2 0 0 0 2 2h2a2 2 0 0 0 2-2M9 12h6M9 16h4',
}
</script>
<template><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="paths[name]" /></svg></template>
