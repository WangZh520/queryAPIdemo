/** 通用格式化 / 剪贴板 / 下载工具。 */

export function fmtClock(sec) {
  sec = Math.max(0, Math.floor(Number(sec) || 0))
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  return [h, m, s].map((n) => String(n).padStart(2, '0')).join(':')
}

export function fmtDateTime(value) {
  if (!value) return ''
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return String(value)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export function confInfo(v) {
  const s = String(v ?? '').trim().toLowerCase()
  if (['high', '高', '高置信'].includes(s)) return { cls: 'high', label: '高' }
  if (['medium', 'mid', '中', '中置信'].includes(s)) return { cls: 'medium', label: '中' }
  if (['low', '低', '低置信'].includes(s)) return { cls: 'low', label: '低' }
  const n = Number(s)
  if (!Number.isNaN(n)) {
    const p = n <= 1 ? n * 100 : n
    const label = `${Math.round(p)}%`
    if (p >= 80) return { cls: 'high', label }
    if (p >= 50) return { cls: 'medium', label }
    return { cls: 'low', label }
  }
  return { cls: 'unknown', label: v ? String(v) : '未知' }
}

export async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text)
    return
  }
  const ta = document.createElement('textarea')
  ta.value = text
  document.body.appendChild(ta)
  ta.select()
  document.execCommand('copy')
  ta.remove()
}

export function downloadText(filename, text, mime = 'text/markdown;charset=utf-8') {
  const blob = new Blob([text], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  setTimeout(() => {
    URL.revokeObjectURL(url)
    a.remove()
  }, 200)
}
