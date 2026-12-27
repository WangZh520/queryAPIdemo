<script setup>
import { toastState, dismissToast } from '../stores/toast'
</script>

<template>
  <div id="toast-wrap" class="toast-wrap">
    <TransitionGroup name="toast">
      <div
        v-for="t in toastState.items"
        :key="t.id"
        class="toast"
        :class="t.type"
        @click="dismissToast(t.id)"
      >
        <span class="dot"></span>
        <span>{{ t.message }}</span>
      </div>
    </TransitionGroup>
  </div>
</template>
