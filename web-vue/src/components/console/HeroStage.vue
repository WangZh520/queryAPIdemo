<script setup>
import { computed, ref, watch, onMounted } from 'vue'
import AppIcon from '../AppIcon.vue'

const mode = defineModel('mode', { type: String, default: 'company' })
const depth = defineModel('depth', { type: String, default: 'normal' })
const hours = defineModel('hours', { type: Number, default: 2 })
const input = defineModel('input', { type: String, default: '' })
const useMcp = defineModel('useMcp', { type: Boolean, default: false })
const useStance = defineModel('useStance', { type: Boolean, default: true })
const useEvents = defineModel('useEvents', { type: Boolean, default: true })

const props = defineProps({
  loading: { type: Boolean, default: false },
  status: { type: Object, default: null },
})
const emit = defineEmits(['submit'])

const inputEl = ref(null)

const EXAMPLES = {
  company: ['腾讯', '华为', '比亚迪', '宁德时代'],
  person: ['马化腾 腾讯', '任正非 华为', '王传福 比亚迪', '雷军 小米'],
}
const PLACEHOLDERS = {
  company: '输入企业名称，如：腾讯 / 深圳市腾讯计算机系统有限公司',
  person: '输入「人名 + 企业名」，如：马化腾 腾讯',
}

const examples = computed(() => EXAMPLES[mode.value] || [])
const placeholder = computed(() => PLACEHOLDERS[mode.value])
const mcpConfigured = computed(() => !!props.status?.mcp_configured)
const mcpHint = computed(() => (props.status && !props.status.mcp_configured ? '未配置' : ''))
const mcpTitle = computed(() => (
  mcpConfigured.value
    ? '企查查 MCP 为付费数据源，查询放在网页检索最后'
    : (props.status?.mcp_message || '未配置 mcp_config.json')
))

watch(mcpConfigured, (ok) => {
  if (!ok) useMcp.value = false
})

function pickMode(next) {
  mode.value = next
  inputEl.value?.focus()
}

function pickExample(text) {
  input.value = text
  inputEl.value?.focus()
}

function submit() {
  emit('submit')
}

onMounted(() => setTimeout(() => inputEl.value?.focus(), 200))
</script>

<template>
  <section class="vue-stage" id="stage-hero">
    <div class="hero">
      <div class="hero-eyebrow"><span class="pulse-dot"></span> AI-POWERED OPEN-SOURCE INTELLIGENCE</div>
      <h1 class="hero-title">透视公开信息<br /><span class="gradient-text">生成深度情报报告</span></h1>
      <p class="hero-sub">多引擎网页聚合 × 大模型整合，每条事实标注出处与来源等级。</p>

      <div class="mode-grid" role="radiogroup" aria-label="查询维度">
        <button
          class="mode-card"
          :class="{ 'is-active': mode === 'company' }"
          type="button"
          role="radio"
          :aria-checked="mode === 'company'"
          @click="pickMode('company')"
        >
          <span class="mode-icon company"><AppIcon name="building" /></span>
          <span class="mode-body">
            <strong>查企业</strong>
            <small>企业全貌 · 工商 · 风险 · 知产 · 动态</small>
          </span>
          <span class="mode-check"><AppIcon name="check" /></span>
        </button>
        <button
          class="mode-card"
          :class="{ 'is-active': mode === 'person' }"
          type="button"
          role="radio"
          :aria-checked="mode === 'person'"
          @click="pickMode('person')"
        >
          <span class="mode-icon person"><AppIcon name="user" /></span>
          <span class="mode-body">
            <strong>查人物</strong>
            <small>生平简历 · 观点时间线 · 大事记 · 关联</small>
          </span>
          <span class="mode-check"><AppIcon name="check" /></span>
        </button>
      </div>

      <form class="search-console" autocomplete="off" @submit.prevent="submit">
        <span class="console-icon"><AppIcon name="search" /></span>
        <input
          id="search-input"
          ref="inputEl"
          v-model="input"
          type="text"
          :placeholder="placeholder"
          aria-label="检索关键词"
        />
        <button class="btn-primary search-btn" type="submit" :disabled="loading">
          <template v-if="loading">
            <span class="spinner"></span><span class="btn-label">消歧解析中…</span>
          </template>
          <template v-else>
            <span class="btn-label">开始检索</span><AppIcon name="arrowRight" />
          </template>
        </button>
      </form>

      <div class="examples">
        <span>试试</span>
        <button
          v-for="ex in examples"
          :key="ex"
          type="button"
          class="example-chip"
          @click="pickExample(ex)"
        >{{ ex }}</button>
      </div>

      <div class="options-panel">
        <div class="option-group">
          <span class="option-label">搜索深度</span>
          <div class="segmented" role="tablist">
            <button type="button" :class="{ 'is-active': depth === 'normal' }" @click="depth = 'normal'">
              正常 <small>快抓一轮</small>
            </button>
            <button type="button" :class="{ 'is-active': depth === 'deep' }" @click="depth = 'deep'">
              深度 <small>多线程深挖</small>
            </button>
          </div>
        </div>
        <div v-show="depth === 'deep'" class="option-group hours-group">
          <span class="option-label">检索时长</span>
          <select id="hours-select" v-model.number="hours" aria-label="深度检索时长">
            <option :value="1">1 小时</option>
            <option :value="2">2 小时</option>
            <option :value="4">4 小时</option>
            <option :value="8">8 小时</option>
            <option :value="12">12 小时</option>
          </select>
        </div>
        <div class="option-toggles">
          <label class="switch" :title="mcpTitle">
            <input v-model="useMcp" type="checkbox" :disabled="!mcpConfigured" />
            <span class="slider"></span>
            <span class="switch-label">企查查 MCP <small>{{ mcpHint }}</small></span>
          </label>
          <label class="switch" title="深度检索抓正文时识别公开观点 / 立场，生成观点时间线">
            <input v-model="useStance" type="checkbox" />
            <span class="slider"></span>
            <span class="switch-label">观点账本</span>
          </label>
          <label class="switch" title="深度检索抓正文时识别带日期的事实事件，生成大事记">
            <input v-model="useEvents" type="checkbox" />
            <span class="slider"></span>
            <span class="switch-label">大事记</span>
          </label>
        </div>
      </div>

      <div class="feature-strip">
        <div class="feature">
          <span class="feature-icon cyan"><AppIcon name="sparkles" /></span><span>百科 + AI 实体消歧</span>
        </div>
        <div class="feature">
          <span class="feature-icon violet"><AppIcon name="globe" /></span><span>百度 / 360 多引擎聚合</span>
        </div>
        <div class="feature">
          <span class="feature-icon pink"><AppIcon name="chat" /></span><span>观点账本 + 时间线</span>
        </div>
        <div class="feature">
          <span class="feature-icon amber"><AppIcon name="calendar" /></span><span>大事记时间线</span>
        </div>
        <div class="feature">
          <span class="feature-icon lime"><AppIcon name="shield" /></span><span>事实交叉核验</span>
        </div>
        <div class="feature">
          <span class="feature-icon blue"><AppIcon name="fileText" /></span><span>母版 / 报告本地落盘</span>
        </div>
      </div>
    </div>
  </section>
</template>
