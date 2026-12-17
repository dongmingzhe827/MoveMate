import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createServer as httpServer } from 'node:http'
import { test } from 'node:test'
import { createServer as viteServer, resolveConfig } from 'vite'
import { countBoxes, defaultItem } from '../src/inventory.ts'
import { runEvents } from '../src/runEvents.ts'

test('默认纸箱参与报价，其他物品按件保存但不计入箱数', () => {
  assert.equal(countBoxes([]), 0)
  assert.equal(countBoxes([defaultItem()]), 6)
  assert.equal(countBoxes([defaultItem(), { unit: '件', quantity: 20 }, { unit: '箱', quantity: 1 }]), 7)
})

test('跨字节的中文、多事件、心跳和断线重放不丢失终态', async () => {
  const raw = ': heartbeat\n\n' +
    'data: {"id":1,"kind":"start","data":{}}\n\n' +
    'id: 2\r\ndata: {"id":2,"kind":"tool.start","data":{"name":"纸箱"}}\r\n\r\n' +
    'data: {"id":2,"kind":"tool.start","data":{}}\n\n' +
    'data: {"kind":"state","data":{"status":"done"}}\n\n'
  const bytes = new TextEncoder().encode(raw)
  for (const size of [1, bytes.length]) {
    const stream = new ReadableStream({
      start(controller) {
        for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size))
        controller.close()
      },
    })
    assert.deepEqual(await Array.fromAsync(runEvents(stream, 1)), [
      { id: 2, kind: 'tool.start', data: { name: '纸箱' } },
      { kind: 'state', data: { status: 'done' } },
    ])
    assert.equal(stream.locked, false)
  }
})

test('缺少终态时抛出错误，触发重连', async () => {
  const stream = new Response('data: {"id":1,"kind":"start","data":{}}\n\n').body
  await assert.rejects(Array.fromAsync(runEvents(stream, 0)), /连接提前结束/)
  assert.equal(stream.locked, false)
})

test('开发与预览代理使用同一后端，转发请求路径、鉴权头和事件流', async t => {
  const api = httpServer((req, res) => {
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    const data = { path: req.url, authorization: req.headers.authorization }
    res.end('data: ' + JSON.stringify({ kind: 'state', data }) + '\n\n')
  })
  api.listen(0, '127.0.0.1')
  await once(api, 'listening')
  t.after(() => api.close())
  const previous = process.env.MOVEMATE_BACKEND
  const target = 'http://127.0.0.1:' + api.address().port
  process.env.MOVEMATE_BACKEND = target
  t.after(() => {
    if (previous === undefined) delete process.env.MOVEMATE_BACKEND
    else process.env.MOVEMATE_BACKEND = previous
  })
  const options = {
    logLevel: 'error',
    server: { host: '127.0.0.1', port: 0, hmr: false },
    optimizeDeps: { noDiscovery: true },
  }
  const config = await resolveConfig(options, 'serve', 'production', 'production', true)
  assert.equal(config.preview.proxy['/api'], target)
  const vite = await viteServer(options)
  t.after(() => vite.close())
  await vite.listen()
  const path = '/api/moves/5/runs/sample/events?after=3'
  const authorization = 'Bearer test-only'
  const result = await fetch('http://127.0.0.1:' + vite.httpServer.address().port + path, {
    headers: { authorization },
  })
  assert.equal(result.status, 200)
  assert.deepEqual(await Array.fromAsync(runEvents(result.body, 3)), [
    { kind: 'state', data: { path, authorization } },
  ])
})
