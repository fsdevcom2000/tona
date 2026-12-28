<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

const props = defineProps<{ text: string }>()
const GAP = 48
const box = ref<HTMLElement>()
const first = ref<HTMLElement>()
const run = ref(false)
const seconds = ref(0)

// Scrolls only when the text does not fit.
function measure() {
  if (!box.value || !first.value) return
  const width = first.value.offsetWidth - (run.value ? GAP : 0)
  run.value = width > box.value.clientWidth + 1
  seconds.value = Math.max(8, (width + GAP) / 30)
}

let observer: ResizeObserver | undefined
onMounted(() => {
  observer = new ResizeObserver(measure)
  observer.observe(box.value!)
  measure()
  document.fonts?.ready.then(measure)
})
onUnmounted(() => observer?.disconnect())
watch(() => props.text, async () => {
  run.value = false // also restarts the animation
  await nextTick()
  measure()
})
</script>

<template>
  <span ref="box" class="marquee" :title="text">
    <span class="marquee-track" :class="{ run }" :style="{ animationDuration: `${seconds}s` }">
      <span ref="first">{{ text }}</span><span v-if="run" aria-hidden="true">{{ text }}</span>
    </span>
  </span>
</template>
