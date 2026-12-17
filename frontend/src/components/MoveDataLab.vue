<script setup lang="ts">
import { ref, onMounted, watch  } from 'vue'
import QuoteCompare from './QuoteCompare.vue'
import PlanDesk from './PlanDesk.vue'
import RunTrace from './RunTrace.vue'
import { countBoxes, defaultItem } from '../inventory'

const planRefresh = ref(0)
const savedBoxes = ref<number | null>(null)
type Move = { id: number; title: string }
type Item = {
  id: number
  name: string
  quantity: number
  unit: '箱' | '件'
}

const base = '/api'
const token = ref(sessionStorage.getItem('movemate.demoToken') ?? '')
const username = ref('alice'), password = ref('')
const moves = ref<Move[]>([]), items = ref<Item[]>([])
const moveId = ref(Number(sessionStorage.getItem('movemate.demoMove') ?? 0))
const title = ref('毕业搬家')
const newItem = ref(defaultItem())
const question = ref('')
const answer = ref('')
const draftReply = ref('')
const generating = ref(false)
const busy = ref(false), error = ref('')

function clearSession() {
  token.value = ''; moveId.value = 0; moves.value = []; items.value = []; answer.value = ''
  question.value = ''
  newItem.value = defaultItem()
  savedBoxes.value = null
  title.value = '毕业搬家'
  sessionStorage.removeItem('movemate.demoToken')
  sessionStorage.removeItem('movemate.demoMove')
}

async function call(path: string, method = 'GET', body?: unknown) {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const sentToken = token.value
  if (sentToken) headers.Authorization = 'Bearer ' + sentToken
  const res = await fetch(base + path, { method, headers, body: JSON.stringify(body) })
  if (!res.ok) {
    if (res.status === 401 && sentToken === token.value) clearSession()
    const detail = (await res.json().catch(() => ({}))).detail
    throw new Error(typeof detail === 'string' ? detail : '请求失败，HTTP ' + res.status)
  }
  return res.status === 204 ? null : res.json()
}

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''
  try { await action() }
  catch (err) { error.value = err instanceof Error ? err.message : '请求失败' }
  finally { busy.value = false }
}

async function loadItems() {
  items.value = []
  savedBoxes.value = null

  const id = moveId.value
  sessionStorage.setItem('movemate.demoMove', String(id))
  if (!id) return

  const rows: Item[] = await call(`/moves/${id}/items`)
  if (moveId.value !== id) return

  items.value = rows
  savedBoxes.value = countBoxes(rows)
}

async function loadMoves() {
  moves.value = await call('/moves')
  if (!moves.value.some(m => m.id === moveId.value)) moveId.value = moves.value[0]?.id ?? 0
  await loadItems()
}

async function login() {
  const data = await call('/login', 'POST', { username: username.value, password: password.value })
  token.value = data.access_token; password.value = ''
  sessionStorage.setItem('movemate.demoToken', token.value)
  await loadMoves()
}

async function createMove() {
  const move = await call('/moves', 'POST', { title: title.value })
  moveId.value = move.id
  await loadMoves()
}

async function saveItem() {
  await call(`/moves/${moveId.value}/items`, 'POST', newItem.value)
  planRefresh.value += 1
  await loadItems()
}

async function changeItem(item: Item, remove = false) {
  const path = `/moves/${moveId.value}/items/${item.id}`

  if (remove) {
    await call(path, 'DELETE')
  } else {
    await call(path, 'PUT', {
      name: item.name,
      quantity: item.quantity,
      unit: item.unit,
    })
  }

  planRefresh.value += 1
  await loadItems()
}

const trace = ref<InstanceType<typeof RunTrace> | null>(null)

watch([moveId, token], () => {
  question.value = ''
  answer.value = ''
  draftReply.value = ''
  generating.value = false
}, { flush: 'sync' })

function ask(text = question.value, fromDraft = false) {
  trace.value?.start(text, fromDraft)
}

function setWorking(id: number, value: boolean) {
  if (id === moveId.value) generating.value = value
}

