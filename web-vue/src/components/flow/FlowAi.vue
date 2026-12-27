<script setup>
import { AI_CALLS } from '../../data/flow'
</script>

<template>
  <section class="flow-section reveal" id="ai">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 05 · AI TOUCHPOINTS</div>
        <h2>AI 调用点与降级策略</h2>
        <p class="section-desc">AI 只做「语义判断 / 生成」，每个调用点都有兜底 —— AI 挂了，采集与落盘照常走。</p>
      </div>
      <div class="head-tip"><span class="pulse-dot pink"></span> 全部调用点均不阻塞主流程</div>
    </div>

    <div class="panel ai-panel">
      <div class="ai-row ai-head">
        <span>调用点</span><span>代码 · 提示词</span><span>失败时怎么兜底</span>
      </div>
      <div>
        <div v-for="([name, stage, code, fallback], i) in AI_CALLS" :key="i" class="ai-row">
          <div class="ai-name"><strong>{{ name }}</strong><small>{{ stage }}</small></div>
          <div class="ai-code">{{ code }}</div>
          <div class="ai-fallback">{{ fallback }}</div>
        </div>
      </div>
    </div>
  </section>
</template>
