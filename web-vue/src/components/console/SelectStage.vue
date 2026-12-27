<script setup>
import { computed, ref, watch } from 'vue'
import AppIcon from '../AppIcon.vue'

const props = defineProps({
  candidates: { type: Array, default: () => [] },
  busy: { type: Boolean, default: false },
  error: { type: String, default: '' },
  keyword: { type: String, default: '' },
})
const emit = defineEmits(['pick', 'back', 'continue'])

const selected = ref(0)

watch(() => props.candidates, () => { selected.value = 0 })

const desc = computed(() => {
  if (props.busy) return `正在为「${props.keyword}」匹配候选企业…`
  if (props.error && !props.candidates.length) return '企业解析失败，请返回修改或稍后重试。'
  return `为「${props.keyword}」找到 ${props.candidates.length} 个候选企业，请选择本次检索的主体。`
})

function pick() {
  const c = props.candidates[selected.value] || props.candidates[0]
  if (c) emit('pick', c.name || props.keyword)
}
</script>

<template>
  <section class="vue-stage" id="stage-select">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 阶段 02 · 候选企业</div>
        <h2>选择目标企业</h2>
        <p class="section-desc">{{ desc }}</p>
      </div>
    </div>

    <div id="candidate-list" class="candidate-list">
      <div v-if="busy" class="select-loading">正在通过企查查解析候选企业<span class="dots-loading"></span></div>

      <div v-else-if="error && !candidates.length" class="empty-state">
        <strong>企业解析失败</strong>{{ error }}
        <div class="empty-actions">
          <button class="btn-ghost" type="button" @click="emit('back')">返回修改</button>
        </div>
      </div>

      <div v-else-if="!candidates.length" class="empty-state">
        <strong>未找到匹配企业</strong>未在企查查中解析到「{{ keyword }}」。可以返回修改关键词，或直接使用当前名称继续检索。
        <div class="empty-actions">
          <button class="btn-ghost" type="button" @click="emit('back')">返回修改</button>
          <button class="btn-primary sm" type="button" @click="emit('continue')">仍用当前名称继续</button>
        </div>
      </div>

      <template v-else>
        <button
          v-for="(c, i) in candidates"
          :key="i"
          type="button"
          class="candidate-card"
          :class="{ 'is-active': selected === i }"
          :style="{ animationDelay: i * 40 + 'ms' }"
          @click="selected = i"
        >
          <span class="candidate-radio"></span>
          <span class="candidate-body">
            <span class="candidate-name">{{ c.name || '（未命名）' }}</span>
            <span v-if="c.code" class="candidate-code">{{ c.code }}</span>
          </span>
        </button>
        <div class="candidate-footer">
          <button class="btn-primary sm" type="button" @click="pick">
            确认并开始检索 <AppIcon name="arrowRight" />
          </button>
        </div>
      </template>
    </div>
  </section>
</template>