async function settle(id: number, text: string, fromDraft: boolean) {
  if (id !== moveId.value || !token.value) return

  if (fromDraft) draftReply.value = text
  else answer.value = text

  try {
    await loadItems()
    if (id === moveId.value) planRefresh.value += 1
  } catch (e) {
    error.value = e instanceof Error ? e.message : '刷新任务失败'
  }
}

onMounted(() => { if (token.value) void run(loadMoves) })
</script>

<template>
  <section>
    <h2>我的搬家</h2>
    <fieldset :disabled="busy">
      <form v-if="!token" @submit.prevent="run(login)">
        <label>账号 <input v-model.trim="username" autocomplete="username" required /></label>
        <label>密码 <input v-model="password" autocomplete="current-password" type="password" required /></label>
        <button>登录</button>
      </form>
      <template v-else>
        <button type="button" @click="clearSession">退出账号</button>
        <form @submit.prevent="run(createMove)">
          <label>新任务 <input v-model.trim="title" maxlength="100" required /></label><button>创建</button>
        </form>
        <label v-if="moves.length">当前任务
          <select v-model.number="moveId" @change="run(loadItems)">
            <option v-for="m in moves" :key="m.id" :value="m.id">{{ m.title }}（{{ m.id }}）</option>
          </select>
        </label>
        <template v-if="moveId">
          <fieldset class="inventory-panel">
            <legend>本次搬家的物品清单</legend>

            <p v-if="savedBoxes !== null" aria-live="polite">
              生成方案使用的已保存箱数：<strong>{{ savedBoxes }} 箱</strong>
            </p>

            <form v-for="item in items" :key="item.id" class="inventory-row"
              @submit.prevent="run(() => changeItem(item))">
              <label>
                物品 <input v-model.trim="item.name" maxlength="80" required />
              </label>

              <label>
                数量
                <input v-model.number="item.quantity" type="number" min="1" max="100" required />
              </label>

              <label>
                单位
                <select v-model="item.unit">
                  <option>箱</option>
                  <option>件</option>
                </select>
              </label>

              <button type="submit">保存修改</button>
              <button type="button" @click="run(() => changeItem(item, true))">
                删除
              </button>
            </form>

            <details :open="items.length === 0">
              <summary>添加新物品</summary>

              <form class="inventory-row" @submit.prevent="run(saveItem)">
                <label>名称 <input v-model.trim="newItem.name" maxlength="80" required /></label>

                <label>
                  数量
                  <input v-model.number="newItem.quantity" type="number" min="1" max="100" required />
                </label>

                <label>
                  单位
                  <select v-model="newItem.unit">
                    <option>箱</option>
                    <option>件</option>
                  </select>
                </label>

                <button type="submit">添加到清单</button>
              </form>
            </details>
          </fieldset>

          <QuoteCompare :key="`quotes-${moveId}`" :move-id="moveId" :request="call" @saved="planRefresh++" />
          <h3>智能助手（需配置 Hermes）</h3>
          <form @submit.prevent="ask()">
            <label>
              问当前任务的助手
              <input v-model.trim="question" maxlength="2000" placeholder="比较报价并保存可行方案" required />
            </label>
            <button :disabled="generating">发送</button>
          </form>
          <p aria-live="polite">{{ answer }}</p>

          <RunTrace :key="`trace-${moveId}`" ref="trace" :move-id="moveId" :token="token" :request="call"
            @working="setWorking" @settled="settle" @expired="clearSession" />

          <PlanDesk :key="`plans-${moveId}`" :move-id="moveId" :request="call" :refresh="planRefresh"
            :draft-reply="draftReply" :generating="generating" @ask-draft="(text: string) => ask(text, true)" />
        </template>
      </template>
    </fieldset>
    <p v-if="busy">正在请求…</p>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>


<style scoped>
.inventory-panel {
  margin: 16px 0;
  padding: 12px 16px;
  border: 1px solid #b7c8db;
  border-radius: 8px;
  background: var(--color-background-soft);
}

.inventory-panel legend {
  padding: 0 6px;
  font-weight: 700;
}

.inventory-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 10px 0;
}

.inventory-row input[type='number'] {
  width: 5em;
}
</style>
