/** 与 FastAPI 后端通信的统一封装（同源 /api，开发模式由 Vite 代理到 8600）。 */
export async function api(path, body) {
  const opts = body === undefined
    ? { method: 'GET', headers: { Accept: 'application/json' } }
    : {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(body),
      }
  const res = await fetch(path, opts)
  let data = null
  try { data = await res.json() } catch (_) { /* 非 JSON 响应 */ }
  if (!res.ok) {
    const detail = data && (data.detail || data.error)
    const msg = typeof detail === 'string' ? detail : `请求失败（${res.status}）`
    throw new Error(msg)
  }
  return data
}

export const get = (path) => api(path)
export const post = (path, body = {}) => api(path, body)
