<script setup>
import { computed, ref, watch, nextTick } from 'vue'
import AppIcon from '../AppIcon.vue'
import AnimatedNumber from '../AnimatedNumber.vue'
import { fmtClock } from '../../utils/format'

const props = defineProps({
  job: { type: Object, default: null },
  ctx: { type: Object, default: null },
  stopping: { type: Boolean, default: false },
})
const emit = defineEmits(['pause', 'resume', 'stop', 'newQuery'])

const DEEP_STATS = [
  { key: 'found', label: '已发现链接', cls: 'cyan', icon: 'link' },
  { key: 'unique', label: '去重材料', cls: 'violet', icon: 'fileText' },
  { key: 'viewpoints', label: '观点账本', cls: 'pink', icon: 'chat' },
  { key: 'events', label: '大事记', cls: 'amber', icon: 'calendar' },
  { key: 'errors', label: '错误', cls: 'red', icon: 'alert' },
  { key: 'skipped_robots', label: 'robots 跳过', cls: 'muted', icon: 'robot' },
  { key: 'skipped_blocked', label: '域名退避', cls: 'muted', icon: 'shield' },
  { key: 'skipped_junk', label: '垃圾页过滤', cls: 'muted', icon: 'broom' },
]
const STATUS_MAP = { planning: '规划中', crawling: '抓取中', done: '整合中', stopped: '已停止', error: '出错', idle: '准备中' }

const isDeep = computed(() => props.ctx?.depth === 'deep')
const title = computed(() => {
  const c = props.ctx
  if (!c) return '正在检索'
  return c.mode === 'person' ? `${c.person} · ${c.company}` : c.company
})
const eyebrow = computed(() => (
  isDeep.value ? `阶段 03 · 深度检索（最长 ${props.ctx?.hours || 2} 小时）` : '阶段 03 · 正常版检索'
))
const sub = computed(() => (
  isDeep.value
    ? '多线程拟人抓取 + 翻页 + 正文提取 + 迭代扩词，可随时暂停 / 继续 / 停止；完成后自动整合、核验并落盘。'
    : `AI 规划关键词 → 多引擎网页聚合${props.ctx?.useMcp ? ' → 企查查补充' : ''} → 大模型整合 → 落盘归档。`
))

const status = computed(() => props.job?.status || 'running')
const finished = computed(() => status.value !== 'running')
const p = computed(() => props.job?.progress || {})
const paused = computed(() => !!props.job?.paused)

const elapsed = computed(() => Number(props.job?.elapsed || 0))
const budget = computed(() => Number(props.job?.hours || props.ctx?.hours || 2) * 3600)
const gaugeOffset = computed(() => {
  const frac = Math.max(0, Math.min(1, elapsed.value / (budget.value || 1)))
  return 326.73 * (1 - frac)
})
const statusText = computed(() => {
  if (paused.value) return '已暂停'
  return STATUS_MAP[p.value.status] || props.job?.stage_label || '运行中'
})
const roundText = computed(() => `第 ${p.value.round || 0} 轮`)
const totalText = computed(() => `方向 ${p.value.total ?? 0}`)
const currentText = computed(() => {
  if (!props.job) return '正在启动深度检索…'
  if (props.job.stage === 'integrate' && p.value.status === 'done') return '抓取完成，AI 正在整合报告并生成简报…'
  return p.value.current || '…'
})

const normalStages = computed(() => props.job?.stages || [])
const queries = computed(() => props.job?.queries || [])

const logs = computed(() => props.job?.logs || [])
const logEl = ref(null)

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ))
}
function logHtml(line) {
  let html = escapeHtml(line)
  html = html.replace(/compliance=(\w+)/g, '<span class="log-comp">compliance=$1</span>')
  html = html.replace(/^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) /, '<span class="log-time">$1</span> ')
  return html
}
function lineClass(line) {
  if (/\bERROR\b|Traceback|Exception|失败/.test(line)) return 'err'
  if (/\bWARNING\b|警告/.test(line)) return 'warn'
  return ''
}

watch(
  () => logs.value.join('\n'),
  () => {
    const el = logEl.value
    if (!el) return
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 90
    if (nearBottom) nextTick(() => { el.scrollTop = el.scrollHeight })
  },
)
</script>

