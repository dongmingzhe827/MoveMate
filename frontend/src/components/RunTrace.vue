<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { runEvents, type Entry } from '../runEvents'

type Api = (path: string, method?: string, body?: unknown) => Promise<unknown>

const props = defineProps<{ moveId: number; token: string; request: Api }>()
const emit = defineEmits<{
  expired: []
  working: [move: number, value: boolean]
  settled: [move: number, text: string, draft: boolean]
}>()

const path = `/moves/${props.moveId}/runs`
const key = 'movemate.trace.' + props.moveId
const rid = ref('')
const note = ref('')
const entries = ref<Entry[]>([])
const pending = ref(false)
const paused = ref(false)
const controller = new AbortController()
const signal = controller.signal
let cursor = 0

class StreamHttpError extends Error {
  code: number
  constructor(code: number) {
    super('事件接口 HTTP ' + code)
    this.code = code
  }
}

async function readOnce() {
  const url = `/api${path}/${encodeURIComponent(rid.value)}/events?after=${cursor}`
  const res = await fetch(url, {
    signal,
    headers: {
      Authorization: 'Bearer ' + props.token,
      Accept: 'text/event-stream',
    },
  })
  if (!res.ok) throw new StreamHttpError(res.status)
  if (!res.body) throw new Error('没有收到事件流')

  for await (const e of runEvents(res.body, cursor)) {
    if (e.kind === 'state') return e.data
    if (e.id !== undefined) {
      entries.value.push(e)
      cursor = e.id
    }
  }
  throw new Error('连接提前结束')
}

async function open(message?: string, draft = false) {
  if (pending.value || (message !== undefined && paused.value)) return

  pending.value = true
  paused.value = false
  emit('working', props.moveId, true)

  try {
    let id = sessionStorage.getItem(key)

    if (message !== undefined) {
      const r = await props.request(path, 'POST', { message }) as { run_id: string }
      id = r.run_id
    } else {
      draft = sessionStorage.getItem(key + '.target') === 'draft'
      if (!id) {
        const r = await props.request(path + '/latest') as { run_id: string | null }
        id = r.run_id
      }
    }

    if (signal.aborted) return
    if (!id) {
      rid.value = ''
      note.value = ''
      entries.value = []
      return
    }

    rid.value = id
    sessionStorage.setItem(key, id)
    sessionStorage.setItem(key + '.target', draft ? 'draft' : 'chat')
    entries.value = []
    cursor = 0

    for (let attempt = 0; ; attempt++) {
      try {
        note.value = attempt ? '正在接回原运行' : '正在读取运行记录'
        const end = await readOnce()
        if (signal.aborted) return

        const ok = end.status === 'done'
        note.value = ok ? '已完成' : String(end.error || end.status)
        emit('settled', props.moveId, ok ? String(end.answer ?? '') : note.value, draft)
        return
      } catch (e) {
        if (signal.aborted) return
        if ((e instanceof StreamHttpError && e.code < 500) || attempt >= 3) throw e
        await new Promise(resolve => setTimeout(resolve, 1000))
      }
    }
  } catch (e) {
    if (!signal.aborted) {
      if (e instanceof StreamHttpError && e.code === 401) {
        emit('expired')
        return
      }
      paused.value = true
      note.value = e instanceof Error ? e.message : '运行连接失败'
      if (e instanceof StreamHttpError && e.code === 404) {
        sessionStorage.removeItem(key)
      }
    }
  } finally {
    pending.value = false
    if (!signal.aborted) emit('working', props.moveId, paused.value)
  }
}

function start(message: string, draft: boolean) {
  if (message.trim()) void open(message.trim(), draft)
}

defineExpose({ start })
onMounted(() => void open())
onBeforeUnmount(() => controller.abort())
</script>

<template>
  <section v-if="rid || note">
    <p>运行编号 <code>{{ rid }}</code>　<span role="status">{{ note }}</span></p>
    <button v-if="paused" type="button" :disabled="pending" @click="open()">
      恢复运行记录
    </button>
    <ol>
      <li v-for="e in entries" :key="e.id">
        <details>
          <summary>
            {{ e.kind }} {{ e.data.tool }} {{ e.data.error }}
            <span v-if="e.data.elapsed_ms != null">（{{ e.data.elapsed_ms }} ms）</span>
          </summary>
          <pre>{{ JSON.stringify(e.data, null, 2) }}</pre>
        </details>
      </li>
    </ol>
  </section>
</template>
