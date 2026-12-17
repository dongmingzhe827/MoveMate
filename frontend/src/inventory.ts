type Quantity = { unit: '箱' | '件'; quantity: number }

export function defaultItem(): Quantity & { name: string } {
  return { name: '纸箱', quantity: 6, unit: '箱' }
}

// 与后端 plan_service.compare 的报价口径一致。
export function countBoxes(items: Quantity[]) {
  return items.reduce((total, item) =>
    item.unit === '箱' ? total + item.quantity : total, 0)
}
