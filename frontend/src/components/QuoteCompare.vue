<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import Icon from './Icon.vue'

type Entry = number | ''
type Api = (path: string, method?: string, body?: unknown) => Promise<unknown>
type Quote = {
  id: number; vendor: string; base_yuan: number; box_yuan: number
  floor_yuan: number | null; start_at: string | null; duration_min: number | null
}
type QuoteForm = {
  vendor: string; base_yuan: Entry; box_yuan: Entry
  floor_yuan: Entry; start_at: string; duration_min: Entry
}
type Result = {
  id: number; vendor: string; known_yuan: number; total_yuan: number | null
  budget_left_yuan: number | null; end_at: string | null; missing_fields: string[]
  budget_status: 'within' | 'over' | 'unknown'
  time_status: 'on_time' | 'late' | 'unknown'
}

const props = defineProps<{ moveId: number; request: Api; savedBoxes:number | null }>()
const emit = defineEmits<{
  saved: []
}>()
const path = `/moves/${props.moveId}/quotes`
const quotes = ref<Quote[]>([])
const results = ref<Result[] | null>(null)
const editing = ref<number | null>(null)
const busy = ref(false)
const error = ref('')
const boxes = ref<Entry>(6)
const budget = ref<Entry>(700)
const deadline = ref('')
watch(() => props.savedBoxes, n => {
  if (n !== null) {
    boxes.value = n || ''
    results.value = null
  }
}, {immediate:true})

function emptyForm(): QuoteForm {
  return { vendor: '', base_yuan: '', box_yuan: '', floor_yuan: '', start_at: '', duration_min: '' }
}
const form = ref<QuoteForm>(emptyForm())
const budgetText = { within: '预算内', over: '超预算', unknown: '预算待确认' }
const timeText = { on_time: '能按时完成', late: '超过截止时间', unknown: '时间待确认' }
const fieldText: Record<string, string> = {
  floor_yuan: '楼层费', start_at: '开始时间', duration_min: '搬运时长',
}

const chinaTime = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
function toInputTime(value: string | null) {
  return value ? chinaTime.format(new Date(value)).replace(' ', 'T') : ''
}
function toApiTime(value: string) {
  return value ? value.slice(0, 16) + ':00+08:00' : null
}
function money(value: number | null) {
  return value === null ? '待确认' : `${value} 元`
}

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '请求失败'
  } finally {
    busy.value = false
  }
}

async function loadQuotes() {
  quotes.value = await props.request(path) as Quote[]
}

function resetForm() {
  editing.value = null
  form.value = emptyForm()
}

function edit(q: Quote) {
  editing.value = q.id
  form.value = {
    vendor: q.vendor, base_yuan: q.base_yuan, box_yuan: q.box_yuan,
    floor_yuan: q.floor_yuan ?? '', start_at: toInputTime(q.start_at),
    duration_min: q.duration_min ?? '',
  }
}

async function saveQuote() {
  const f = form.value
  const body = {
    ...f,
    floor_yuan: f.floor_yuan === '' ? null : f.floor_yuan,
    start_at: toApiTime(f.start_at),
    duration_min: f.duration_min === '' ? null : f.duration_min,
  }
  results.value = null
  if (editing.value === null) {
    await props.request(path, 'POST', body)
  } else {
    await props.request(`${path}/${editing.value}`, 'PUT', body)
  }
  emit('saved')
  resetForm()
  await loadQuotes()
}

async function compareQuotes() {
  results.value = null
  results.value = await props.request(path + '/compare', 'POST', {
    boxes: boxes.value, budget_yuan: budget.value, deadline: toApiTime(deadline.value),
  }) as Result[]
}

onMounted(() => void run(loadQuotes))
</script>

<template>
<section class="card" id="quotes">
    <h2><Icon name="truck"/>商家报价 <small>{{quotes.length}} 家</small></h2>
    <p class="muted">填写商家给出的价格和时间，待定项可以稍后补齐。</p>
    <fieldset :disabled="busy">
      <form class="quote-grid" data-testid="quote-form" @submit.prevent="run(saveQuote)">
        <label class="full">商家名称<input v-model.trim="form.vendor" required maxlength="80" placeholder="例如：安心搬家"/></label>
        <label>基础费（元）<input v-model.number="form.base_yuan" type="number" min="0" max="1000000" step="1" required placeholder="380"/></label>
        <label>每箱（元）<input v-model.number="form.box_yuan" type="number" min="0" max="1000000" step="1" required placeholder="30"/></label>
        <label>楼层费（元）<input v-model.number="form.floor_yuan" type="number" min="0" max="1000000" step="1" placeholder="待定"/></label>
        <label class="double">最早开始（北京时间）<input v-model="form.start_at" type="datetime-local" step="60"/></label>
        <label>时长（分钟）<input v-model.number="form.duration_min" type="number" min="1" max="10080" placeholder="60"/></label>
        <div class="line full">
          <button class="secondary"><Icon :name="editing===null?'plus':'check'"/>{{editing===null?'添加商家':'保存报价'}}</button>
          <button v-if="editing!==null" type="button" class="plain" @click="resetForm">取消编辑</button>
        </div>
      </form>
    </fieldset>
    <div v-for="q in quotes" :key="q.id" data-testid="quote-row" class="vendor">
      <div><strong>{{q.vendor}}</strong>
        <p>基础费 {{money(q.base_yuan)}} · 每箱 {{money(q.box_yuan)}} · 楼层费 {{money(q.floor_yuan)}}</p>
        <p>{{toInputTime(q.start_at).replace('T',' ') || '开始时间待定'}} · {{q.duration_min ? q.duration_min+' 分钟' : '时长待定'}}</p>
      </div>
      <button type="button" :disabled="busy" class="plain" @click="edit(q)">编辑</button>
    </div>
    <div class="divider"></div>
    <h3>试算比价</h3>
    <p class="muted">只用于比较费用，不会更改已保存的搬家条件。</p>
    <form data-testid="compare-form" class="compare-grid" @submit.prevent="run(compareQuotes)" @input="results=null">
      <label>箱数<input v-model.number="boxes" :disabled="busy" type="number" min="1" max="100" required/></label>
      <label>预算（元）<input v-model.number="budget" :disabled="busy" type="number" min="0" max="1000000" required/></label>
      <label>最迟完成（北京时间）<input v-model="deadline" :disabled="busy" type="datetime-local" step="60" required/></label>
      <button class="primary" :disabled="busy || !quotes.length">比较报价</button>
    </form>
    <p v-if="error" role="alert">{{error}}</p>
    <div v-for="r in results" :key="r.id" data-testid="compare-row" class="compare-result">
      <strong>{{r.vendor}} · {{money(r.total_yuan)}}</strong>
      <p>{{budgetText[r.budget_status]}}，{{timeText[r.time_status]}}。预计完成 {{toInputTime(r.end_at).replace('T',' ')||'待确认'}}。</p>
      <p>已知费用 {{money(r.known_yuan)}} · 预算余额 {{money(r.budget_left_yuan)}}</p>
      <p v-if="r.missing_fields.length">待补充 {{r.missing_fields.map(k=>fieldText[k]??k).join('、')}}</p>
    </div>
  </section>
</template>
