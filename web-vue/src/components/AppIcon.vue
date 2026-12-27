<script setup>
import { computed } from 'vue'
import { ICONS } from '../data/icons'

const props = defineProps({ name: { type: String, required: true } })
const markup = computed(() => ICONS[props.name] || '')
</script>

<template>
  <span class="icon-slot" v-html="markup"></span>
</template>