<template>
  <section class="vue-stage" id="stage-running">
    <div class="running-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> {{ eyebrow }}</div>
        <h2>{{ title }}</h2>
        <p class="section-desc">{{ sub }}</p>
      </div>
      <div v-if="isDeep" class="running-actions">
        <button v-show="!paused" class="btn-ghost" type="button" :disabled="finished" @click="emit('pause')">
          <AppIcon name="pause" /><span>暂停</span>
        </button>
        <button v-show="paused" class="btn-ghost" type="button" :disabled="finished" @click="emit('resume')">
          <AppIcon name="play" /><span>继续</span>
        </button>
        <button class="btn-danger" type="button" :disabled="finished || stopping" @click="emit('stop')">
          <AppIcon name="stop" /><span>{{ stopping ? '收尾中…' : '停止' }}</span>
        </button>
      </div>
    </div>

    <!-- 正常版：阶段流水线 -->
    <div v-if="!isDeep" id="normal-progress" class="panel progress-panel">
      <div class="stage-list">
        <template v-if="normalStages.length">
          <div
            v-for="(s, i) in normalStages"
            :key="s.key"
            class="stage-row"
            :class="'is-' + (s.status || 'pending')"
          >
            <div class="stage-marker">
              <AppIcon v-if="s.status === 'done'" name="check" />
              <span v-else-if="s.status === 'active'" class="spinner"></span>
              <template v-else>{{ i + 1 }}</template>
            </div>
            <div class="stage-info">
              <div class="stage-name">{{ s.label }}</div>
              <div class="stage-sub">{{ s.detail }}</div>
            </div>
            <div class="stage-state">
              {{ s.status === 'active' ? '进行中' : s.status === 'done' ? '已完成' : '等待中' }}
            </div>
          </div>
        </template>
        <div v-else class="stage-row is-active">
          <div class="stage-marker"><span class="spinner"></span></div>
          <div class="stage-info">
            <div class="stage-name">正在创建任务…</div>
            <div class="stage-sub">AI 规划、检索与整合即将开始</div>
          </div>
          <div class="stage-state">进行中</div>
        </div>
      </div>
      <div v-if="queries.length" class="queries">
        <div class="queries-label">搜索关键词 · {{ queries.length }}</div>
        <div class="query-chips">
          <span
            v-for="(q, i) in queries"
            :key="q"
            class="query-chip"
            :style="{ animationDelay: Math.min(i, 12) * 40 + 'ms' }"
          >{{ q }}</span>
        </div>
      </div>
    </div>

    <!-- 深度版：实时仪表盘 -->
    <div v-if="isDeep" class="deep-progress">
      <div class="deep-top">
        <div class="panel gauge-card">
          <div class="gauge-wrap">
            <svg class="gauge" viewBox="0 0 120 120">
              <defs>
                <linearGradient id="gauge-grad" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0%" stop-color="#22d3ee" />
                  <stop offset="55%" stop-color="#818cf8" />
                  <stop offset="100%" stop-color="#f472b6" />
                </linearGradient>
              </defs>
              <circle class="gauge-bg" cx="60" cy="60" r="52" />
              <circle class="gauge-fg" cx="60" cy="60" r="52" :style="{ strokeDashoffset: gaugeOffset }" />
            </svg>
            <div class="gauge-center">
              <strong>{{ fmtClock(elapsed) }}</strong>
              <small>/ {{ fmtClock(budget) }}</small>
            </div>
          </div>
          <div class="gauge-label">已用时 / 时长预算</div>
        </div>
        <div class="panel current-card">
          <div class="current-tag">当前动作</div>
          <div class="current-text">{{ currentText }}</div>
          <div class="deep-meta">
            <span class="chip"><i class="dot live"></i><span>{{ statusText }}</span></span>
            <span class="chip">{{ roundText }}</span>
            <span class="chip">{{ totalText }}</span>
          </div>
        </div>
      </div>
      <div class="stat-grid">
        <div v-for="st in DEEP_STATS" :key="st.key" class="stat-card" :class="st.cls">
          <div class="stat-top">
            <span class="stat-icon"><AppIcon :name="st.icon" /></span>
            <span class="stat-label">{{ st.label }}</span>
          </div>
          <AnimatedNumber :value="Number(p[st.key] || 0)" />
        </div>
      </div>
    </div>

    <!-- 运行日志 -->
    <div class="panel console-panel">
      <div class="console-head">
        <span class="console-dots"><i></i><i></i><i></i></span>
        <span class="console-title">运行日志</span>
        <span class="console-hint">实时刷新 · compliance= 为合规审计字段</span>
      </div>
      <div ref="logEl" class="console-body">
        <div v-if="!logs.length" class="log-empty">等待运行日志…</div>
        <div
          v-for="(line, i) in logs"
          :key="i"
          class="log-line"
          :class="lineClass(line)"
          v-html="logHtml(line)"
        ></div>
      </div>
    </div>

    <!-- 结束 / 错误提示 -->
    <div v-if="status === 'stopped' || status === 'error'" class="running-status">
      <div class="status-card" :class="status">
        <div>
          <strong>{{ status === 'error' ? '检索失败' : '已停止' }}</strong>
          <p v-if="status === 'error'">{{ job?.error || '未知错误' }}</p>
          <p v-else>任务已停止。已抓取的材料保留在 checkpoint（progress.json）中，未执行整合与落盘。</p>
        </div>
        <div class="status-actions">
          <button class="btn-ghost" type="button" @click="emit('newQuery')">发起新查询</button>
        </div>
      </div>
    </div>
  </section>
</template>
