<script setup>
import { computed } from 'vue'
const props = defineProps({ value: null, dark: Boolean, height: String })
const text = computed(() => {
  if (typeof props.value === 'string') return props.value
  try { return JSON.stringify(props.value, null, 2) } catch { return String(props.value) }
})
</script>

<template>
  <pre class="code" :class="{ 'inline-json': !dark }" :style="height ? { maxHeight: height } : ''">{{ text }}</pre>
</template>
