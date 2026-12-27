<script setup>
import { ref, watch, onMounted, onBeforeUnmount } from 'vue'
import { get } from '../api/client'
import { ui } from '../stores/ui'
import { fmtDateTime } from '../utils/format'

const emit = defineEmits(['select'])

const docs = ref([])
const loading = ref(false)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await get('/api/history')
    docs.value = data.documents || []
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

watch(() => ui.historyOpen, (open) => { if (open) load() })

function close() {
  ui.historyOpen = false
}

function onKey(e) {
  if (e.key === 'Escape' && ui.historyOpen) close()
}
onMounted(() => document.addEventListener('keydown', onKey))
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))
</script>

<template>
  <Teleport to="body">
    <div class="overlay" :class="{ 'is-open': ui.historyOpen }" @click="close"></div>
    <aside class="drawer" :class="{ 'is-open': ui.historyOpen }" :aria-hidden="!ui.historyOpen">
      <div class="drawer-head">
        <div>
          <h3>历史报告</h3>
          <small>data/final · 本地落盘</small>
        </div>
        <button class="icon-close" type="button" aria-label="关闭" @click="close">✕</button>
      </div>
      <div class="drawer-body">
        <div v-if="loading" class="history-empty">加载中<span class="dots-loading"></span></div>
        <div v-else-if="error" class="history-empty">历史记录加载失败：{{ error }}</div>
        <div v-else-if="!docs.length" class="history-empty">暂无历史报告。完成一次检索后，报告会出现在这里。</div>
        <template v-else>
          <button
            v-for="(d, i) in docs"
            :key="d.doc_id"
            type="button"
            class="history-item"
            :style="{ animationDelay: Math.min(i, 8) * 35 + 'ms' }"
            @click="emit('select', d.doc_id)"
          >
            <div class="history-title">{{ d.keyword || d.doc_id }}</div>
            <div class="history-sub">{{ d.doc_id }}</div>
            <div class="history-badges">
              <span v-if="d.created_at" class="badge">{{ fmtDateTime(d.created_at) }}</span>
              <span v-if="d.web_results != null" class="badge cyan">结果 {{ d.web_results }}</span>
              <span v-if="d.has_brief" class="badge pink">含场景简报</span>
              <span v-if="d.has_final === false" class="badge">文件缺失</span>
            </div>
          </button>
        </template>
      </div>
    </aside>
  </Teleport>
</template>
