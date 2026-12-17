<script setup lang="ts">
import { ref, onMounted, watch  } from 'vue'
import Icon from './Icon.vue'
import Estimate from './Estimate.vue'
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
const username = ref(sessionStorage.getItem('movemate.name') || 'alice'), password = ref('')
const moves = ref<Move[]>([]), items = ref<Item[]>([])
const moveId = ref(Number(sessionStorage.getItem('movemate.demoMove') ?? 0))
const view = ref<'estimate' | 'planner'>(token.value ? 'planner' : 'estimate')
const loginBox = ref<HTMLDialogElement>()
const help = ref<HTMLDialogElement>()
const creating = ref(false)
const title = ref('毕业搬家')

function openPlanner() {
  if (!token.value) {
    error.value = ''
    loginBox.value?.showModal()
    return
  }
  view.value = 'planner'
  window.scrollTo(0,0)
}
const newItem = ref(defaultItem())
const question = ref('')
const answer = ref('')
const draftReply = ref('')
const generating = ref(false)
const busy = ref(false), error = ref('')

function clearSession() {
  view.value = 'estimate'
  creating.value = false
  error.value = ''
  password.value = ''
  sessionStorage.removeItem('movemate.name')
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
    if (res.status === 401 && sentToken && sentToken === token.value) {
      clearSession()
      loginBox.value?.showModal()
      error.value = '登录已过期，请重新登录。'
    }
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
  sessionStorage.setItem('movemate.name', username.value)
  loginBox.value?.close()
  openPlanner()
  await loadMoves()
}

