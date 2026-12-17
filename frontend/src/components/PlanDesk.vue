<script setup lang="ts">
import Icon from './Icon.vue'
import { computed, onMounted, ref, watch } from 'vue'

type ApiRequest = (path: string, method?: string, body?: unknown) => Promise<unknown>
type Conditions = { budget_yuan: number | null; deadline: string | null }
type Draft = {
  id: number
  data_version: number
  is_current: boolean
  confirmation_id: number | null
  snapshot: {
    boxes: number
    quote: { vendor: string; total_yuan: number; end_at: string }
  }
}
type Todo = { id: number; title: string; confirmation_id: number; done: boolean }

const props = defineProps<{
  moveId: number; request: ApiRequest; refresh: number; draftReply: string
  generating: boolean
}>()
const emit = defineEmits<{
  askDraft: [message: string]
}>()
const path = `/moves/${props.moveId}`
const budget = ref<number | ''>('')
const deadline = ref('')
const drafts = ref<Draft[]>([])
const todos = ref<Todo[]>([])
const busy = ref(false)
const ready = ref(false)
const notice = ref('')
const error = ref('')
const supplement = ref('')
let loadNumber = 0

const hasCurrentDraft = computed(() =>
  drafts.value.some(draft => draft.is_current),
)

const generateRequest =
  '请读取当前任务已保存的搬家条件、物品清单和商家报价。' +
  '比较报价，把满足预算且能按时搬完的推荐方案保存为草稿。' +
  '如果缺资料，请告诉我具体要补哪一项。'

const chinaTime = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

function errorText(err: unknown) {
  return err instanceof Error ? err.message : '请求失败，请重试。'
}

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  notice.value = ''
  error.value = ''
  try {
    await action()
  } catch (err) {
    error.value = errorText(err)
  } finally {
    busy.value = false
  }
}

async function loadPlans() {
  const currentLoad = ++loadNumber
  const [draftList, todoList] = await Promise.all([
    props.request(`${path}/drafts`),
    props.request(`${path}/todos`),
  ])

  // 连续刷新时，只显示最近一次请求的结果。
  if (currentLoad !== loadNumber) return

  drafts.value = draftList as Draft[]
  todos.value = todoList as Todo[]
  ready.value = true
}

async function loadPage() {
  const data = await props.request(`${path}/conditions`) as Conditions
  budget.value = data.budget_yuan ?? ''
  deadline.value = data.deadline
    ? chinaTime.format(new Date(data.deadline)).replace(' ', 'T')
    : ''

  await loadPlans()
}

async function saveConditions() {
  await props.request(`${path}/conditions`, 'PUT', {
    budget_yuan: budget.value,
    deadline: deadline.value.slice(0, 16) + ':00+08:00',
  })
  await loadPlans()
  notice.value = '搬家条件已保存。'
}

async function confirmDraft(id: number) {
  try {
    await props.request(`${path}/drafts/${id}/confirm`, 'POST')
    notice.value = '方案已确认，可以查看这份方案的待办。'
  } finally {
    // 另一个页面可能刚修改过资料。确认被拒绝时也重新读取状态。
    await loadPlans()
  }
}

async function recommendDraft() {
  await props.request(`${path}/drafts/recommend`, 'POST')
  await loadPlans()
  notice.value = '已根据保存的资料生成最低价可行草稿，请核对后确认。'
}

async function toggleTodo(todo: Todo) {
  const previous = todo.done
  todo.done = !previous
  try {
    const updated = await props.request(`${path}/todos/${todo.id}`, 'PUT', { done: todo.done }) as Todo
    todo.done = updated.done
  } catch (err) {
    todo.done = previous
    throw err
  }
}

function generateDraft() {
  supplement.value = ''
  emit('askDraft', generateRequest)
}

function sendSupplement() {
  const text = supplement.value.trim()
  if (!text) return
  supplement.value = ''
  emit('askDraft', text)
}

function todosFor(confirmationId: number) {
  return todos.value.filter(todo => todo.confirmation_id === confirmationId)
}

onMounted(() => void run(loadPage))

watch(() => props.refresh, () => {
  notice.value = ''
  error.value = ''
  void loadPlans().catch(err => {
    error.value = errorText(err)
  })
})
</script>

<template>
  <section class="card" id="plan">
    <h2><Icon name="list"/>搬家条件</h2>

    <form class="stack" data-testid="conditions-form" @submit.prevent="run(saveConditions)">
      <label>
        预算（元）
        <input
          v-model.number="budget"
          type="number"
          min="0"
          max="1000000"
          required
        />
      </label>
      <label>
        最迟完成（北京时间）
        <input v-model="deadline" type="datetime-local" step="60" required />
      </label>
      <button class="secondary" :disabled="busy || generating">保存条件</button>
    </form>

    <div class="divider"></div><div class="line spread"><h3>方案与待办</h3>
      <button class="plain" :disabled="busy || generating" @click="run(loadPlans)"><Icon name="refresh"/>刷新</button>
    </div>

    <p class="muted" v-if="ready && !drafts.length">
      请先保存物品清单、预算和截止时间，并补齐商家的楼层费、开始时间和时长。
    </p>
    <p v-else-if="ready && !hasCurrentDraft">
      搬家资料已调整。请按最新资料生成草稿。
    </p>

    <button
      v-if="ready && !hasCurrentDraft"
      type="button"
      :disabled="busy || generating"
      data-testid="recommend" class="primary wide" @click="run(recommendDraft)"
    >
      生成最低价可行草稿
    </button>

    <button
      v-if="ready && !hasCurrentDraft"
      type="button"
      :disabled="busy || generating"
      class="plain wide" @click="generateDraft"
    >
      {{ generating ? '正在生成…' : '用 Hermes 生成方案草稿' }}
    </button>



    <p v-if="draftReply" role="status">助手回复：{{ draftReply }}</p>

    <form
      v-if="draftReply && ready && !hasCurrentDraft"
      @submit.prevent="sendSupplement"
    >
      <label>
        补充信息
        <input v-model.trim="supplement" maxlength="2000" placeholder="例如：一共 6 箱" required />
      </label>
      <button :disabled="busy || generating">发送给助手</button>
    </form>

    <article class="draft" data-testid="draft-row" v-for="draft in drafts" :key="draft.id">
      <h4>方案 #{{ draft.id }} · 商家 {{ draft.snapshot.quote.vendor }}</h4>
      <p>
        {{ draft.snapshot.boxes }} 箱 · {{ draft.snapshot.quote.total_yuan }} 元 ·
        预计 {{ chinaTime.format(new Date(draft.snapshot.quote.end_at)) }} 搬完
      </p>

      <template v-if="draft.confirmation_id !== null">
        <strong>已确认</strong>
        <span v-if="!draft.is_current"> · 按之前的资料生成</span>

        <details>
          <summary>查看待办</summary>
          <ul>
            <li data-testid="todo-row" v-for="todo in todosFor(draft.confirmation_id)" :key="todo.id">
              <label>
                <input type="checkbox" :checked="todo.done" :disabled="busy" @change="run(() => toggleTodo(todo))" />
                {{ todo.title }}
              </label>
            </li>
          </ul>
        </details>
      </template>

      <template v-else-if="draft.is_current">
        <button
          type="button"
          :disabled="busy || generating"
          data-testid="confirm" class="primary" @click="run(() => confirmDraft(draft.id))"
        >
          确认此方案
        </button>
      </template>

      <p v-else>资料已更新，这份旧草稿已过期。</p>
    </article>

    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>
