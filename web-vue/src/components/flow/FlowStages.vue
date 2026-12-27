<script setup>
import { computed } from 'vue'
import { STAGES, TAG_LABEL } from '../../data/flow'
import AppIcon from '../AppIcon.vue'

const props = defineProps({ active: { type: Number, default: 0 } })
const emit = defineEmits(['update:active'])

const s = computed(() => STAGES[props.active] || STAGES[0])
</script>

<template>
  <section class="flow-section reveal" id="stages">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 01 · MAIN PIPELINE</div>
        <h2>主流程：八个阶段，一条数据链</h2>
        <p class="section-desc">左侧是完整链路，右边是每个阶段在代码里的位置、输入输出与兜底策略。</p>
      </div>
      <div class="head-tip"><span class="pulse-dot cyan"></span> 点击左侧任意阶段查看详情</div>
    </div>

    <div class="stage-explorer">
      <div class="stage-rail" role="tablist" aria-label="流程阶段">
        <button
          v-for="(st, i) in STAGES"
          :key="st.key"
          type="button"
          class="stage-step"
          :class="{ 'is-active': i === active }"
          role="tab"
          :aria-selected="i === active"
          @click="emit('update:active', i)"
        >
          <span class="step-node" :class="st.accent"><AppIcon :name="st.icon" /></span>
          <span class="step-body">
            <span class="step-top">
              <span class="step-title">{{ st.title }}</span>
              <span class="step-tags">
                <span v-for="t in st.tags" :key="t" class="tag" :class="t">{{ TAG_LABEL[t] || t }}</span>
              </span>
            </span>
            <span class="step-desc">{{ st.short }}</span>
          </span>
          <span class="step-num">{{ st.num }}</span>
        </button>
      </div>

      <div class="panel stage-detail" role="tabpanel">
        <div class="watermark">{{ s.num }}</div>
        <Transition name="detail" mode="out-in">
          <div :key="s.key" class="detail-anim">
            <div class="detail-head">
              <span class="detail-icon" :class="s.accent"><AppIcon :name="s.icon" /></span>
              <div>
                <div class="detail-topline">
                  <span class="detail-phase">{{ s.phase }}</span>
                  <span class="detail-num">STEP {{ s.num }}</span>
                </div>
                <div class="detail-title">{{ s.title }}</div>
                <div class="detail-tagline">{{ s.tagline }}</div>
              </div>
              <div class="detail-tags">
                <span v-for="t in s.tags" :key="t" class="tag" :class="t">{{ TAG_LABEL[t] || t }}</span>
              </div>
            </div>

            <div class="detail-block">
              <h4><AppIcon name="terminal" /> 代码入口</h4>
              <div class="code-list">
                <span v-for="([file, fn], i) in s.files" :key="i" class="code-chip">
                  <b>{{ file }}</b><template v-if="fn"> · {{ fn }}</template>
                </span>
              </div>
            </div>

            <div class="detail-block">
              <h4><AppIcon name="arrowRight" /> 数据交接</h4>
              <div class="handoff">
                <span v-for="([label, text], i) in s.flow" :key="i" class="handoff-item">
                  <em>{{ label }}</em>{{ text }}
                </span>
              </div>
            </div>

            <div class="detail-block">
              <h4><AppIcon name="zap" /> 关键机制</h4>
              <ul class="detail-points">
                <li v-for="(p, i) in s.points" :key="i">{{ p }}</li>
              </ul>
            </div>

            <div class="detail-two">
              <div class="detail-block ai-block">
                <h4><AppIcon name="sparkles" /> AI 在这里做什么</h4>
                <ul v-if="s.ai.length" class="detail-points">
                  <li v-for="(p, i) in s.ai" :key="i">{{ p }}</li>
                </ul>
                <p v-else class="muted-line">本阶段不调用大模型 —— 纯代码 / 协议调用。</p>
              </div>
              <div class="detail-block fallback">
                <h4><AppIcon name="shield" /> 失败降级</h4>
                <ul class="detail-points">
                  <li v-for="(p, i) in s.fallback" :key="i">{{ p }}</li>
                </ul>
              </div>
            </div>
          </div>
        </Transition>
      </div>
    </div>
  </section>
</template>
