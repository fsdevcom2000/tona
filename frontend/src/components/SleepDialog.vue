<script setup lang="ts">
import { ref } from 'vue'
import { t } from '../i18n'
import { cancelSleep, sleep, SLEEP_MINUTES, sleepClock, startSleep } from '../sleep'
import Modal from './Modal.vue'

const emit = defineEmits<{ close: [] }>()
const modal = ref<InstanceType<typeof Modal>>()

function choose(minutes: number) {
  startSleep(minutes)
  modal.value?.close()
}
</script>

<template>
  <Modal ref="modal" :title="t('sleep.title')" @close="emit('close')">
    <p v-if="sleep.left" class="sleep-left" role="timer">{{ t('sleep.left', { time: sleepClock() }) }}</p>
    <p v-else class="note">{{ t('sleep.hint') }}</p>
    <div class="sleep-options">
      <button v-for="m in SLEEP_MINUTES" :key="m" type="button" class="button" @click="choose(m)">{{ t('rec.minutes', { count: m }) }}</button>
    </div>
    <button v-if="sleep.left" type="button" class="button wide" @click="cancelSleep">{{ t('sleep.off') }}</button>
  </Modal>
</template>
