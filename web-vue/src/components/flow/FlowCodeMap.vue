<script setup>
import { computed, ref } from 'vue'
import { LAYERS, ALL_MODULES } from '../../data/flow'

const activeLayer = ref('all')
const activeModule = ref('crawler')

const filters = [{ id: 'all', name: '全部模块' }, ...LAYERS.map((l) => ({ id: l.id, name: l.name }))]
const mod = computed(() => ALL_MODULES[activeModule.value] || Object.values(ALL_MODULES)[0])
const links = computed(() => (mod.value.links || []).map((id) => (
  ALL_MODULES[id] ? { id, name: ALL_MODULES[id].name } : { id: null, name: id }
)))

function selectModule(id) {
  if (ALL_MODULES[id]) activeModule.value = id
}
</script>

<template>
  <section class="flow-section reveal" id="codemap">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 04 · CODE MAP</div>
        <h2>模块分层地图</h2>
        <p class="section-desc">依赖自上而下：入口 → 编排 → 能力 → 领域 → 数据 / 模型 → 基础。点击任意模块查看职责与关键函数。</p>
      </div>
    </div>

    <div class="filter-row">
      <button
        v-for="f in filters"
        :key="f.id"
        type="button"
        class="filter-chip"
        :class="{ 'is-active': activeLayer === f.id }"
        @click="activeLayer = f.id"
      >{{ f.name }}</button>
    </div>

    <div class="codemap">
      <div class="layers">
        <div
          v-for="layer in LAYERS"
          :key="layer.id"
          class="layer"
          :class="{ 'is-dim': activeLayer !== 'all' && activeLayer !== layer.id }"
          :style="{ '--lc': layer.color }"
        >
          <div class="layer-head">
            <span class="layer-dot"></span>
            <span class="layer-name">{{ layer.name }}</span>
            <span class="layer-desc">{{ layer.desc }}</span>
          </div>
          <div class="layer-mods">
            <button
              v-for="m in layer.modules"
              :key="m.id"
              type="button"
              class="mod-chip"
              :class="{ 'is-active': activeModule === m.id }"
              :title="m.role"
              @click="selectModule(m.id)"
            >{{ m.name }}</button>
          </div>
        </div>
      </div>

      <aside class="panel inspector">
        <Transition name="detail" mode="out-in">
          <div :key="mod.id" class="insp-anim" :style="{ '--lc': mod.layer.color }">
            <div class="insp-eyebrow"><i></i>{{ mod.layer.name }}</div>
            <div class="insp-name">{{ mod.name }}</div>
            <div class="insp-path">{{ mod.path }}</div>
            <p class="insp-role">{{ mod.role }}</p>
            <div class="insp-label">关键函数 / 职责</div>
            <div class="insp-chips">
              <span v-for="f in mod.fns" :key="f" class="code-chip">{{ f }}</span>
            </div>
            <div class="insp-label">协作模块</div>
            <div class="insp-chips">
              <template v-if="links.length">
                <template v-for="l in links" :key="l.name">
                  <button v-if="l.id" type="button" class="code-chip link-chip" @click="selectModule(l.id)">{{ l.name }}</button>
                  <span v-else class="code-chip">{{ l.name }}</span>
                </template>
              </template>
              <span v-else class="muted-line">无</span>
            </div>
          </div>
        </Transition>
      </aside>
    </div>
  </section>
</template>
