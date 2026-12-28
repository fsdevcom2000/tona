<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, type Person } from '../api'
import { t } from '../i18n'
import Modal from './Modal.vue'

const emit = defineEmits<{ close: [] }>()
const modal = ref<InstanceType<typeof Modal>>()
const people = ref<Person[]>([])
const everyone = ref(false)
const chosen = ref<number[]>([])
const ready = ref(false)
const busy = ref(false)
const error = ref('')

onMounted(async () => {
  try {
    const [list, share] = await Promise.all([api.people(), api.shares()])
    people.value = list
    everyone.value = share.everyone
    chosen.value = share.users
    ready.value = true // never save over settings that were not loaded
  } catch (e) { error.value = (e as Error).message }
})

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await api.saveShares({ everyone: everyone.value, users: chosen.value })
    modal.value?.close()
  } catch (e) { error.value = (e as Error).message }
  finally { busy.value = false }
}
</script>

<template>
  <Modal ref="modal" :title="t('share.button')" @close="emit('close')">
    <p class="note">{{ t('share.hint') }}</p>
    <form @submit.prevent="submit">
      <label class="check"><input v-model="everyone" type="checkbox">{{ t('share.everyone') }}</label>
      <fieldset class="people" :disabled="everyone">
        <label v-for="p in people" :key="p.id" class="check"><input v-model="chosen" type="checkbox" :value="p.id">{{ p.username }}</label>
        <p v-if="ready && !people.length" class="note">{{ t('share.nobody') }}</p>
      </fieldset>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="button" class="button" @click="modal?.close()">{{ t('common.cancel') }}</button>
        <button class="button primary" :disabled="!ready || busy">{{ t('share.save') }}</button>
      </div>
    </form>
  </Modal>
</template>
