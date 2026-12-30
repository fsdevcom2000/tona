<script lang="ts">
// Icons come from lucide-static and are inlined at build time.
const files = import.meta.glob<string>(
  '../../node_modules/lucide-static/icons/{radio,star,disc-3,clock,guitar,moon,music,cpu,headphones,globe,mic-vocal,martini,piano,users,plus,search,list-music,folder,history,audio-lines,pause,play,skip-back,skip-forward,volume-2,volume-x,airplay,chevron-down,refresh-cw,trash-2,x,flame,heart,zap,share-2,panel-left,info,circle-dot,download,square,filter}.svg',
  { eager: true, query: '?raw', import: 'default' },
)
const icons = Object.fromEntries(Object.entries(files).map(([path, svg]) => [path.split('/').pop()!.slice(0, -4), svg]))
</script>

<script setup lang="ts">
defineProps<{ name: string; filled?: boolean }>()
</script>

<template>
  <span class="ic" :class="{ filled }" aria-hidden="true" v-html="icons[name]" />
</template>
