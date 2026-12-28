<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { t } from '../i18n'
import Icon from './Icon.vue'

defineProps<{ title: string }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
const close = () => dialog.value?.close()

onMounted(() => dialog.value?.showModal())
defineExpose({ close })
</script>

<template>
  <dialog ref="dialog" @close="emit('close')">
    <div class="modal-head">
      <h2>{{ title }}</h2>
      <button type="button" class="modal-close" :aria-label="t('common.close')" :title="t('common.close')" @click="close"><Icon name="x" /></button>
    </div>
    <slot />
  </dialog>
</template>
