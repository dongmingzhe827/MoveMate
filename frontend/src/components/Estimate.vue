<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import Icon from './Icon.vue'
import truck from '../assets/move-truck.svg'
defineEmits<{plan:[]}>()
type Quote = { boxes:number; base_fee:number; floor_fee:number; box_fee:number; total:number }
const boxes = ref<number | ''>(6)
const quote = ref<Quote | null>(null)
const error = ref('')
const loading = ref(false)
let seq = 0
async function calculate() {
  const request = ++seq
  loading.value = true
  error.value = ''
  try {
    const response = await fetch('/api/quote?boxes=' + boxes.value)
    if (!response.ok) throw new Error('无法获取报价，请检查后端服务。')
    const data: Quote = await response.json()
    if (request === seq) quote.value = data
  } catch {
    if (request === seq) {
      quote.value = null
      error.value = '暂时连接不到报价服务。请确认后端已启动，再点计算费用。'
    }
  } finally {
    if (request === seq) loading.value = false
  }
}
watch(boxes, () => { seq++; loading.value = false; error.value = '' }, {flush:'sync'})
onMounted(calculate)
</script>

<template>
  <section class="hero">
    <div>
      <h1>搬家要花<span>多少钱？</span></h1>
      <p>选好纸箱数量，先算一笔搬家预算。</p>
    </div>
    <img :src="truck" alt="" />
  </section>
  <div class="calculator">
    <form class="card estimator" data-testid="quick-form" @submit.prevent="calculate">
      <h2><Icon name="cube"/>纸箱数量</h2>
      <div class="stepper">
        <button type="button" aria-label="减少一箱" :disabled="Number(boxes) <= 1" @click="boxes=Number(boxes)-1"><Icon name="minus"/></button>
        <label><input aria-label="纸箱数量" v-model.number="boxes" inputmode="numeric" type="number" required min="1" max="100" step="1" />箱</label>
        <button type="button" aria-label="增加一箱" :disabled="Number(boxes) >= 100" @click="boxes=Number(boxes)+1"><Icon name="plus"/></button>
      </div>
      <div class="presets">
        <button v-for="n in [3,6,10,20]" :key="n" type="button" :aria-pressed="n===boxes" @click="boxes=n">{{ n }} 箱</button>
      </div>
      <p class="muted">支持 1 至 100 箱，按每箱 30 元试算。</p>
      <button class="primary wide" :disabled="loading"><Icon name="cost"/>{{ loading ? '计算中…' : '计算费用' }}</button>
    </form>
    <section class="card receipt" aria-live="polite" data-testid="quick-result">
      <h2><Icon name="receipt"/>费用明细 <small v-if="quote">{{quote.boxes}} 箱</small></h2>
      <p v-if="error" role="alert">{{error}}</p>
      <template v-if="quote">
        <dl>
          <div><dt>基础搬运费</dt><dd>¥ {{quote.base_fee}}</dd></div>
          <div><dt>楼层费</dt><dd>¥ {{quote.floor_fee}}</dd></div>
          <div><dt>纸箱搬运费 <small>30 元 × {{quote.boxes}} 箱</small></dt><dd>¥ {{quote.box_fee}}</dd></div>
        </dl>
        <div class="total"><strong>预计合计</strong><span>¥ <b>{{quote.total}}</b></span></div>
        <p class="hint"><Icon name="info"/>{{ quote.boxes === boxes ? '此为示例费率，实际价格以商家报价为准。' : '数量已变更，请重新计算费用。' }}</p>
      </template>
    </section>
  </div>
  <section class="next card">
    <span class="badge-icon"><Icon name="list"/></span>
    <div><h3>准备开始搬家？</h3><p class="muted">记录物品、比较商家报价，确认方案后逐项勾选待办。</p></div>
    <button class="secondary" @click="$emit('plan')">规划我的搬家<Icon name="arrow"/></button>
  </section>
</template>
