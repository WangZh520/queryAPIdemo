<script setup>
import { ref, watch, onBeforeUnmount } from 'vue'

/** 数字滚动组件：值变化时用 rAF 缓动过渡，并触发一次 bump 缩放动画。 */
const props = defineProps({
  value: { type: Number, default: 0 },
  duration: { type: Number, default: 420 },
})

const display = ref(props.value)
const bump = ref(false)
let raf = 0
let bumpTimer = 0

watch(() => props.value, (to, from) => {
  const start = Number(from ?? display.value) || 0
  const target = Number(to) || 0
  if (start === target) return
  cancelAnimationFrame(raf)
  bump.value = false
  clearTimeout(bumpTimer)
  // 让 CSS 动画可重播
  requestAnimationFrame(() => {
    bump.value = true
    bumpTimer = setTimeout(() => { bump.value = false }, 460)
  })
  const t0 = performance.now()
  const dur = props.duration
  const tick = (t) => {
    const k = Math.min(1, (t - t0) / dur)
    const eased = 1 - Math.pow(1 - k, 3)
    display.value = Math.round(start + (target - start) * eased)
    if (k < 1) raf = requestAnimationFrame(tick)
    else display.value = target
  }
  raf = requestAnimationFrame(tick)
})

onBeforeUnmount(() => {
  cancelAnimationFrame(raf)
  clearTimeout(bumpTimer)
})
</script>

<template>
  <div class="stat-value" :class="{ bump }">{{ display }}</div>
</template>
