import { reactive } from 'vue'

/** 跨组件 UI 状态：抽屉 / 弹窗开关 + 点击品牌回到首页的计数信号。 */
export const ui = reactive({
  historyOpen: false,
  settingsOpen: false,
  brandTick: 0,
})
