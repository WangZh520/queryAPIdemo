<script setup>
import AppIcon from '../AppIcon.vue'
import { RIBBON } from '../../data/flow'

defineProps({ activeStage: { type: Number, default: 0 } })
const emit = defineEmits(['select'])
</script>

<template>
  <section class="flow-hero">
    <div class="hero-eyebrow"><span class="pulse-dot"></span> CODE FLOW ATLAS · 代码流程全景</div>
    <h1 class="hero-title">一次查询的<br /><span class="gradient-text">完整代码旅程</span></h1>
    <p class="flow-sub">
      从一个名字到一份带出处的报告 —— 每个阶段 <b>谁在干活</b>、<b>数据长什么样</b>、<b>AI 何时介入</b>、<b>出错怎么兜底</b>。
    </p>

    <div class="hero-legend">
      <span class="lg"><i class="lg-dot code"></i>代码驱动（确定性）</span>
      <span class="lg"><i class="lg-dot ai"></i>AI 驱动（语义 / 生成）</span>
      <span class="lg"><i class="lg-dot mix"></i>代码 + AI 协作</span>
      <span class="lg"><i class="lg-dot paid"></i>可选 · 付费数据源</span>
    </div>

    <div class="hero-stats">
      <div class="hstat"><strong>8</strong><span>流程阶段</span></div>
      <div class="hstat"><strong>29</strong><span>核心模块</span></div>
      <div class="hstat"><strong>17</strong><span>AI 调用点 · 全部带降级</span></div>
      <div class="hstat"><strong>2</strong><span>搜索深度模式</span></div>
    </div>

    <div class="flow-ribbon" aria-label="流程速览">
      <template v-for="(n, i) in RIBBON" :key="i">
        <span v-if="i" class="ribbon-link"><i :style="{ '--d': (i * 0.17).toFixed(2) + 's' }"></i></span>
        <button
          type="button"
          class="ribbon-node"
          :class="{ 'is-active': n.state === activeStage }"
          @click="emit('select', n.state, true)"
        >
          <AppIcon :name="n.icon" /><span>{{ n.label }}</span>
        </button>
      </template>
    </div>
    <p class="ribbon-hint">点击任一节点，跳到对应阶段的代码细节 ↓</p>
  </section>
</template>
