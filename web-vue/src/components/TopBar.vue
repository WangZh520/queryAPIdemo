<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useStatus } from '../composables/useStatus'
import { ui } from '../stores/ui'
import AppIcon from './AppIcon.vue'

const route = useRoute()
const router = useRouter()
const status = useStatus()

const isFlow = computed(() => route.name === 'flow')
const s = computed(() => status.data || {})

const llmClass = computed(() => {
  if (status.error) return 'bad'
  return s.value.llm_configured ? 'ok' : 'warn'
})
const llmText = computed(() => {
  if (status.error) return '服务不可达'
  if (status.loading && !status.data) return '检查中…'
  return s.value.llm_configured ? `LLM · ${s.value.llm_model}` : 'LLM 未配置（mock）'
})
const llmTitle = computed(() => {
  if (status.error) return status.error
  return s.value.llm_configured
    ? `${s.value.llm_base_url} · ${s.value.llm_model}`
    : '未配置 API Key，报告为占位内容'
})
const mcpClass = computed(() => (s.value.mcp_configured ? 'ok' : 'bad'))
const mcpText = computed(() => {
  if (status.loading && !status.data) return '检查中…'
  return s.value.mcp_configured ? '企查查 MCP 已配置' : '企查查 MCP 未配置'
})

function onBrand(e) {
  e.preventDefault()
  if (isFlow.value) {
    router.push('/')
    return
  }
  ui.brandTick++
}
</script>

<template>
  <header class="topbar">
    <a class="brand" href="/" :title="isFlow ? '返回检索台' : '返回首页'" @click="onBrand">
      <span class="brand-mark">
        <svg viewBox="0 0 40 40" fill="none">
          <circle cx="20" cy="20" r="11" stroke="white" stroke-width="2" opacity=".9" />
          <circle cx="20" cy="20" r="5.5" stroke="white" stroke-width="1.6" opacity=".55" />
          <circle cx="20" cy="20" r="2.4" fill="white" />
          <path class="radar-sweep" d="M20 20 L20 9 A11 11 0 0 1 30.5 15.5 Z" fill="white" opacity=".35" />
        </svg>
      </span>
      <span class="brand-text">
        <strong>情报检索台</strong>
        <small>{{ isFlow ? 'queryAPIdemo · Code Flow Atlas' : 'queryAPIdemo · Vue 3 Edition' }}</small>
      </span>
    </a>

    <div class="topbar-actions">
      <template v-if="!isFlow">
        <span class="chip status-chip vue-chip" title="Vue 3 重制版"><i class="dot"></i><span>Vue 3</span></span>
        <span class="chip status-chip" :class="llmClass" :title="llmTitle">
          <i class="dot"></i><span>{{ llmText }}</span>
        </span>
        <span class="chip status-chip" :class="mcpClass" :title="s.mcp_message || '企查查 MCP 配置状态'">
          <i class="dot"></i><span>{{ mcpText }}</span>
        </span>
        <button class="btn-ghost" type="button" @click="ui.historyOpen = true">
          <AppIcon name="history" /><span>历史</span>
        </button>
        <button class="btn-ghost" type="button" @click="ui.settingsOpen = true">
          <AppIcon name="settings" /><span>配置</span>
        </button>
        <router-link class="btn-ghost" to="/flow" title="查看项目代码流程全景">
          <AppIcon name="flow" /><span>流程</span>
        </router-link>
      </template>
      <template v-else>
        <span class="chip status-chip vue-chip"><i class="dot"></i><span>Vue 3</span></span>
        <span class="chip status-chip ok"><i class="dot"></i><span>代码流程全景</span></span>
        <router-link class="btn-ghost" to="/">
          <AppIcon name="arrowLeft" /><span>返回检索台</span>
        </router-link>
      </template>
    </div>
  </header>
</template>
