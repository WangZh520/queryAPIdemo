<script setup>
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { post, get } from '../api/client'
import { useStatus } from '../composables/useStatus'
import { ui } from '../stores/ui'
import { toast } from '../stores/toast'
import HeroStage from '../components/console/HeroStage.vue'
import ConfirmStage from '../components/console/ConfirmStage.vue'
import SelectStage from '../components/console/SelectStage.vue'
import RunningStage from '../components/console/RunningStage.vue'
import ReportStage from '../components/console/ReportStage.vue'
import HistoryDrawer from '../components/HistoryDrawer.vue'

const status = useStatus()

/* ------------------------------ 状态机 ------------------------------ */
const STEPS = ['实体消歧', '确认信息', '检索整合', '生成报告']
const stage = ref('hero') // hero | confirm | select | running | report
const mode = ref('company')
const depth = ref('normal')
const hours = ref(2)
const useMcp = ref(false)
const useStance = ref(true)
const useEvents = ref(true)
const input = ref('')
const searchLoading = ref(false)

const resolution = ref(null)
const finalCompany = ref('')
const finalPerson = ref('')
const pending = ref([])
const pendingTotal = ref(0)

const candidates = ref([])
const candidatesError = ref('')
const selectBusy = ref(false)
const selectedCompany = ref('')
const selectedPerson = ref('')

const job = ref(null)
const jobId = ref(null)
const jobCtx = ref(null)
const stopping = ref(false)
const report = ref(null)

let pollTimer = null
let pollBusy = false

/* ------------------------------ 状态默认值同步 ------------------------------ */
let defaultsApplied = false
let warnedMock = false

watch(() => status.data, (s) => {
  if (!s) return
  if (!s.mcp_configured) useMcp.value = false
  if (!defaultsApplied) {
    defaultsApplied = true
    useStance.value = !!s.stance_default
    useEvents.value = !!s.events_default
  }
  if (!warnedMock && !s.llm_configured) {
    warnedMock = true
    toast('未配置 LLM_API_KEY，将以 mock 模式运行（点击右上角「配置」可填写）', 'info', 6000)
  }
}, { immediate: true })

/* 顶部步骤条 */
const stepMap = { hero: -1, confirm: 1, select: 2, running: 2, report: 3 }
const stepperIndex = computed(() => stepMap[stage.value] ?? -1)
const stepperAllDone = computed(() => stage.value === 'report')
const stepperFill = computed(() => {
  if (stepperAllDone.value) return 100
  if (stepperIndex.value < 0) return 0
  return (stepperIndex.value / 3) * 100
})
function stepDone(i) {
  return i < stepperIndex.value || (stepperAllDone.value && i <= stepperIndex.value)
}

function setStage(next) {
  stage.value = next
}

watch(stage, (s) => {
  window.scrollTo({ top: 0, behavior: s === 'report' ? 'auto' : 'smooth' })
})

/* 品牌点击 → 回到首页 */
watch(() => ui.brandTick, () => resetToHero(true))

/* ------------------------------ 1. 实体消歧 ------------------------------ */
async function submitSearch() {
  const text = input.value.trim()
  if (searchLoading.value) return
  if (!text) {
    toast('请先输入检索关键词', 'info')
    return
  }
  searchLoading.value = true
  try {
    const data = await post('/api/resolve', { mode: mode.value, text })
    if (data.error) {
      toast(data.error, 'error')
      return
    }
    resolution.value = data
    const r = data.result || {}
    finalCompany.value = r.company?.canonical || ''
    finalPerson.value = r.person?.canonical || ''
    if (!finalCompany.value) {
      toast('未能识别企业名称，请换个关键词试试', 'error')
      return
    }
    pending.value = Array.isArray(r.uncertainties)
      ? r.uncertainties.map((u) => ({ ...u, options: [...(u.options || [])] }))
      : []
    pendingTotal.value = pending.value.length
    if (pending.value.length) setStage('confirm')
    else goSelect()
  } catch (e) {
    toast('实体消歧失败：' + e.message, 'error')
  } finally {
    searchLoading.value = false
  }
}

/* ------------------------------ 2. 不确定项确认 ------------------------------ */
function onConfirm(field, value) {
  if (field === 'person') finalPerson.value = value
  else finalCompany.value = value
  advancePending()
}
function onSkip() {
  advancePending()
}
function onSkipAll() {
  pending.value = []
  goSelect()
}
function advancePending() {
  pending.value = pending.value.slice(1)
  if (!pending.value.length) goSelect()
}

