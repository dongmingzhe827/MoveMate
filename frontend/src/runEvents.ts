export type Entry = { id?: number; kind: string; data: Record<string, unknown> }

// 一个事件可能跨多个网络分片。断线重试时跳过已经展示过的事件。
export async function* runEvents(stream: ReadableStream<Uint8Array>, after: number) {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const part = await reader.read()
      if (part.done) throw new Error('连接提前结束')
      buffer += decoder.decode(part.value, { stream: true })
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() ?? ''
      for (const block of blocks) {
        const json = block.split(/\r?\n/)
          .filter(line => line.startsWith('data:'))
          .map(line => line.slice(5))
          .join('\n')
        if (!json) continue
        const event: Entry = JSON.parse(json)
        if (event.kind === 'state') {
          yield event
          return
        }
        if (typeof event.id === 'number' && event.id > after) {
          after = event.id
          yield event
        }
      }
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
