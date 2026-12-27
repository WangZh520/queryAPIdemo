<script setup>
import { reactive, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { post } from '../api/client'
import { ui } from '../stores/ui'
import { useStatus, refreshStatus } from '../composables/useStatus'
import { toast } from '../stores/toast'

const status = useStatus()
const form = reactive({
  baseUrl: 'https://api.deepseek.com',
  model: 'deepseek-chat',
  vision: 'deepseek-flash',
  apiKey: '',
  persist: true,
})
const showKey = ref(false)
const saving = ref(false)
const keyInput = ref(null)

watch(() => ui.settingsOpen, (open) => {
  if (!open) return
  const s = status.data || {}
  form.baseUrl = s.llm_base_url || 'https://api.deepseek.com'
  form.model = s.llm_model || 'deepseek-chat'
  form.vision = s.llm_vision_model || 'deepseek-flash'
  form.apiKey = ''
  showKey.value = false
  setTimeout(() => keyInput.value?.focus(), 260)
})

watch(() => status.data?.llm_configured, () => {})

function close() {
  ui.settingsOpen = false
}

async function save() {
  if (saving.value) return
  saving.value = true
  try {
    const res = await post('/api/settings', {
      llm_api_key: form.apiKey.trim(),
      llm_model: form.model.trim(),
      llm_base_url: form.baseUrl.trim(),
      llm_vision_model: form.vision.trim(),
      persist: form.persist,
    })
    status.data = res
    status.error = ''
    status.loading = false
    close()
    const msg = res.persisted
      ? '配置已保存并写入 .env'
      : (res.llm_configured ? '配置已保存（仅本次运行生效）' : '配置已保存')
    toast(msg, 'success')
  } catch (e) {
    toast('保存失败：' + e.message, 'error')
  } finally {
    saving.value = false
  }
}

function onKey(e) {
  if (e.key === 'Escape' && ui.settingsOpen) close()
}
onMounted(() => document.addEventListener('keydown', onKey))
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))

// 页面加载后若尚未拿到状态，补拉一次（App 已调用，这里兜底）
onMounted(() => { if (!status.data && !status.loading) refreshStatus() })
</script>

<template>
  <div
    class="modal"
    :class="{ 'is-open': ui.settingsOpen }"
    :aria-hidden="!ui.settingsOpen"
    @click.self="close"
  >
    <div class="modal-card panel">
      <div class="modal-head">
        <div>
          <h3>运行配置</h3>
          <small>OpenAI 兼容接口 · 默认 DeepSeek</small>
        </div>
        <button class="icon-close" type="button" aria-label="关闭" @click="close">✕</button>
      </div>
      <div class="modal-body">
        <label class="field">
          <span>LLM Base URL</span>
          <input v-model="form.baseUrl" type="text" placeholder="https://api.deepseek.com" />
        </label>
        <label class="field">
          <span>模型名称</span>
          <input v-model="form.model" type="text" placeholder="deepseek-chat" />
        </label>
        <label class="field">
          <span>API Key</span>
          <div class="input-affix">
            <input
              ref="keyInput"
              v-model="form.apiKey"
              :type="showKey ? 'text' : 'password'"
              :placeholder="status.data?.llm_configured ? '已配置（留空保持不变）' : 'sk-...'"
              autocomplete="off"
            />
            <button type="button" @click="showKey = !showKey">{{ showKey ? '隐藏' : '显示' }}</button>
          </div>
        </label>
        <label class="field">
          <span>视觉模型（截图识图）</span>
          <input v-model="form.vision" type="text" placeholder="deepseek-flash" />
        </label>
        <label class="check">
          <input v-model="form.persist" type="checkbox" />
          <span>同时保存到 <code>.env</code>（下次启动自动生效）</span>
        </label>
        <p class="field-hint">
          未配置 API Key 时以 mock 模式运行：可走完完整流程，但报告为占位内容。企查查 MCP 配置位于
          <code>mcp_config.json</code>（不在界面中修改）。
        </p>
      </div>
      <div class="modal-foot">
        <button class="btn-ghost" type="button" @click="close">取消</button>
        <button class="btn-primary sm" type="button" :disabled="saving" @click="save">
          {{ saving ? '保存中…' : '保存配置' }}
        </button>
      </div>
    </div>
  </div>
</template>