/* ------------------------------ 3. 候选企业 ------------------------------ */
async function goSelect() {
  if (selectBusy.value) return
  const mcpOn = useMcp.value && !!status.data?.mcp_configured
  if (!mcpOn) {
    selectedCompany.value = finalCompany.value
    selectedPerson.value = finalPerson.value
    startJob()
    return
  }
  setStage('select')
  selectBusy.value = true
  candidates.value = []
  candidatesError.value = ''
  try {
    const data = await post('/api/companies', { keyword: finalCompany.value })
    candidates.value = data.candidates || []
    if (data.error && !candidates.value.length) {
      candidatesError.value = data.error
      return
    }
    if (candidates.value.length === 1) {
      selectedCompany.value = candidates.value[0].name || finalCompany.value
      selectedPerson.value = finalPerson.value
      startJob()
    }
  } catch (e) {
    candidatesError.value = e.message
  } finally {
    selectBusy.value = false
  }
}
function onPickCompany(name) {
  selectedCompany.value = name
  selectedPerson.value = finalPerson.value
  startJob()
}
function onContinueCurrent() {
  selectedCompany.value = finalCompany.value
  selectedPerson.value = finalPerson.value
  startJob()
}

/* ------------------------------ 4. 检索任务 ------------------------------ */
async function startJob() {
  stopPolling()
  const m = mode.value
  const comp = selectedCompany.value || finalCompany.value
  const pers = m === 'person' ? (selectedPerson.value || finalPerson.value) : null
  const mcpOn = useMcp.value && !!status.data?.mcp_configured
  const h = Number(hours.value) || 2
  const baike = m === 'person'
    ? { person: resolution.value?.person_baike || null, company: resolution.value?.company_baike || null }
    : null
  const payload = {
    mode: m,
    depth: depth.value,
    company: comp,
    person: pers,
    baike,
    industry: resolution.value?.result?.industry || '其他',
    use_mcp: mcpOn,
    use_stance: useStance.value,
    use_events: useEvents.value,
    hours: h,
  }
  jobCtx.value = { mode: m, depth: depth.value, company: comp, person: pers, hours: h, useMcp: mcpOn }
  job.value = null
  jobId.value = null
  stopping.value = false
  setStage('running')
  try {
    const snap = await post('/api/jobs', payload)
    jobId.value = snap.id
    handleSnapshot(snap)
    if (jobId.value === snap.id) startPolling()
  } catch (e) {
    job.value = { kind: 'normal', status: 'error', error: e.message, logs: [], stages: [] }
    toast('任务启动失败：' + e.message, 'error')
  }
}

function handleSnapshot(snap) {
  if (!snap) return
  job.value = snap
  if (snap.status === 'done') {
    stopPolling()
    jobId.value = null
    stopping.value = false
    report.value = {
      docId: snap.doc_id,
      title: snap.title || '检索报告',
      markdown: snap.result || '',
      brief: snap.brief || null,
      briefLabel: status.data?.brief_scenario_label || '场景简报',
      mode: snap.mode,
      createdAt: snap.created_at,
      meta: null,
    }
    setStage('report')
    toast('检索完成，报告已生成并落盘', 'success')
  } else if (snap.status === 'stopped') {
    stopPolling()
    stopping.value = false
  } else if (snap.status === 'error') {
    stopPolling()
    stopping.value = false
    toast('检索失败：' + (snap.error || '未知错误'), 'error')
  }
}

function startPolling() {
  stopPolling()
  const interval = depth.value === 'deep' ? 1200 : 800
  pollTimer = setInterval(pollJob, interval)
  pollJob()
}
function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}
async function pollJob() {
  if (!jobId.value || pollBusy) return
  pollBusy = true
  const id = jobId.value
  try {
    const snap = await get(`/api/jobs/${id}`)
    if (jobId.value === id && snap.id === id) handleSnapshot(snap)
  } catch (_) {
    /* 瞬时网络错误：下次轮询重试 */
  } finally {
    pollBusy = false
  }
}

