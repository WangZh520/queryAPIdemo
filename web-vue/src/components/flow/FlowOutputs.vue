<script setup>
import { OUTPUTS, PRINCIPLES } from '../../data/flow'
</script>

<template>
  <section class="flow-section reveal" id="outputs">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 06 · OUTPUTS &amp; PRINCIPLES</div>
        <h2>落盘产物与职责边界</h2>
        <p class="section-desc">母版与完全版同时保留，目录按「之后接入向量库」设计；确定性交给代码，语义交给 AI。</p>
      </div>
    </div>

    <div class="out-grid">
      <div class="out-col">
        <h3 class="col-title">
          <span class="col-icon cyan">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 7a2 2 0 0 1 2-2h5l2 2h5a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z" />
            </svg>
          </span>数据产物
        </h3>
        <div class="out-list">
          <div v-for="([tag, path, desc], i) in OUTPUTS" :key="i" class="out-card">
            <span class="out-icon">{{ tag }}</span>
            <div class="out-body">
              <div class="out-path">{{ path }}</div>
              <div class="out-desc">{{ desc }}</div>
            </div>
          </div>
        </div>
      </div>

      <div class="out-col">
        <h3 class="col-title">
          <span class="col-icon pink">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7z" /><path d="M9 12l2 2 4-4" />
            </svg>
          </span>四条职责边界
        </h3>
        <div class="principles">
          <div v-for="([color, num, title, desc], i) in PRINCIPLES" :key="i" class="principle" :style="{ '--pc': color }">
            <h4><span>{{ num }}</span>{{ title }}</h4>
            <p>{{ desc }}</p>
          </div>
        </div>
      </div>
    </div>

    <div class="panel quote-banner">
      <div class="quote-mark">“</div>
      <p>
        能用代码保证的，不交给 LLM。
        <span class="quote-sub">日期归一 · 去重 · 排序 · 限速 · robots · 来源分级 · 章节上限 · 落盘 —— 全部由代码兜底。</span>
      </p>
    </div>
  </section>
</template>
