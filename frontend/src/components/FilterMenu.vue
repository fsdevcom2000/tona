<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import type { Shared, Source } from '../api'
import { cleanGroup } from '../format'
import { t } from '../i18n'
import { sourceIcon } from '../sourceIcon'
import Icon from './Icon.vue'

defineProps<{ sources: Source[]; shared: Shared[]; groups: string[]; view: string; group: string }>()
const emit = defineEmits<{ show: [view: string]; group: [group: string] }>()
const open = ref(false)
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()

function pick(view: string) {
  open.value = false
  emit('show', view)
}
function pickGroup(group: string) {
  open.value = false
  emit('group', group)
}

const outside = (e: Event) => { if (!root.value?.contains(e.target as Node)) open.value = false }
const escape = (e: KeyboardEvent) => {
  if (e.key !== 'Escape' || !open.value) return
  open.value = false
  trigger.value?.focus()
}
onMounted(() => {
  document.addEventListener('pointerdown', outside)
  document.addEventListener('keydown', escape)
})
onUnmounted(() => {
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('keydown', escape)
})
</script>

<template>
  <div ref="root" class="filter">
    <button ref="trigger" class="chip filter-button" :class="{ on: open || group }" :aria-expanded="open" :aria-label="t('filter.title')" :title="t('filter.title')" @click="open = !open">
      <Icon name="filter" /><span>{{ t('filter.title') }}</span>
    </button>
    <div v-if="open" class="popover">
      <template v-if="groups.length">
        <p class="section">{{ t('list.group') }}</p>
        <div class="options">
          <button :aria-pressed="!group" @click="pickGroup('')">{{ t('list.allGroups') }}</button>
          <button v-for="g in groups" :key="g" :aria-pressed="group === g" :title="g" @click="pickGroup(g)">{{ cleanGroup(g) }}</button>
        </div>
      </template>
      <template v-if="shared.length">
        <p class="section">{{ t('share.section') }}</p>
        <div class="options">
          <button v-for="o in shared" :key="o.id" :aria-pressed="view === `shared:${o.id}`" @click="pick(`shared:${o.id}`)"><Icon name="share-2" />{{ o.username }}</button>
        </div>
      </template>
      <p class="section">{{ t('nav.sources') }}</p>
      <div class="options">
        <button v-for="s in sources" :key="s.id" :aria-pressed="view === s.id" @click="pick(s.id)"><Icon :name="sourceIcon(s)" />{{ s.name }}</button>
      </div>
    </div>
  </div>
</template>
