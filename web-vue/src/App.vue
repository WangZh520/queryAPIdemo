<script setup>
import { onMounted } from 'vue'
import AppBackground from './components/AppBackground.vue'
import TopBar from './components/TopBar.vue'
import SettingsModal from './components/SettingsModal.vue'
import ToastHost from './components/ToastHost.vue'
import { refreshStatus } from './composables/useStatus'

onMounted(() => {
  refreshStatus()
  window.addEventListener('pointermove', (e) => {
    document.documentElement.style.setProperty('--mx', `${e.clientX}px`)
    document.documentElement.style.setProperty('--my', `${e.clientY}px`)
  }, { passive: true })
})
</script>

<template>
  <AppBackground />
  <TopBar />
  <main class="shell">
    <router-view v-slot="{ Component }">
      <Transition name="page" mode="out-in">
        <component :is="Component" />
      </Transition>
    </router-view>
  </main>
  <SettingsModal />
  <ToastHost />
</template>
