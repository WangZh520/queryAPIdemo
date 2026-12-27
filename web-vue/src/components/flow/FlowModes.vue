<script setup>
import { computed, ref } from 'vue'
import { MODES, COMPARE } from '../../data/flow'

const mode = ref('normal')
const m = computed(() => MODES[mode.value])
</script>

<template>
  <section class="flow-section reveal" id="modes">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 02 · TWO MODES</div>
        <h2>正常版 vs 深度版</h2>
        <p class="section-desc">同一套阶段，不同深度：一个分钟级快抓，一个可跑数小时慢慢深挖。</p>
      </div>
    </div>

    <div class="panel mode-panel">
      <div class="mode-panel-head">
        <div class="segmented">
          <button type="button" :class="{ 'is-active': mode === 'normal' }" @click="mode = 'normal'">
            正常版 <small>分钟级快抓</small>
          </button>
          <button type="button" :class="{ 'is-active': mode === 'deep' }" @click="mode = 'deep'">
            深度版 <small>多线程深挖</small>
          </button>
        </div>
        <p class="mode-summary" v-html="m.summary"></p>
      </div>

      <Transition name="detail" mode="out-in">
        <div :key="mode" class="route">
          <div
            v-for="(st, i) in m.steps"
            :key="i"
            class="route-step"
            :style="{ animationDelay: i * 45 + 'ms' }"
          >
            <span class="route-num">{{ String(i + 1).padStart(2, '0') }}</span>
            <div class="route-body">
              <div class="route-title">{{ st.title }}</div>
              <div class="route-desc">{{ st.desc }}</div>
              <div v-if="st.code && st.code.length" class="route-code">
                <span v-for="c in st.code" :key="c" class="code-chip">{{ c }}</span>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </div>

    <div class="panel compare-panel">
      <div class="board-head">
        <span class="board-title">一张表看懂差异</span>
        <span class="board-sub">正常版 vs 深度版</span>
      </div>
      <div class="compare-table">
        <div class="ct-row ct-head">
          <span class="ct-label">对比项</span>
          <span><i class="ct-dot normal"></i>正常版</span>
          <span><i class="ct-dot deep"></i>深度版</span>
        </div>
        <div v-for="([label, normal, deep], i) in COMPARE" :key="i" class="ct-row">
          <span class="ct-label">{{ label }}</span>
          <span class="ct-cell ct-normal">{{ normal }}</span>
          <span class="ct-cell ct-deep">{{ deep }}</span>
        </div>
      </div>
    </div>
  </section>
</template>
