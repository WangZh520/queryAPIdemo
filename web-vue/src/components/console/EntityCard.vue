<script setup>
import { computed } from 'vue'
import AppIcon from '../AppIcon.vue'
import { confInfo } from '../../utils/format'

const props = defineProps({
  kind: { type: String, required: true }, // person | company
  entity: { type: Object, default: () => ({}) },
  baike: { type: Object, default: null },
})

const isPerson = computed(() => props.kind === 'person')
const canonical = computed(() => props.entity?.canonical || '—')
const input = computed(() => props.entity?.input || '')
const conf = computed(() => confInfo(props.entity?.confidence))
const note = computed(() => String(props.entity?.note || '').trim())
const hasBaike = computed(() => !!(props.baike && (props.baike.title || props.baike.desc)))
const baikeType = computed(() => (
  props.baike?.type === 'person' ? '人物' : props.baike?.type === 'company' ? '企业' : '词条'
))
const fields = computed(() => (Array.isArray(props.baike?.fields) ? props.baike.fields.slice(0, 8) : []))
</script>

<template>
  <article class="entity-card" :class="'is-' + kind">
    <div class="entity-head">
      <span class="entity-avatar" :class="kind">
        <AppIcon :name="isPerson ? 'user' : 'building'" />
      </span>
      <div>
        <div class="entity-role">{{ isPerson ? '人物实体' : '企业实体' }}</div>
        <div class="entity-name">{{ canonical }}</div>
        <div v-if="input && input !== canonical" class="entity-input">原始输入：{{ input }}</div>
      </div>
      <span class="conf-badge" :class="conf.cls"><i></i>置信度 {{ conf.label }}</span>
    </div>

    <p v-if="note" class="entity-note">{{ note }}</p>

    <div class="baike-box">
      <div class="baike-head">
        <template v-if="hasBaike">
          <AppIcon name="sparkles" /><span>百度百科</span><span class="baike-type">{{ baikeType }}</span>
        </template>
        <template v-else><span>百度百科</span></template>
      </div>
      <template v-if="hasBaike">
        <div v-if="baike.title" class="baike-title">{{ baike.title }}</div>
        <div v-if="baike.desc" class="baike-desc">{{ baike.desc }}</div>
        <div v-if="fields.length" class="baike-fields">
          <div v-for="(f, i) in fields" :key="i" class="field-row">
            <span class="field-name">{{ f.name }}</span>
            <span class="field-value">{{ f.value }}</span>
          </div>
        </div>
      </template>
      <div v-else class="baike-empty">未查询到百科词条，结论仅依据 AI 判断与用户输入。</div>
    </div>
  </article>
</template>
