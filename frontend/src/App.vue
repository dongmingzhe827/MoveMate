<script setup lang="ts">
import MoveDataLab from './components/MoveDataLab.vue'
import { ref } from 'vue'

type Quote = {
  boxes: number
  base_fee: number
  floor_fee: number
  box_fee: number
  total: number
}

const boxes = ref(6)
const quote = ref<Quote | null>(null)
const error = ref('')
const loading = ref(false)

async function getQuote() {
  quote.value = null
  error.value = ''
  loading.value = true

  try {
    const url = `/api/quote?boxes=${boxes.value}`
    const response = await fetch(url)

    if (!response.ok) {
      throw new Error(`报价失败，接口状态码 ${response.status}`)
    }

    quote.value = await response.json()
  } catch (err) {
    error.value = err instanceof TypeError
      ? '连接不到报价接口，请检查后端终端是否仍在运行。'
      : err instanceof Error ? err.message : '报价失败，请重试。'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main>
    <h1>MoveMate 搬家规划与入住助手</h1>
    <h2>快速估价</h2>

    <form @submit.prevent="getQuote">
      <label>
        纸箱数量
        <input
          v-model.number="boxes"
          type="number"
          min="1"
          max="100"
          step="1"
          required
          :disabled="loading"
          @input="quote = null; error = ''"
        />
      </label>
      <button :disabled="loading">
        {{ loading ? '计算中…' : '计算报价' }}
      </button>
    </form>

    <p v-if="error" role="alert">{{ error }}</p>

    <section v-if="quote" aria-live="polite">
      <h2>{{ quote.boxes }} 个纸箱的费用明细</h2>
      <p>基础搬运费：{{ quote.base_fee }} 元</p>
      <p>楼层费：{{ quote.floor_fee }} 元</p>
      <p>纸箱搬运费：{{ quote.box_fee }} 元</p>
      <strong>合计：{{ quote.total }} 元</strong>
    </section>
    <MoveDataLab />
  </main>
</template>
