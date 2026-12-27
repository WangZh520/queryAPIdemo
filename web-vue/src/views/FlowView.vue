<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import FlowHero from '../components/flow/FlowHero.vue'
import FlowStages from '../components/flow/FlowStages.vue'
import FlowModes from '../components/flow/FlowModes.vue'
import FlowEngine from '../components/flow/FlowEngine.vue'
import FlowCodeMap from '../components/flow/FlowCodeMap.vue'
import FlowAi from '../components/flow/FlowAi.vue'
import FlowOutputs from '../components/flow/FlowOutputs.vue'

const SECTIONS = [
  ['stages', '01 主流程'],
  ['modes', '02 双模式'],
  ['engine', '03 深度引擎'],
  ['codemap', '04 代码地图'],
  ['ai', '05 AI 调用点'],
  ['outputs', '06 产物与原则'],
]

const activeStage = ref(0)
const activeSection = ref('stages')

function selectStage(i, scroll = false) {
  activeStage.value = i
  if (scroll) {
    document.getElementById('stages')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

function scrollToSection(id) {
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

let ticking = false
function updateSpy() {
  ticking = false
  let current = SECTIONS[0][0]
  for (const [id] of SECTIONS) {
    const el = document.getElementById(id)
    if (el && el.getBoundingClientRect().top <= 220) current = id
    else break
  }
  if (window.innerHeight + window.scrollY >= document.body.scrollHeight - 4) {
    current = SECTIONS[SECTIONS.length - 1][0]
  }
  activeSection.value = current
}
function onScroll() {
  if (ticking) return
  ticking = true
  requestAnimationFrame(updateSpy)
}

let io = null
onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  updateSpy()
  const items = document.querySelectorAll('.flow-shell .reveal')
  if ('IntersectionObserver' in window) {
    io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('in')
          io.unobserve(entry.target)
        }
      })
    }, { threshold: 0.05, rootMargin: '0px 0px -40px 0px' })
    items.forEach((el) => io.observe(el))
  } else {
    items.forEach((el) => el.classList.add('in'))
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScroll)
  io?.disconnect()
})
</script>

<template>
  <div class="flow-shell">
    <nav class="subnav" aria-label="页面导航">
      <a
        v-for="[id, label] in SECTIONS"
        :key="id"
        :href="'#' + id"
        :class="{ 'is-active': activeSection === id }"
        @click.prevent="scrollToSection(id)"
      >{{ label }}</a>
    </nav>

    <FlowHero :active-stage="activeStage" @select="selectStage" />
    <FlowStages :active="activeStage" @update:active="selectStage" />
    <FlowModes />
    <FlowEngine />
    <FlowCodeMap />
    <FlowAi />
    <FlowOutputs />

    <footer class="flow-footer">
      <span>
        内容依据 <code>docs/方案设计.md</code> · <code>docs/代码导览.md</code> · <code>docs/代码与AI分工.md</code> 与当前代码整理
      </span>
      <router-link to="/">← 返回检索台</router-link>
    </footer>
  </div>
</template>
