<script setup lang="ts">
import { ref } from 'vue'

type Api = (path: string, method?: string, body?: unknown) => Promise<unknown>
const props = defineProps<{ request: Api }>()

const message = ref('')
const answer = ref('')
const busy = ref(false)

async function send() {
  if (busy.value || !message.value.trim()) return
  busy.value = true
  answer.value = ''
  try {
    const data = await props.request('/chat', 'POST', {
      message: message.value.trim(),
    }) as { answer: string }
    answer.value = data.answer
  } catch (error) {
    answer.value = error instanceof Error ? error.message : '请求失败'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section>
    <h2>询问搬家助手</h2>
    <form @submit.prevent="send">
      <label>消息 <input v-model="message" required maxlength="2000" /></label>
      <button :disabled="busy">{{ busy ? '等待回复…' : '发送' }}</button>
    </form>
    <p aria-live="polite">{{ answer }}</p>
  </section>
</template>