/* ------------------------------ 5. 深度任务控制 ------------------------------ */
async function onPause() {
  if (!jobId.value) return
  try {
    handleSnapshot(await post(`/api/jobs/${jobId.value}/pause`))
    toast('已暂停，点击「继续」恢复抓取', 'info', 2000)
  } catch (e) {
    toast(e.message, 'error')
  }
}
async function onResume() {
  if (!jobId.value) return
  try {
    handleSnapshot(await post(`/api/jobs/${jobId.value}/resume`))
    toast('已继续运行', 'info', 1800)
  } catch (e) {
    toast(e.message, 'error')
  }
}
async function onStop() {
  if (!jobId.value) return
  stopping.value = true
  try {
    handleSnapshot(await post(`/api/jobs/${jobId.value}/stop`))
    toast('正在温柔收尾，已抓取的材料不会丢失', 'info')
  } catch (e) {
    stopping.value = false
    toast(e.message, 'error')
  }
}

/* ------------------------------ 6. 重置 / 历史报告 ------------------------------ */
function resetToHero(keepInput = false) {
  stopPolling()
  jobId.value = null
  job.value = null
  jobCtx.value = null
  stopping.value = false
  report.value = null
  resolution.value = null
  pending.value = []
  pendingTotal.value = 0
  candidates.value = []
  candidatesError.value = ''
  finalCompany.value = ''
  finalPerson.value = ''
  selectedCompany.value = ''
  selectedPerson.value = ''
  if (!keepInput) input.value = ''
  setStage('hero')
}

async function openReportFromHistory(docId) {
  try {
    const data = await get(`/api/reports/${encodeURIComponent(docId)}`)
    report.value = {
      docId: data.doc_id,
      title: data.meta?.keyword || docId,
      markdown: data.markdown || '',
      brief: data.brief || null,
      briefLabel: data.brief_scenario_label || '场景简报',
      mode: null,
      createdAt: data.created_at || data.meta?.created_at || '',
      meta: data.meta || null,
    }
    ui.historyOpen = false
    setStage('report')
  } catch (e) {
    toast('打开报告失败：' + e.message, 'error')
  }
}

onBeforeUnmount(() => stopPolling())
</script>

<template>
  <div class="console-view">
    <nav class="stepper" :class="{ 'is-hidden': stepperIndex < 0 }" aria-label="流程进度">
      <div class="stepper-track">
        <div class="stepper-fill" :style="{ width: stepperFill + '%' }"></div>
      </div>
      <ol class="stepper-steps">
        <li
          v-for="(label, i) in STEPS"
          :key="i"
          :class="{ done: stepDone(i), active: i === stepperIndex && !stepperAllDone }"
        >
          <span class="step-dot">{{ stepDone(i) ? '✓' : i + 1 }}</span>
          <span class="step-label">{{ label }}</span>
        </li>
      </ol>
    </nav>

    <Transition name="stage" mode="out-in">
      <HeroStage
        v-if="stage === 'hero'"
        key="hero"
        v-model:mode="mode"
        v-model:depth="depth"
        v-model:hours="hours"
        v-model:input="input"
        v-model:use-mcp="useMcp"
        v-model:use-stance="useStance"
        v-model:use-events="useEvents"
        :loading="searchLoading"
        :status="status.data"
        @submit="submitSearch"
      />

      <ConfirmStage
        v-else-if="stage === 'confirm'"
        key="confirm"
        :resolution="resolution"
        :mode="mode"
        :final-company="finalCompany"
        :final-person="finalPerson"
        :pending="pending"
        :pending-total="pendingTotal"
        @confirm="onConfirm"
        @skip="onSkip"
        @skip-all="onSkipAll"
        @back="resetToHero(true)"
      />

      <SelectStage
        v-else-if="stage === 'select'"
        key="select"
        :candidates="candidates"
        :busy="selectBusy"
        :error="candidatesError"
        :keyword="finalCompany"
        @pick="onPickCompany"
        @back="resetToHero(true)"
        @continue="onContinueCurrent"
      />

      <RunningStage
        v-else-if="stage === 'running'"
        key="running"
        :job="job"
        :ctx="jobCtx"
        :stopping="stopping"
        @pause="onPause"
        @resume="onResume"
        @stop="onStop"
        @new-query="resetToHero(false)"
      />

      <ReportStage
        v-else-if="stage === 'report' && report"
        key="report"
        :report="report"
        @new-query="resetToHero(false)"
      />
    </Transition>

    <HistoryDrawer @select="openReportFromHistory" />
  </div>
</template>