async function createMove() {
  const move = await call('/moves', 'POST', { title: title.value })
  creating.value = false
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
  newItem.value = defaultItem()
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
<header class="top"><div class="wrap bar">
    <button class="brand" @click="view='estimate'"><img src="/box.svg" alt=""/>MoveMate</button>
    <nav>
      <button :class="{active:view==='estimate'}" @click="view='estimate'">快速估价</button>
      <button :class="{active:view==='planner'}" @click="openPlanner">我的搬家</button>
    </nav>
    <button class="guide" @click="help?.showModal()"><Icon name="info"/>使用指南</button>
    <button v-if="!token" class="primary" data-testid="login-open" @click="openPlanner"><Icon name="user"/>登录</button>
    <div v-else class="identity"><span>{{username}}</span><button class="plain" data-testid="logout" :disabled="busy" @click="clearSession">退出</button></div>
  </div></header>

  <main class="wrap">
    <Estimate v-if="view==='estimate'" @plan="openPlanner"/>
    <div v-show="view==='planner'" v-if="token" class="workspace">
      <div class="workhead">
        <h1>我的搬家</h1>
        <label v-if="moves.length" class="move-choice">
          <select data-testid="move-select" aria-label="当前任务" :disabled="busy" v-model.number="moveId" @change="run(loadItems)">
            <option v-for="m in moves" :key="m.id" :value="m.id">{{m.title}} · #{{m.id}}</option>
          </select>
        </label>
        <button class="primary" data-testid="new-move" v-if="moves.length" @click="title=''; creating=!creating"><Icon name="plus"/>新建任务</button>
      </div>
      <p v-if="error" role="alert">{{error}}</p>
      <section class="card create" v-if="creating || !moves.length">
        <h2><Icon name="truck"/>{{moves.length ? '新建搬家任务' : '第一步，给这次搬家起个名字'}}</h2>
        <p class="muted">每次搬家的清单、报价和待办会单独保存，随时可以切换。</p>
        <form data-testid="move-form" class="line" @submit.prevent="run(createMove)">
          <input v-model.trim="title" aria-label="任务名称" placeholder="例如：毕业搬家" maxlength="100" required />
          <button class="primary" :disabled="busy || !title">创建任务</button>
          <button class="plain" v-if="moves.length" type="button" @click="creating=false">取消</button>
        </form>
      </section>
      <template v-if="moveId">
        <div class="anchors">
          <a href="#inventory">物品清单</a><a href="#quotes">商家报价</a>
          <a href="#plan">方案与待办</a><a href="#assistant">智能助手</a>
        </div>
        <div class="columns">
          <div class="stack">
            <section class="card" id="inventory">
              <h2><Icon name="cube"/>物品清单<small data-testid="saved-boxes">已保存 {{savedBoxes ?? '–'}} 箱</small></h2>
              <p class="muted">只按“箱”计费，其他物品可以按“件”记录。</p>
              <fieldset :disabled="busy">
                <form v-for="item in items" :key="item.id" class="item" data-testid="item-row" @submit.prevent="run(() => changeItem(item))">
                  <input v-model.trim="item.name" aria-label="物品" maxlength="80" required/>
                  <input v-model.number="item.quantity" aria-label="数量" type="number" min="1" max="100" required/>
                  <select v-model="item.unit" aria-label="单位"><option>箱</option><option>件</option></select>
                  <button type="submit" class="plain">保存</button>
                  <button type="button" class="delete" aria-label="删除" @click="run(() => changeItem(item,true))"><Icon name="trash"/></button>
                </form>
                <form class="item add" data-testid="item-form" @submit.prevent="run(saveItem)">
                  <label>物品名称<input v-model.trim="newItem.name" maxlength="80" required/></label>
                  <label>数量<input v-model.number="newItem.quantity" type="number" min="1" max="100" required/></label>
                  <label>单位<select v-model="newItem.unit"><option>箱</option><option>件</option></select></label>
                  <button class="secondary" type="submit"><Icon name="plus"/>添加</button>
                </form>
              </fieldset>
            </section>
            <QuoteCompare :key="'quotes-'+moveId" :move-id="moveId" :request="call" :saved-boxes="savedBoxes" @saved="planRefresh++"/>
          </div>
          <div class="stack">
            <PlanDesk :key="'plans-'+moveId" :move-id="moveId" :request="call" :refresh="planRefresh"
              :draft-reply="draftReply" :generating="generating" @ask-draft="(text:string)=>ask(text,true)"/>
            <section class="card" id="assistant">
              <h2><Icon name="spark"/>智能助手<small>Hermes</small></h2>
              <p class="muted">连接本地 Hermes 后，可通过对话管理清单、比价和保存方案。</p>
              <form class="line" @submit.prevent="ask()">
                <input v-model.trim="question" maxlength="2000" placeholder="帮我比较当前报价" aria-label="问助手" required/>
                <button class="primary" :disabled="generating || !question">发送</button>
              </form>
              <p v-if="answer" role="status">{{answer}}</p>
              <RunTrace :key="'trace-'+moveId" ref="trace" :move-id="moveId" :token="token" :request="call"
                @working="setWorking" @settled="settle" @expired="clearSession"/>
            </section>
          </div>
        </div>
      </template>
    </div>
  </main>

  <dialog ref="loginBox" aria-labelledby="login-title" @close="password=''">
    <button class="close" aria-label="关闭" :disabled="busy" @click="loginBox?.close()"><Icon name="close"/></button>
    <img src="/box.svg" alt="" width="46"/>
    <h2 id="login-title">登录 MoveMate</h2>
    <p class="muted">继续管理你的搬家任务、商家报价和待办。</p>
    <form data-testid="login-form" class="stack" @submit.prevent="run(login)">
      <label>账号<input v-model.trim="username" autocomplete="username" required/></label>
      <label>密码<input v-model="password" autocomplete="current-password" type="password" placeholder="输入初始化时设置的密码" required/></label>
      <p v-if="error" role="alert">{{error}}</p>
      <button class="primary wide" :disabled="busy">{{busy?'登录中…':'登录'}}</button>
    </form>
    <p class="muted">本地演示账号为 alice 或 bob。密码查看方式见项目 README。</p>
  </dialog>
  <dialog ref="help" aria-labelledby="help-title">
    <button class="close" aria-label="关闭" @click="help?.close()"><Icon name="close"/></button>
    <h2 id="help-title">使用指南</h2>
    <ol>
      <li>快速估价用示例费率计算，调整箱数后点“计算费用”。</li>
      <li>登录后创建搬家任务，按箱或按件登记物品。</li>
      <li>添加商家费用、开始时间和时长。所有时间均按北京时间填写。</li>
      <li>保存预算和截止时间，生成可行草稿，确认后即可跟踪待办。</li>
    </ol>
    <button class="primary wide" @click="help?.close();openPlanner()">进入我的搬家<Icon name="arrow"/></button>
  </dialog>
</template>
