<script setup>
import { computed, ref, watch, nextTick } from 'vue'
import EntityCard from './EntityCard.vue'
import { toast } from '../../stores/toast'

const props = defineProps({
  resolution: { type: Object, default: null },
  mode: { type: String, default: 'company' },
  finalCompany: { type: String, default: '' },
  finalPerson: { type: String, default: '' },
  pending: { type: Array, default: () => [] },
  pendingTotal: { type: Number, default: 0 },
})
const emit = defineEmits(['confirm', 'skip', 'skipAll', 'back'])

const res = computed(() => props.resolution || {})
const r = computed(() => res.value.result || {})

const cards = computed(() => {
  const list = []
  if (props.mode === 'person') {
    list.push({
      kind: 'person',
      entity: { ...(r.value.person || {}), canonical: props.finalPerson },
      baike: res.value.person_baike || null,
    })
  }
  list.push({
    kind: 'company',
    entity: { ...(r.value.company || {}), canonical: props.finalCompany },
    baike: res.value.company_baike || null,
  })
  return list
})

const relation = computed(() => String(r.value.relation || '').trim())
const industry = computed(() => res.value.industry_label || r.value.industry || '')

const current = computed(() => props.pending[0] || null)
const isPersonField = computed(() => current.value?.field === 'person')
const fieldLabel = computed(() => (isPersonField.value ? '人物' : '企业'))
const options = computed(() => {
  const raw = current.value?.options
  return Array.isArray(raw) ? raw.filter(Boolean) : []
})
const counter = computed(() => props.pendingTotal - props.pending.length + 1)

const activeIdx = ref(0)
const manual = ref('')
const manualEl = ref(null)

watch(current, (u) => {
  if (!u) return
  const cur = u.field === 'person' ? props.finalPerson : props.finalCompany
  const idx = options.value.findIndex((o) => o === cur)
  activeIdx.value = idx >= 0 ? idx : 0
  manual.value = ''
  if (!options.value.length) nextTick(() => manualEl.value?.focus())
}, { immediate: true })

function confirm() {
  if (!current.value) return
  let value
  if (options.value.length) {
    value = options.value[activeIdx.value] ?? options.value[0]
  } else {
    value = manual.value.trim()
    if (!value) {
      toast('请先填写正确值', 'info')
      return
    }
  }
  emit('confirm', isPersonField.value ? 'person' : 'company', value)
}
</script>

<template>
  <section class="vue-stage" id="stage-confirm">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 阶段 01 · 实体消歧</div>
        <h2>确认你要检索的实体</h2>
        <p class="section-desc">百度百科 + AI 智能消歧，不消耗企查查额度。确认后才会进入检索流程。</p>
      </div>
      <button class="btn-ghost" type="button" @click="emit('back')">返回修改</button>
    </div>

    <div class="entity-grid">
      <EntityCard
        v-for="c in cards"
        :key="c.kind"
        :kind="c.kind"
        :entity="c.entity"
        :baike="c.baike"
      />
      <div v-if="relation || industry" class="relation-banner" style="grid-column: 1 / -1">
        <template v-if="relation"><span class="label">关联关系</span><span>{{ relation }}</span></template>
        <span v-if="industry" class="industry-chip">行业 · {{ industry }}</span>
      </div>
    </div>

    <div v-if="current" class="panel uncertainty-panel">
      <div class="uncert-head">
        <div class="uncert-title">
          <span class="uncert-icon">!</span> 需要确认 <span class="field-chip">{{ fieldLabel }}</span>
        </div>
        <span class="uncert-counter">第 {{ counter }} / {{ pendingTotal }} 项</span>
      </div>
      <p class="uncert-reason">{{ current.reason || '消歧结果存在不确定性，请确认正确的主体。' }}</p>

      <div v-if="options.length" class="option-list">
        <button
          v-for="(o, i) in options"
          :key="i"
          type="button"
          class="option-item"
          :class="{ 'is-active': activeIdx === i }"
          @click="activeIdx = i"
        >
          <span class="radio"></span><span>{{ o }}</span>
        </button>
      </div>
      <div v-else class="manual-row">
        <input
          id="manual-input"
          ref="manualEl"
          v-model="manual"
          type="text"
          placeholder="无候选选项，请手动输入正确值"
          @keydown.enter.prevent="confirm"
        />
      </div>

      <div class="uncert-actions">
        <button class="btn-primary sm" type="button" @click="confirm">确认此项</button>
        <button class="btn-ghost sm" type="button" @click="emit('skip')">跳过此项</button>
        <button class="btn-link" type="button" @click="emit('skipAll')">跳过剩余全部确认</button>
      </div>
    </div>
  </section>
</template>
