import { reactive } from 'vue'
import { get } from '../api/client'

const state = reactive({ data: null, loading: true, error: '' })

export async function refreshStatus() {
  try {
    const data = await get('/api/status')
    state.data = data
    state.error = ''
    return data
  } catch (e) {
    state.error = e.message || '服务不可达'
    return null
  } finally {
    state.loading = false
  }
}

export function useStatus() {
  return state
}
