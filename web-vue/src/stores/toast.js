import { reactive } from 'vue'

export const toastState = reactive({ items: [] })
let seq = 0

export function dismissToast(id) {
  const i = toastState.items.findIndex((t) => t.id === id)
  if (i >= 0) toastState.items.splice(i, 1)
}

export function toast(message, type = 'info', duration = 3200) {
  const id = ++seq
  toastState.items.push({ id, message, type })
  setTimeout(() => dismissToast(id), duration)
}
