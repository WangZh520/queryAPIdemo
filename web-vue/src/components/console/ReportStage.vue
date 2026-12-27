<script setup>
import { computed, ref, watch, onMounted, onBeforeUnmount } from 'vue'
import AppIcon from '../AppIcon.vue'
import { renderMarkdown } from '../../utils/markdown'
import { fmtDateTime, copyText, downloadText } from '../../utils/format'
import { toast } from '../../stores/toast'

const props = defineProps({
  report: { type: Object, required: true },
})
const emit = defineEmits(['newQuery'])

const activeTab = ref('report')
const articleEl = ref(null)
const tocItems = ref([])
const tocVisible = ref(false)
const activeId = ref('')
let ticking = false

const isBrief = computed(() => activeTab.value === 'brief' && !!props.report.brief)
const md = computed(() => (isBrief.value ? props.report.brief : props.report.markdown) || '')
const html = computed(() => renderMarkdown(md.value))

const chars = computed(() => (props.report.markdown || '').length)
const readMin = computed(() => Math.max(1, Math.round(chars.value / 500)))
const isPerson = computed(() => {
  if (props.report.mode) return props.report.mode === 'person'
  return (props.report.markdown || '').startsWith('# 人物')
})
const modeLabel = computed(() => (isPerson.value ? '查人物' : '查企业'))

watch(() => props.report, () => { activeTab.value = 'report' }, { immediate: true })

function updateSpy() {
  if (!tocItems.value.length) {
    activeId.value = ''
    return
  }
  const offset = 150
  let active = tocItems.value[0]
  for (const it of tocItems.value) {
    const el = document.getElementById(it.id)
    if (el && el.getBoundingClientRect().top <= offset) active = it
    else break
  }
  if (window.innerHeight + window.scrollY >= document.body.scrollHeight - 4) {
    active = tocItems.value[tocItems.value.length - 1]
  }
  activeId.value = active.id
}

function onScroll() {
  if (ticking) return
  ticking = true
  requestAnimationFrame(() => {
    ticking = false
    updateSpy()
  })
}

async function refreshContent() {
  const root = articleEl.value
  if (!root) return
  root.querySelectorAll('a[href^="http"]').forEach((a) => {
    a.target = '_blank'
    a.rel = 'noopener noreferrer'
  })
  const headings = Array.from(root.querySelectorAll('h1, h2, h3'))
    .filter((h, i) => !(h.tagName === 'H1' && i === 0))
  headings.forEach((h, i) => { h.id = `sec-${i}` })
  const items = headings.map((h) => ({
    id: h.id,
    text: h.textContent.trim(),
    level: h.tagName === 'H3' ? 3 : 2,
  }))
  tocItems.value = items
  tocVisible.value = items.length >= 2
  updateSpy()
}

watch(html, () => { refreshContent() }, { flush: 'post' })

function switchTab(tab) {
  if (tab === 'brief' && !props.report.brief) return
  activeTab.value = tab
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function scrollToHeading(id) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function copy() {
  try {
    await copyText(md.value)
    toast('已复制到剪贴板', 'success', 1800)
  } catch (_) {
    toast('复制失败，请手动选择文本复制', 'error')
  }
}

function download() {
  const name = `${props.report.docId || 'report'}${isBrief.value ? '_brief' : ''}.md`
  downloadText(name, md.value)
  toast(`已下载 ${name}`, 'success', 2000)
}

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  refreshContent()
})
onBeforeUnmount(() => window.removeEventListener('scroll', onScroll))
</script>

<template>
  <section class="vue-stage" id="stage-report">
    <div class="panel report-hero">
      <div class="report-hero-main">
        <div class="eyebrow"><span class="pulse-dot success"></span> REPORT READY</div>
        <h2>{{ report.title || '检索报告' }}</h2>
        <div class="report-meta">
          <span class="meta-chip mode">
            <AppIcon :name="isPerson ? 'user' : 'building'" />{{ modeLabel }}
          </span>
          <span v-if="report.createdAt" class="meta-chip">
            <AppIcon name="clock" />{{ fmtDateTime(report.createdAt) }}
          </span>
          <span class="meta-chip"><AppIcon name="fileText" />{{ chars.toLocaleString() }} 字符</span>
          <span class="meta-chip"><AppIcon name="clock" />约 {{ readMin }} 分钟读完</span>
          <span v-if="report.docId" class="meta-chip"><AppIcon name="link" />{{ report.docId }}</span>
        </div>
      </div>
      <div class="report-actions">
        <button class="btn-ghost" type="button" @click="copy">
          <AppIcon name="copy" /><span>复制全文</span>
        </button>
        <button class="btn-ghost" type="button" @click="download">
          <AppIcon name="download" /><span>下载 Markdown</span>
        </button>
        <button class="btn-primary sm" type="button" @click="emit('newQuery')">
          <AppIcon name="plus" /><span>发起新查询</span>
        </button>
      </div>
    </div>

    <div v-if="report.brief" class="report-tabs">
      <button class="tab" :class="{ 'is-active': activeTab === 'report' }" type="button" @click="switchTab('report')">
        深度报告
      </button>
      <button class="tab" :class="{ 'is-active': activeTab === 'brief' }" type="button" @click="switchTab('brief')">
        {{ report.briefLabel || '场景简报' }}
      </button>
    </div>

    <div class="report-layout" :class="{ 'no-toc': !tocVisible }">
      <aside v-if="tocVisible" class="toc" id="report-toc">
        <div class="toc-title">目录</div>
        <nav id="toc-nav">
          <a
            v-for="it in tocItems"
            :key="it.id"
            class="toc-link"
            :class="['lvl-' + it.level, { 'is-active': activeId === it.id }]"
            :href="'#' + it.id"
            @click.prevent="scrollToHeading(it.id)"
          >{{ it.text }}</a>
        </nav>
      </aside>
      <article ref="articleEl" class="panel report-body" id="report-body" v-html="html"></article>
    </div>
  </section>
</template>
